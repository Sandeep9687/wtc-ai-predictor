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
    metadata = {"provider_match_id": match["id"], "start_date": start,
                "result_description": status}
    if isinstance(match.get("venue"), str) and match["venue"].strip():
        metadata["venue"] = match["venue"].strip()
    if result:
        return {"status": "completed", "outcome": result, **metadata}
    if match.get("matchStarted") is True and match.get("matchEnded") is False:
        return {"status": "live", "outcome": None, **metadata}
    if match.get("matchStarted") is False and match.get("matchEnded") is not True:
        return {"status": "upcoming", "outcome": None, **metadata}
    return None


def merge_results(fixtures, matches, previous, explicit_mapping):
    """Update only originally unfinished fixtures. Final results stay locked."""
    mapping = dict(explicit_mapping)
    for mid, update in previous.items():
        if update.get("provider_match_id"):
            mapping.setdefault(mid, update["provider_match_id"])
    updates = {mid: {k: v for k, v in update.items() if k != "score"}
               for mid, update in previous.items()}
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
        if fixture["status"] == "completed" or previous.get(mid, {}).get("status") == "completed":
            continue
        update = parse_result(match, fixture)
        if not update:
            continue
        if previous.get(mid, {}).get("status") == "live" and update["status"] == "upcoming":
            continue
        pending.setdefault(mid, []).append(update)
    for mid, candidates in pending.items():
        if len({c["provider_match_id"] for c in candidates}) != 1:
            continue
        completed = [c for c in candidates if c["status"] == "completed"]
        if len({c["outcome"] for c in completed}) > 1:
            continue
        pool = completed or [c for c in candidates if c["status"] == "live"] or candidates
        update = max(pool, key=lambda c: bool(c.get("venue")))
        if any(k != mid and v.get("provider_match_id") == update["provider_match_id"]
               for k, v in updates.items()):
            continue
        updates[mid] = {**updates.get(mid, {}), **update}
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
    home, away = TEAM_NAMES[f["home_team"]], TEAM_NAMES[f["away_team"]]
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
        if s.get("test") in (0, "0"):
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


def main():
    global REQUEST_LIMIT, REQUEST_COUNT, QUOTA_REMAINING
    REQUEST_LIMIT, REQUEST_COUNT, QUOTA_REMAINING = 4, 0, None
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--discover-series", action="store_true", help="Look up one active Test series")
    args = parser.parse_args()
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
        raise SystemExit("Use at most two series IDs per run.")
    # Never spend requests specifically on already completed matches.
    unfinished = [f for f in fixtures if f["status"] != "completed"
                  and previous.get(f["match_id"], {}).get("status") != "completed"]
    if not unfinished:
        print("All scheduled matches are complete.")
        return
    matches = []
    updates = previous
    unmatched = []
    today = datetime.now(timezone.utc).date()
    # Prioritize known, recently active Tests so a final result is not missed
    # merely because it has disappeared from currentMatches.
    active = []
    for f in unfinished:
        saved = previous.get(f["match_id"], {})
        pid = saved.get("provider_match_id") or mapping.get(f["match_id"])
        if not pid:
            continue
        try:
            delta = (date.fromisoformat(saved.get("start_date", f["start_date"])) - today).days
        except (ValueError, TypeError):
            continue
        if -14 <= delta <= 1 or saved.get("status") == "live":
            active.append((saved.get("status") != "live", abs(delta), f["match_id"], pid))
    try:
        for _, _, mid, pid in sorted(active)[:2]:
            detail = request(key, "match_info", id=pid).get("data")
            if isinstance(detail, dict):
                matches.append(detail)
        # During discovery hours reserve two calls for series search/detail.
        discover = not series_ids and (args.discover_series or os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch" or datetime.now(timezone.utc).hour in (0, 8, 16))
        if discover and REQUEST_COUNT <= REQUEST_LIMIT-2:
            matches.extend(discover_active_series(key, unfinished))
        # Explicit series configuration is optional; all lookups are bounded.
        for sid in series_ids:
            if REQUEST_COUNT >= REQUEST_LIMIT:
                break
            data = request(key, "series_info", id=sid).get("data") or {}
            batch = data.get("matchList")
            if isinstance(batch, list):
                matches.extend(batch)
        offset = 0
        for _ in range(2):
            if REQUEST_COUNT >= REQUEST_LIMIT:
                break
            payload = request(key, "currentMatches", offset=offset)
            batch = payload.get("data")
            if not isinstance(batch, list):
                raise RuntimeError("Unexpected CricketData response.")
            matches.extend(batch)
            offset += len(batch)
            total = (payload.get("info") or {}).get("totalRows")
            if not batch or (isinstance(total, int) and offset >= total) or (total is None and len(batch) < 25):
                break
    except RuntimeError as exc:
        if not matches:
            raise SystemExit(str(exc)) from None
        print("Partial sync:", str(exc))
    updates, unmatched = merge_results(fixtures, matches, previous, mapping)
    changed = sum(previous.get(k) != v for k, v in updates.items())
    newly_completed = sum(v.get("status") == "completed" and previous.get(k, {}).get("status") != "completed"
                          for k, v in updates.items())
    print(json.dumps({"provider_matches": len(matches), "changed": changed,
                      "newly_completed": newly_completed, "requests": REQUEST_COUNT,
                      "test_matches": sum(isinstance(m, dict) and str(m.get("matchType", "")).lower() == "test" for m in matches),
                      "unmatched_tests": sorted(set(unmatched)), "dry_run": args.dry_run}, indent=2))
    if changed and not args.dry_run:
        tmp = RESULTS.with_suffix(".tmp")
        tmp.write_text(json.dumps(updates, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(RESULTS)


if __name__ == "__main__":
    main()
