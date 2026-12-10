"""Fetch CricketData once, update a small persistent result overlay, then exit."""
import argparse
import json
import os
import re
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

DATA = Path(__file__).resolve().parent / "data"
FIXTURES = DATA / "fixtures_2025_2027.json"
RESULTS = DATA / "live_results.json"
MAPPING = DATA / "provider_match_ids.json"
TEAMS = dict(zip(
    ("australia", "bangladesh", "england", "india", "new zealand",
     "pakistan", "south africa", "sri lanka", "west indies"),
    ("AUS", "BAN", "ENG", "IND", "NZ", "PAK", "SA", "SL", "WI"),
))
TEAMS.update({v.lower(): v for v in tuple(TEAMS.values())})
TEAMS.update({"rsa": "SA", "nzl": "NZ", "windies": "WI", "saf": "SA", "wi": "WI"})
TEAM_NAMES = dict(zip(("AUS","BAN","ENG","IND","NZ","PAK","SA","SL","WI"), ("Australia","Bangladesh","England","India","New Zealand","Pakistan","South Africa","Sri Lanka","West Indies")))
REQUEST_LIMIT = 100
REQUEST_COUNT = 0
QUOTA_REMAINING = None


def team(value):
    return TEAMS.get(" ".join(str(value).lower().split()))


def fixture_month(value):
    for fmt in ("%b %Y", "%B %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m")
        except (ValueError, TypeError):
            pass
    return None


def date_matches(value, start):
    # Provider dates may use UTC instead of the host country's local calendar.
    try:
        return abs((date.fromisoformat(value) - start).days) <= 1
    except (ValueError, TypeError):
        return fixture_month(value) == start.strftime("%Y-%m")


def identify(match, fixtures, mapping):
    if str(match.get("matchType", "")).lower() != "test":
        return None
    names = match.get("teams") or [
        x.get("name") for x in match.get("teamInfo", []) if isinstance(x, dict)
    ]
    if not isinstance(names, list) or len(names) != 2:
        return None
    teams = {team(n) for n in names}
    if None in teams or len(teams) != 2:
        return None
    try:
        start = date.fromisoformat(str(match.get("date") or match.get("dateTimeGMT"))[:10])
    except ValueError:
        return None
    provider_id = match.get("id")
    if not isinstance(provider_id, str) or not provider_id:
        return None
    candidates = [f for f in fixtures
                  if {f["home_team"], f["away_team"]} == teams]
    # Explicit ID mappings allow dates to be corrected without guessing.
    mapped = [f for f in candidates if mapping.get(f["match_id"]) == provider_id]
    if len(mapped) == 1:
        return mapped[0]
    if provider_id in mapping.values():
        return None
    ordinal = re.search(r"\b(\d+)(?:st|nd|rd|th)\s+test\b", str(match.get("name", "")), re.I)
    if not ordinal:
        return None
    candidates = [
        f for f in candidates
        if f["match_id"].rsplit("_", 1)[-1] == ordinal.group(1)
        and f["match_id"] not in mapping
        and date_matches(f["start_date"], start)
    ]
    return candidates[0] if len(candidates) == 1 else None


def parse_result(match, fixture):
    start = str(match.get("date") or match.get("dateTimeGMT"))[:10]
    try:
        if date.fromisoformat(start) > datetime.now(timezone.utc).date():
            metadata = {"provider_match_id": match["id"], "start_date": start}
            if isinstance(match.get("venue"), str) and match["venue"].strip():
                metadata["venue"] = match["venue"].strip()
            return {"status": "upcoming", "outcome": None, **metadata}
    except ValueError:
        return None
    status = str(match.get("statusText") or match.get("status") or "").strip().rstrip(".")
    if status.lower() in ("match ended", "completed") and match.get("status"):
        status = str(match["status"]).strip().rstrip(".")
    result = None
    if match.get("matchEnded") is True or match.get("matchEnded") is None:
        if re.fullmatch(r"(?:match\s+)?(?:drawn|draw|is drawn|was drawn|ended in a draw)", status, re.I):
            result = "DRAW"
        elif re.fullmatch(r"(?:match\s+)?(?:tied|tie|was tied|ended in a tie)", status, re.I):
            result = "TIE"
        else:
            winner = re.match(r"^(.+?)\s+won\b", status, re.I)
            code = team(match.get("matchWinner")) or (team(winner.group(1)) if winner else None)
            if code == fixture["home_team"]:
                result = "HOME_WIN"
            elif code == fixture["away_team"]:
                result = "AWAY_WIN"
    score = clean_scores(match.get("score"))
    metadata = {"provider_match_id": match["id"], "start_date": start,
                "result_description": status, "score": score}
    if isinstance(match.get("venue"), str) and match["venue"].strip():
        metadata["venue"] = match["venue"].strip()
    if result:
        return {"status": "completed", "outcome": result, **metadata}
    if match.get("matchStarted") is True and match.get("matchEnded") is False:
        return {"status": "live", "outcome": None, **metadata}
    if match.get("matchStarted") is False and match.get("matchEnded") is not True:
        return {"status": "upcoming", "outcome": None, **metadata}
    return None


def clean_scores(values):
    result = []
    for s in values or []:
        if not isinstance(s, dict):
            continue
        label, runs, wickets = s.get("inning"), s.get("r"), s.get("w")
        if not isinstance(label, str) or not isinstance(runs, (int, float)) or not isinstance(wickets, (int, float)):
            continue
        if not (0 <= wickets <= 10 and runs >= 0):
            continue
        result.append({k: s[k] for k in ("inning", "r", "w", "o") if k in s})
    return result


def innings_key(label):
    label = " ".join(str(label).lower().split())
    for code, name in TEAM_NAMES.items():
        for prefix in (name.lower(), code.lower()):
            if label == prefix or label.startswith(prefix + " "):
                suffix = label[len(prefix):].strip()
                number = re.search(r"\b([12])\b", suffix)
                if number:
                    return (code, int(number.group(1)))
    return None


def has_scores(update, fixture=None):
    scores = clean_scores(update.get("score"))
    if fixture is None:
        return bool(scores)
    keys = {innings_key(s["inning"]) for s in scores}
    # A completed Test must have at least one innings for each side.
    return (fixture["home_team"], 1) in keys and (fixture["away_team"], 1) in keys


def merge_score_metadata(previous, new, fixture):
    # Never keep a stale live innings as a final score, or replace a known
    # final score with a shorter provider summary.
    merged = {**previous, **new}
    if previous.get("status") == "completed" and len(clean_scores(previous.get("score"))) > len(clean_scores(new.get("score"))):
        merged["score"] = previous["score"]
    return merged


def merge_results(fixtures, matches, previous, explicit_mapping):
    mapping = dict(explicit_mapping)
    for mid, update in previous.items():
        if update.get("provider_match_id"):
            mapping.setdefault(mid, update["provider_match_id"])
    updates = dict(previous)
    pending = {}
    unmatched = []
    for match in matches:
        if not isinstance(match, dict):
            continue
        fixture = identify(match, fixtures, mapping)
        if fixture is None:
            if str(match.get("matchType", "")).lower() == "test":
                unmatched.append(str(match.get("name", ""))[:120])
            continue
        mid = fixture["match_id"]
        update = parse_result(match, fixture)
        if not update:
            continue
        if previous.get(mid, {}).get("status") == "live" and update["status"] == "upcoming":
            continue
        locked = fixture.get("outcome") if fixture["status"] == "completed" else previous.get(mid, {}).get("outcome") if previous.get(mid, {}).get("status") == "completed" else None
        if locked:
            if update["status"] != "completed":
                continue
            if update["outcome"] != locked:
                unmatched.append("Result conflict: " + mid)
                continue
        pending.setdefault(mid, []).append(update)
    for mid, candidates in pending.items():
        if len({c["provider_match_id"] for c in candidates}) != 1:
            continue
        completed = [c for c in candidates if c["status"] == "completed"]
        if len({c["outcome"] for c in completed}) > 1:
            continue
        pool = completed or [c for c in candidates if c["status"] == "live"] or candidates
        update = max(pool, key=lambda c: len(c.get("score") or []))
        if any(k != mid and v.get("provider_match_id") == update["provider_match_id"]
               for k, v in updates.items()):
            continue
        fixture = next(f for f in fixtures if f["match_id"] == mid)
        updates[mid] = merge_score_metadata(previous.get(mid, {}), update, fixture)
    return updates, unmatched


def request(key, endpoint, **params):
    global REQUEST_COUNT, QUOTA_REMAINING
    if REQUEST_COUNT >= REQUEST_LIMIT or (QUOTA_REMAINING is not None and QUOTA_REMAINING <= 3):
        raise RuntimeError("Request budget reached; continue on the next sync.")
    REQUEST_COUNT += 1
    url = "https://api.cricapi.com/v1/" + endpoint + "?" + urlencode({"apikey": key, **params})
    try:
        with urlopen(url, timeout=20) as response:
            payload = json.load(response)
    except Exception:
        raise RuntimeError("CricketData request failed (network or HTTP error).") from None
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise RuntimeError("CricketData rejected the request; check your key and quota.")
    info = payload.get("info") or {}
    if isinstance(info.get("hitsToday"), int) and isinstance(info.get("hitsLimit"), int):
        QUOTA_REMAINING = max(0, info["hitsLimit"] - info["hitsToday"])
    return payload


def fetch_matches(key, series_ids=()):
    matches = []
    offset = 0
    for _ in range(2):
        payload = request(key, "currentMatches", offset=offset)
        batch = payload.get("data")
        if not isinstance(batch, list):
            raise RuntimeError("Unexpected CricketData response.")
        matches.extend(batch)
        offset += len(batch)
        total = (payload.get("info") or {}).get("totalRows")
        if not batch or (isinstance(total, int) and offset >= total):
            break
        if len(batch) < 25 and total is None:
            break
    for sid in series_ids:
        payload = request(key, "series_info", id=sid)
        batch = (payload.get("data") or {}).get("matchList")
        if not isinstance(batch, list):
            raise RuntimeError("Unexpected CricketData series response.")
        matches.extend(batch)
    return matches


def discover_active_series(key, fixtures):
    """Find one relevant international Test series; at most two provider requests."""
    today = datetime.now(timezone.utc).date()
    eligible = []
    for f in fixtures:
        if f["status"] == "completed":
            continue
        try:
            delta = (date.fromisoformat(f["start_date"]) - today).days
        except (ValueError, TypeError):
            continue
        if -7 <= delta <= 1:
            eligible.append((abs(delta), f["match_id"], f))
    if not eligible:
        return []
    f = min(eligible, key=lambda row: row[:2])[2]
    names = {v: k.title() for k, v in TEAMS.items() if len(k) > 3 and k != "windies"}
    home, away = names[f["home_team"]], names[f["away_team"]]
    search = f"{away} tour of {home}"
    payload = request(key, "series", offset=0, search=search)
    candidates = []
    for s in payload.get("data") or []:
        if not isinstance(s, dict) or not s.get("id"):
            continue
        name = str(s.get("name", "")).lower()
        if not all(n.lower() in name for n in (home, away)):
            continue
        try:
            start = date.fromisoformat(str(s.get("startDate"))[:10])
        except ValueError:
            continue
        if start > today + timedelta(days=7) or start < today - timedelta(days=120):
            continue
        if s.get("test") is not None and not s.get("test"):
            continue
        candidates.append(s)
    if len(candidates) != 1:
        print(f"Series discovery: {search}: {len(candidates)} candidates; no guessed IDs.")
        return []
    payload = request(key, "series_info", id=candidates[0]["id"])
    batch = (payload.get("data") or {}).get("matchList")
    if not isinstance(batch, list):
        raise RuntimeError("Unexpected CricketData series response.")
    print(f"Series discovery: {search}: {len(batch)} matches")
    return batch


def group_key(f):
    # A series can span two calendar years; the internal ID prefix is stable.
    return f["match_id"].rsplit("_", 1)[0]


def backfill(key, fixtures, previous, mapping, max_groups=12, cursor=0):
    """Find historical series, retain exact match IDs, and request missing innings."""
    groups = {}
    for f in fixtures:
        saved = previous.get(f["match_id"], {})
        completed = f["status"] == "completed" or saved.get("status") == "completed"
        if completed and not has_scores(saved, f):
            groups.setdefault(group_key(f), []).append(f)
    keys = sorted(groups)
    if not keys:
        return [], cursor
    ordered = keys[cursor % len(keys):] + keys[:cursor % len(keys)]
    found = []
    processed = 0
    for gid in ordered[:max_groups]:
        if REQUEST_COUNT >= REQUEST_LIMIT or (QUOTA_REMAINING is not None and QUOTA_REMAINING <= 3):
            break
        processed += 1
        group = groups[gid]
        f = group[0]
        home, away = TEAM_NAMES[f["home_team"]], TEAM_NAMES[f["away_team"]]
        # Match-info for known provider IDs avoids repeated discovery.
        unresolved = []
        for target in group:
            mid = target["match_id"]
            pid = mapping.get(mid) or previous.get(mid, {}).get("provider_match_id")
            if pid:
                try:
                    data = request(key, "match_info", id=pid).get("data")
                    if isinstance(data, dict):
                        found.append(data)
                except RuntimeError as exc:
                    print("Match detail:", mid, str(exc))
                    if REQUEST_COUNT >= REQUEST_LIMIT or (QUOTA_REMAINING is not None and QUOTA_REMAINING <= 3):
                        return found, cursor + processed
            else:
                unresolved.append(target)
        if not unresolved:
            continue
        query = f"{away} tour of {home}"
        try:
            payload = request(key, "series", offset=0, search=query)
            months = [fixture_month(t["start_date"]) for t in unresolved]
            dates = [date.fromisoformat(m+"-01") for m in months if m]
            if not dates:
                continue
            low, high = min(dates)-timedelta(days=100), max(dates)+timedelta(days=62)
            candidates = []
            for s in payload.get("data") or []:
                if not isinstance(s, dict) or not s.get("id"):
                    continue
                name = str(s.get("name", "")).lower()
                if not (home.lower() in name and away.lower() in name):
                    continue
                if s.get("test") in (0, "0"):
                    continue
                try:
                    sd = date.fromisoformat(str(s.get("startDate"))[:10])
                except ValueError:
                    continue
                if low <= sd <= high:
                    candidates.append(s)
            # Do not choose between similarly named series by guesswork.
            if len(candidates) != 1:
                print(f"Backfill {gid}: {len(candidates)} matching series for {query}")
                continue
            data = request(key, "series_info", id=candidates[0]["id"]).get("data") or {}
            batch = data.get("matchList") or []
            if not isinstance(batch, list):
                continue
            print(f"Backfill {gid}: {len(batch)} series matches")
            found.extend(batch)
            # series_info often returns metadata only; query each exact match ID.
            for match in batch:
                if not isinstance(match, dict):
                    continue
                target = identify(match, unresolved, mapping)
                if target is None:
                    continue
                update = parse_result(match, target)
                if update and has_scores(update, target):
                    continue
                if REQUEST_COUNT >= REQUEST_LIMIT or (QUOTA_REMAINING is not None and QUOTA_REMAINING <= 3):
                    break
                try:
                    detail = request(key, "match_info", id=match["id"]).get("data")
                    if isinstance(detail, dict):
                        # Retain series identity fields when match_info omits them.
                        found.append({**match, **detail})
                except RuntimeError as exc:
                    print("Match detail:", target["match_id"], str(exc))
                    break
        except RuntimeError as exc:
            print("Backfill:", gid, str(exc))
    return found, cursor + processed


def main():
    global REQUEST_LIMIT, REQUEST_COUNT, QUOTA_REMAINING
    REQUEST_COUNT, QUOTA_REMAINING = 0, None
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--discover-series", action="store_true", help="Look up one active Test series")
    parser.add_argument("--backfill", action="store_true", help="Find completed Tests and fill missing scores")
    parser.add_argument("--max-requests", type=int, default=30, help="Maximum provider requests in a backfill run")
    args = parser.parse_args()
    REQUEST_LIMIT = max(1, min(60, args.max_requests)) if args.backfill else 4
    # Local .env is optional; production uses a GitHub Actions secret.
    try:
        from dotenv import load_dotenv
        load_dotenv(DATA.parent.parent / ".env")
        load_dotenv(DATA.parent / ".env")
        load_dotenv(DATA.parent.parent / ".venv" / ".env")
    except ImportError:
        pass
    key = os.getenv("CRICAPI_KEY") or os.getenv("CRICKET_API_KEY") or os.getenv("CRICKETDATA_API_KEY")
    if not key:
        raise SystemExit("Set CRICAPI_KEY in your environment (never commit the key).")
    fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))
    previous = json.loads(RESULTS.read_text(encoding="utf-8"))
    mapping = json.loads(MAPPING.read_text(encoding="utf-8"))
    series_ids = [s.strip() for s in os.getenv("CRICDATA_SERIES_IDS", "").split(",") if s.strip()]
    if len(series_ids) > 2:
        raise SystemExit("Use at most two series IDs per hourly run to protect the free API quota.")
    cursor_file = DATA / "score_backfill_state.json"
    state = json.loads(cursor_file.read_text()) if cursor_file.exists() else {"cursor": 0}
    cursor = int(state.get("cursor", 0))
    try:
        matches = [] if args.backfill else fetch_matches(key, series_ids)
        if not args.backfill and not series_ids and (args.discover_series or os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch" or datetime.now(timezone.utc).hour in (0, 8, 16)):
            try:
                matches.extend(discover_active_series(key, fixtures))
            except RuntimeError as exc:
                print(f"Optional series lookup failed: {exc}")
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    updates, unmatched = merge_results(fixtures, matches, previous, mapping)
    if not args.backfill:
        today = datetime.now(timezone.utc).date()
        for f in fixtures:
            if f["status"] == "completed":
                continue
            saved = updates.get(f["match_id"], {})
            pid = saved.get("provider_match_id") or mapping.get(f["match_id"])
            if not pid or (saved.get("status") == "completed" and has_scores(saved, f)):
                continue
            try:
                delta = (date.fromisoformat(saved.get("start_date", f["start_date"])) - today).days
            except (ValueError, TypeError):
                continue
            if not -10 <= delta <= 1 or REQUEST_COUNT >= REQUEST_LIMIT:
                continue
            try:
                detail = request(key, "match_info", id=pid).get("data")
                if isinstance(detail, dict):
                    updates, extra = merge_results(fixtures, [detail], updates, mapping)
                    unmatched.extend(extra)
            except RuntimeError as exc:
                print("Recent match detail:", f["match_id"], str(exc))
                break
    if args.backfill:
        more, cursor = backfill(key, fixtures, updates, mapping, cursor=cursor)
        matches.extend(more)
        updates, extra = merge_results(fixtures, more, updates, mapping)
        unmatched.extend(extra)
    changed = sum(previous.get(k) != v for k, v in updates.items())
    completed = [f for f in fixtures if f["status"] == "completed" or updates.get(f["match_id"], {}).get("status") == "completed"]
    scored = sum(has_scores(updates.get(f["match_id"], {}), f) for f in completed)
    print(json.dumps({"provider_matches": len(matches), "changed": changed,
                      "requests": REQUEST_COUNT, "completed_matches": len(completed),
                      "completed_with_scores": scored, "completed_missing_scores": len(completed)-scored,
                      "test_matches": sum(isinstance(m, dict) and str(m.get("matchType", "")).lower() == "test" for m in matches),
                      "unmatched_tests": sorted(set(unmatched)), "dry_run": args.dry_run}, indent=2))
    if changed and not args.dry_run:
        tmp = RESULTS.with_suffix(".tmp")
        tmp.write_text(json.dumps(updates, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(RESULTS)
    if args.backfill and not args.dry_run:
        cursor_file.write_text(json.dumps({"cursor": cursor}) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
