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
SERIES_CACHE = DATA / "provider_series_ids.json"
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


def is_test(match):
    kind = str(match.get("matchType") or "").strip().lower()
    if kind in ("test", "test match", "test cricket"):
        return True
    return not kind and bool(re.search(r"\b(?:\d+(?:st|nd|rd|th)?\s+test|test\s+\d+)\b", str(match.get("name", "")), re.I))


def identify(match, fixtures, mapping):
    if not is_test(match):
        return None
    names = match.get("teams") or [
        (x.get("name") or x.get("shortname")) for x in match.get("teamInfo", []) if isinstance(x, dict)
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
    ordinal = re.search(r"\b(?:([0-9]+)(?:st|nd|rd|th)?\s+test|test\s+([0-9]+))\b", str(match.get("name", "")), re.I)
    number = (ordinal.group(1) or ordinal.group(2)) if ordinal else None
    candidates = [
        f for f in candidates
        if f["match_id"] not in mapping and date_matches(f["start_date"], start)
        and (number is None or f["match_id"].rsplit("_", 1)[-1] == number)
        # With no Test number, a month-only fixture cannot establish identity.
        and (number is not None or f["start_date"] == start.isoformat())
    ]
    return candidates[0] if len(candidates) == 1 else None


def parse_result(match, fixture, today=None):
    today = today or datetime.now(timezone.utc).date()
    start = str(match.get("date") or match.get("dateTimeGMT"))[:10]
    try:
        if date.fromisoformat(start) > today:
            metadata = {"provider_match_id": match["id"], "start_date": start}
            if isinstance(match.get("venue"), str) and match["venue"].strip().lower() not in ("", "tba", "tbd", "unknown"):
                metadata["venue"] = match["venue"].strip()
            return {"status": "upcoming", "outcome": None, **metadata}
    except ValueError:
        return None
    status = str(match.get("statusText") or match.get("status") or "").strip().rstrip(".")
    if status.lower() in ("match ended", "completed") and match.get("status"):
        status = str(match["status"]).strip().rstrip(".")
    result = None
    if match.get("matchEnded") is not False:
        if re.fullmatch(r"(?:match\s+)?(?:drawn|draw|is drawn|was drawn|ended in a draw|ends in a draw)", status, re.I):
            result = "DRAW"
        elif re.fullmatch(r"(?:match\s+)?(?:tied|tie|was tied|ended in a tie)", status, re.I):
            result = "TIE"
        else:
            winner = re.match(r"^(.+?)\s+won\b", status, re.I)
            code = (team(match.get("matchWinner")) if match.get("matchEnded") is True else None) or (team(winner.group(1)) if winner else None)
            if code == fixture["home_team"]:
                result = "HOME_WIN"
            elif code == fixture["away_team"]:
                result = "AWAY_WIN"
    metadata = {"provider_match_id": match["id"], "start_date": start,
                "result_description": status, "result_source": "CricketData"}
    if isinstance(match.get("venue"), str) and match["venue"].strip().lower() not in ("", "tba", "tbd", "unknown"):
        metadata["venue"] = match["venue"].strip()
    if result:
        return {"status": "completed", "outcome": result, **metadata}
    if match.get("matchStarted") is True and match.get("matchEnded") is False:
        return {"status": "live", "outcome": None, **metadata}
    if match.get("matchEnded") is not True and (match.get("matchStarted") is False or status.lower() in ("match not started", "not started")):
        return {"status": "upcoming", "outcome": None, **metadata}
    return None


def merge_results(fixtures, matches, previous, explicit_mapping, today=None):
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
            if is_test(match):
                unmatched.append(str(match.get("name", ""))[:120])
            continue
        mid = fixture["match_id"]
        if fixture["status"] == "completed" or previous.get(mid, {}).get("status") == "completed":
            continue
        update = parse_result(match, fixture, today)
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


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def scheduled_day(value):
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        month = fixture_month(value)
        return date.fromisoformat(month + "-01") if month else None


def group_id(f):
    return f["match_id"].rsplit("_", 1)[0]


def due_groups(fixtures, today):
    """Retry overdue matches for 45 days and discover upcoming series early."""
    groups = {}
    for f in fixtures:
        start = scheduled_day(f["start_date"])
        if start and -45 <= (start - today).days <= 14:
            groups.setdefault(group_id(f), []).append(f)
    return groups


def series_candidates(rows, fixtures, today):
    f = fixtures[0]
    home, away = TEAM_NAMES[f["home_team"]], TEAM_NAMES[f["away_team"]]
    dates = [scheduled_day(x["start_date"]) for x in fixtures]
    dates = [d for d in dates if d]
    low, high = min(dates)-timedelta(days=100), max(dates)+timedelta(days=62)
    found = {}
    for s in rows:
        if not isinstance(s, dict) or not s.get("id"):
            continue
        name = str(s.get("name", "")).lower()
        if not all(n.lower() in name for n in (home, away)) or s.get("test") in (0, "0"):
            continue
        raw = s.get("startDate") or s.get("startdate") or s.get("start_date")
        sd = scheduled_day(str(raw)[:10]) if raw else None
        if sd and not low <= sd <= high:
            continue
        if not sd:
            years = set(re.findall(r"\b20\d{2}\b", name))
            if years and not years.intersection({str(d.year) for d in dates} | {str(low.year), str(high.year)}):
                continue
        found[s["id"]] = s
    return list(found.values())


def series_matches(key, sid):
    data = request(key, "series_info", id=sid).get("data") or {}
    batch = data.get("matchList")
    if not isinstance(batch, list):
        raise RuntimeError("Unexpected CricketData series response.")
    return batch


def discover_group(key, fixtures, cache, mapping, today, search_variant=0):
    gid = group_id(fixtures[0])
    sid = cache.get(gid)
    if not sid:
        f = fixtures[0]
        home, away = TEAM_NAMES[f["home_team"]], TEAM_NAMES[f["away_team"]]
        query = f"{away} tour of {home}"
        rows = request(key, "series", offset=0, search=query).get("data") or []
        candidates = series_candidates(rows, fixtures, today)
        print(f"Series discovery {gid}: {len(candidates)} candidates")
        if not candidates:
            return []
        # A search hit alone is never a match identity. Probe candidates in
        # rotation and cache only when a scheduled Test actually matches.
        candidates.sort(key=lambda s: (str(s.get("startDate") or s.get("startdate") or ""), str(s["id"])), reverse=True)
        candidate = candidates[search_variant % len(candidates)]
        print("Checking series:", str(candidate.get("name", ""))[:120],
              "start:", str(candidate.get("startDate") or candidate.get("startdate") or "")[:20],
              "Tests:", candidate.get("test"))
        sid = candidate["id"]
    batch = series_matches(key, sid)
    matched = [m for m in batch if isinstance(m, dict) and identify(m, fixtures, mapping)]
    if matched:
        cache[gid] = sid
    elif gid in cache:
        # A stale or wrong series ID should not prevent rediscovery.
        cache.pop(gid, None)
    print(f"Series {gid}: {len(batch)} matches, {len(matched)} matched scheduled Tests")
    if not matched:
        for m in batch[:12]:
            if isinstance(m, dict):
                print("Unmatched series fixture:", str(m.get("name") or "")[:100],
                      "type:", str(m.get("matchType") or "")[:20],
                      "date:", str(m.get("date") or m.get("dateTimeGMT") or "")[:25])
    return batch


def remember_match_ids(fixtures, matches, mapping):
    """Persist unique identities even when the provider has no status flags yet."""
    candidates = {}
    for m in matches:
        if not isinstance(m, dict):
            continue
        f = identify(m, fixtures, mapping)
        if f:
            candidates.setdefault(f["match_id"], set()).add(m["id"])
    for mid, ids in candidates.items():
        if len(ids) == 1:
            pid = next(iter(ids))
            if not any(k != mid and v == pid for k, v in mapping.items()):
                mapping.setdefault(mid, pid)


def synchronize(key, fixtures, previous, mapping, cache, series_ids=(), now=None):
    now = now or datetime.now(timezone.utc)
    today = now.date()
    unfinished = [f for f in fixtures if f["status"] != "completed"
                  and previous.get(f["match_id"], {}).get("status") != "completed"]
    for mid, value in previous.items():
        if value.get("provider_match_id"):
            mapping.setdefault(mid, value["provider_match_id"])
    groups = due_groups(unfinished, today)
    # Include the future matches of an active series so IDs are saved in advance.
    all_groups = {gid: [f for f in unfinished if group_id(f) == gid] for gid in groups}
    batches = []
    failures = []

    def attempt(label, fn):
        try:
            batch = fn()
            if batch:
                batches.extend(batch)
        except RuntimeError as exc:
            failures.append(label + ": " + str(exc))
            print(failures[-1])

    if not unfinished:
        return previous, [], [], []
    # Two targeted calls first, not tied to actual workflow start hour.
    if groups and not series_ids:
        keys = sorted(groups)
        turn = int(now.timestamp() // 3600)
        ordered = keys[turn % len(keys):] + keys[:turn % len(keys)]
        for gid in ordered:
            needed = 1 if gid in cache else 2
            if REQUEST_COUNT + needed > REQUEST_LIMIT:
                break
            attempt(gid, lambda gid=gid: discover_group(key, all_groups[gid], cache, mapping, today, turn // len(keys)))
    for sid in series_ids:
        if REQUEST_COUNT >= REQUEST_LIMIT:
            break
        attempt("Configured series", lambda sid=sid: series_matches(key, sid))

    # Keep validated IDs, then prioritize recently active matches.
    remember_match_ids(unfinished, batches, mapping)
    provisional, _ = merge_results(fixtures, batches, previous, mapping, today)
    active = []
    for f in unfinished:
        mid = f["match_id"]
        saved = provisional.get(mid, {})
        pid = mapping.get(mid)
        start = scheduled_day(saved.get("start_date", f["start_date"]))
        if pid and start and saved.get("status") != "completed" and (-45 <= (start-today).days <= 1 or saved.get("status") == "live"):
            active.append((saved.get("status") != "live", abs((start-today).days), mid, pid))
    def detail(pid):
        value = request(key, "match_info", id=pid).get("data")
        return [value] if isinstance(value, dict) else []
    for _, _, mid, pid in sorted(active)[:2]:
        if REQUEST_COUNT >= REQUEST_LIMIT:
            break
        attempt(mid, lambda pid=pid: detail(pid))

    # Use remaining budget to search a rotating page of the general match feed.
    # The first 50 global matches are not a reliable WTC source.
    if REQUEST_COUNT < REQUEST_LIMIT:
        def current(offset):
            batch = request(key, "currentMatches", offset=offset).get("data")
            if not isinstance(batch, list):
                raise RuntimeError("Unexpected CricketData response.")
            return batch
        offset = 25 * (int(now.timestamp() // 3600) % 4)
        attempt("Current matches", lambda: current(offset))
        if offset and REQUEST_COUNT < REQUEST_LIMIT:
            attempt("Current matches first page", lambda: current(0))
    remember_match_ids(unfinished, batches, mapping)
    updates, unmatched = merge_results(fixtures, batches, previous, mapping, today)
    return updates, unmatched, batches, failures


def active_fixtures(fixtures, previous, today):
    active = []
    for f in fixtures:
        saved = previous.get(f["match_id"], {})
        if "completed" in (f["status"], saved.get("status")):
            continue
        start = scheduled_day(saved.get("start_date") or f["start_date"])
        if saved.get("status") == "live" or (start and 0 <= (today - start).days <= 4):
            active.append(f)
    return active


def poll_active(key, fixtures, previous, mapping, active, turn):
    # Use a shared page for simultaneous Tests, alternating with targeted
    # lookups because the provider can omit a Test from the first page.
    targets = [mapping.get(f["match_id"]) or previous.get(f["match_id"], {}).get("provider_match_id")
               for f in active]
    if len(targets) == 1 or turn % 2:
        pid = targets[(turn // 2) % len(targets)]
        if pid:
            match = request(key, "match_info", id=pid).get("data")
            if not isinstance(match, dict) or match.get("id") != pid:
                raise RuntimeError("Unexpected CricketData match response.")
            batch = [match]
        else:
            batch = None
    else:
        batch = None
    if batch is None:
        batch = request(key, "currentMatches", offset=0).get("data")
        if not isinstance(batch, list):
            raise RuntimeError("Unexpected CricketData match list.")
    remember_match_ids(fixtures, batch, mapping)
    updates, unmatched = merge_results(fixtures, batch, previous, mapping)
    return updates, unmatched, batch, []


def main():
    global REQUEST_LIMIT, REQUEST_COUNT, QUOTA_REMAINING
    REQUEST_LIMIT, REQUEST_COUNT, QUOTA_REMAINING = 4, 0, None
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--discover-series", action="store_true", help="Compatibility flag; series discovery now runs automatically")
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
    fixtures = read_json(FIXTURES, [])
    previous = read_json(RESULTS, {})
    mapping = read_json(MAPPING, {})
    cache = read_json(SERIES_CACHE, {})
    old_mapping, old_cache = dict(mapping), dict(cache)
    series_ids = [s.strip() for s in os.getenv("CRICDATA_SERIES_IDS", "").split(",") if s.strip()]
    if len(series_ids) > 2:
        raise SystemExit("Use at most two series IDs per run.")
    mode = os.getenv("WTC_POLL_MODE")
    now = datetime.now(timezone.utc)
    if mode == "active":
        REQUEST_LIMIT = 1
        active = active_fixtures(fixtures, previous, now.date())
        if not active:
            return
        updates, unmatched, matches, failures = poll_active(
            key, fixtures, previous, mapping, active, int(os.environ["WTC_TURN"]))
    else:
        if mode == "discover":
            REQUEST_LIMIT = 2
        elif mode is not None:
            raise SystemExit("Invalid polling mode")
        updates, unmatched, matches, failures = synchronize(key, fixtures, previous, mapping, cache, series_ids, now)
    today = datetime.now(timezone.utc).date()
    overdue = []
    for f in fixtures:
        start = scheduled_day(updates.get(f["match_id"], {}).get("start_date", f["start_date"]))
        if f["status"] != "completed" and updates.get(f["match_id"], {}).get("status") != "completed" and start and (today-start).days >= 5:
            overdue.append(f["match_id"])
    print(json.dumps({"provider_matches": len(matches),
                      "changed": sum(previous.get(k) != v for k,v in updates.items()),
                      "newly_completed": sum(v.get("status") == "completed" and previous.get(k, {}).get("status") != "completed" for k,v in updates.items()),
                      "requests": REQUEST_COUNT, "known_match_ids": len(mapping),
                      "known_series": len(cache), "overdue_unresolved": overdue,
                      "unmatched_tests": sorted(set(unmatched)), "errors": failures, "dry_run": args.dry_run}, indent=2))
    if not args.dry_run:
        if updates != previous:
            save_json(RESULTS, updates)
        if mapping != old_mapping:
            save_json(MAPPING, mapping)
        if cache != old_cache:
            save_json(SERIES_CACHE, cache)
    if failures and not matches:
        raise SystemExit("No provider data retrieved; see errors above.")
    if overdue:
        print("::warning::Unresolved completed-window fixtures: " + ", ".join(overdue))


if __name__ == "__main__":
    main()
