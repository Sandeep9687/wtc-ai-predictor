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
TEAMS.update({"rsa": "SA", "nzl": "NZ", "windies": "WI", "saf": "SA"})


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
            return None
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
            code = team(winner.group(1)) if winner else None
            if code == fixture["home_team"]:
                result = "HOME_WIN"
            elif code == fixture["away_team"]:
                result = "AWAY_WIN"
    score = []
    for s in match.get("score") or []:
        if isinstance(s, dict):
            score.append({k: s[k] for k in ("inning", "r", "w", "o") if k in s})
    metadata = {"provider_match_id": match["id"], "start_date": start,
                "result_description": status, "score": score}
    if isinstance(match.get("venue"), str) and match["venue"].strip():
        metadata["venue"] = match["venue"].strip()
    if result:
        return {"status": "completed", "outcome": result, **metadata}
    if match.get("matchStarted") is True and match.get("matchEnded") is False:
        return {"status": "live", "outcome": None, **metadata}
    return None


def merge_results(fixtures, matches, previous, explicit_mapping):
    mapping = dict(explicit_mapping)
    for mid, update in previous.items():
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
        if fixture["status"] == "completed" or previous.get(mid, {}).get("status") == "completed":
            continue
        update = parse_result(match, fixture)
        if update:
            pending.setdefault(mid, []).append(update)
    for mid, candidates in pending.items():
        # Conflicting IDs or final outcomes must never be guessed.
        if len({c["provider_match_id"] for c in candidates}) != 1:
            continue
        completed = [c for c in candidates if c["status"] == "completed"]
        if len({c["outcome"] for c in completed}) > 1:
            continue
        update = completed[0] if completed else candidates[0]
        if any(k != mid and v["provider_match_id"] == update["provider_match_id"]
               for k, v in updates.items()):
            continue
        updates[mid] = update
    return updates, unmatched


def request(key, endpoint, **params):
    url = "https://api.cricapi.com/v1/" + endpoint + "?" + urlencode({"apikey": key, **params})
    try:
        with urlopen(url, timeout=20) as response:
            payload = json.load(response)
    except Exception:
        raise RuntimeError("CricketData request failed (network or HTTP error).") from None
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise RuntimeError("CricketData rejected the request; check your key and quota.")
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--discover-series", action="store_true", help="Look up one active Test series")
    args = parser.parse_args()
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
    try:
        matches = fetch_matches(key, series_ids)
        if not series_ids and (args.discover_series or os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch" or datetime.now(timezone.utc).hour in (0, 8, 16)):
            try:
                matches.extend(discover_active_series(key, fixtures))
            except RuntimeError as exc:
                print(f"Optional series lookup failed: {exc}")
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    updates, unmatched = merge_results(fixtures, matches, previous, mapping)
    changed = sum(previous.get(k) != v for k, v in updates.items())
    print(json.dumps({"provider_matches": len(matches), "changed": changed,
                      "test_matches": sum(isinstance(m, dict) and str(m.get("matchType", "")).lower() == "test" for m in matches),
                      "unmatched_tests": sorted(set(unmatched)), "dry_run": args.dry_run}, indent=2))
    if changed and not args.dry_run:
        tmp = RESULTS.with_suffix(".tmp")
        tmp.write_text(json.dumps(updates, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(RESULTS)


if __name__ == "__main__":
    main()
