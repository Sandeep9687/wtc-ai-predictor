"""Descriptive Test form and venue history; independent of predictions."""
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from threading import Lock
from urllib.request import urlopen
from backend.match_archive import head_to_head

HISTORY = Path(__file__).resolve().parent / "data/test_ground_records.json"
SOURCE = "https://cricsheet.org/downloads/"
REMOTE = "https://raw.githubusercontent.com/Sandeep9687/wtc-ai-predictor/main/backend/data/test_ground_records.json"
TEAMS = dict(zip(("Australia", "Bangladesh", "England", "India", "New Zealand",
                  "Pakistan", "South Africa", "Sri Lanka", "West Indies"),
                 ("AUS", "BAN", "ENG", "IND", "NZ", "PAK", "SA", "SL", "WI")))
VALID = {"HOME_WIN", "AWAY_WIN", "DRAW", "TIE"}
LOCK = Lock()
CACHE = {}
CHECKED = -float("inf")


def normalize(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


ALIASES = {}
for key, names in {
    "perth stadium": ["Perth Stadium", "Perth Stadium, Perth", "Optus Stadium", "Optus Stadium, Perth"],
    "adelaide oval": ["Adelaide Oval", "Adelaide Oval, Adelaide"],
    "melbourne cricket ground": ["Melbourne Cricket Ground", "Melbourne Cricket Ground (MCG)", "Melbourne Cricket Ground, Melbourne", "MCG"],
    "sydney cricket ground": ["Sydney Cricket Ground", "Sydney Cricket Ground, Sydney", "SCG"],
    "wanderers stadium": ["Wanderers Stadium", "Wanderers Stadium, Johannesburg", "The Wanderers Stadium", "The Wanderers Stadium, Johannesburg"],
    "supersport park": ["SuperSport Park", "SuperSport Park, Centurion"],
    "newlands": ["Newlands", "Newlands, Cape Town", "Newlands Cricket Ground"],
    "vca jamtha": ["Nagpur", "Vidarbha Cricket Association Stadium", "Vidarbha Cricket Association Stadium, Jamtha", "Vidarbha Cricket Association Stadium, Nagpur"],
    "ma chidambaram stadium": ["Chennai", "MA Chidambaram Stadium", "MA Chidambaram Stadium, Chepauk", "MA Chidambaram Stadium, Chepauk, Chennai"],
    "barsapara cricket stadium": ["Guwahati", "Barsapara Cricket Stadium", "Barsapara Cricket Stadium, Guwahati", "Assam Cricket Association Stadium, Guwahati"],
    "jsca international stadium": ["Ranchi", "JSCA International Stadium Complex", "JSCA International Stadium Complex, Ranchi"],
    "narendra modi stadium": ["Ahmedabad", "Narendra Modi Stadium", "Narendra Modi Stadium, Ahmedabad"],
}.items():
    for name in names:
        ALIASES[normalize(name)] = key


def ground_key(value):
    key = normalize(value)
    return None if key in ("", "tba", "tbd", "unknown", "to be announced") else ALIASES.get(key, key)


def load_history():
    global CACHE, CHECKED
    local = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else {}
    if not os.getenv("VERCEL"):
        return local
    with LOCK:
        if time.monotonic() - CHECKED >= 300:
            try:
                with urlopen(REMOTE, timeout=4) as response:
                    remote = json.load(response)
                if isinstance(remote, dict) and isinstance(remote.get("grounds"), dict):
                    CACHE = remote
            except (OSError, ValueError):
                pass
            CHECKED = time.monotonic()
        return CACHE if CACHE and (CACHE.get("as_of") or "") >= (local.get("as_of") or "") else local


def summary(results):
    return dict(played=len(results), wins=results.count("W"), losses=results.count("L"),
                draws=results.count("D"), ties=results.count("T"),
                win_pct=round(100 * results.count("W") / len(results), 1) if results else None)


def result_for(f, code):
    if f["outcome"] == "DRAW":
        return "D"
    if f["outcome"] == "TIE":
        return "T"
    winner = f["home_team"] if f["outcome"] == "HOME_WIN" else f["away_team"]
    return "W" if code == winner else "L"


def sort_key(f):
    dt = datetime.min
    for fmt in ("%Y-%m-%d", "%b %Y", "%B %Y"):
        try:
            dt = datetime.strptime(f.get("start_date", ""), fmt)
            break
        except (ValueError, TypeError):
            pass
    suffix = f["match_id"].rsplit("_", 1)[-1]
    return dt, int(suffix) if suffix.isdigit() else 0


def add_insights(fixtures, history, archive=None):
    completed = sorted([f for f in fixtures if f.get("status") == "completed" and f.get("outcome") in VALID],
                       key=sort_key, reverse=True)
    for f in fixtures:
        if f["status"] == "completed":
            continue
        venue = ground_key(f.get("venue"))
        teams = []
        for code in (f["home_team"], f["away_team"]):
            past = [m for m in completed if code in (m["home_team"], m["away_team"])]
            recent = [dict(result=result_for(m, code), date=m["start_date"],
                           opponent=m["away_team"] if code == m["home_team"] else m["home_team"])
                      for m in past[:5]]
            record = None
            scope = None
            if venue:
                archive = history.get("grounds", {}).get(venue, {}).get(code)
                if archive and archive["played"]:
                    record, scope = archive, "Cricsheet historical sample"
                else:
                    at_ground = [result_for(m, code) for m in past if ground_key(m.get("venue")) == venue]
                    if at_ground:
                        record, scope = summary(at_ground), "Recorded WTC fixtures only"
            teams.append(dict(code=code, recent=recent, form=summary([r["result"] for r in recent]),
                              ground=record, ground_scope=scope))
        pair = {f["home_team"], f["away_team"]}
        h2h = [result_for(m, f["home_team"]) for m in completed if {m["home_team"], m["away_team"]} == pair]
        f["match_insights"] = dict(teams=teams, venue=f["venue"] if venue else None,
                                   archive_as_of=history.get("as_of"), head_to_head=summary(h2h),
                                   historical_head_to_head=head_to_head(f, archive or {}))
    return fixtures
