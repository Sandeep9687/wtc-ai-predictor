"""Compact score summaries, separate from the official standings and ML model."""
import json
import os
import re
import time
from pathlib import Path
from threading import Lock
from urllib.request import urlopen

DATA = Path(__file__).resolve().parent / "data"
ARCHIVE = DATA / "test_match_archive.json"
REMOTE = "https://raw.githubusercontent.com/Sandeep9687/wtc-ai-predictor/main/backend/data/test_match_archive.json"
CYCLES = ("2019-21", "2021-23", "2023-25")
LOCK = Lock()
CACHE = None
CHECKED = -float("inf")


def load_archive():
    global CACHE, CHECKED
    local = json.loads(ARCHIVE.read_text(encoding="utf-8")) if ARCHIVE.exists() else {}
    if not os.getenv("VERCEL"):
        return local
    with LOCK:
        if time.monotonic() - CHECKED >= 300:
            try:
                with urlopen(REMOTE, timeout=4) as response:
                    remote = json.load(response)
                if isinstance(remote, dict) and isinstance(remote.get("matches"), list):
                    CACHE = remote
            except (OSError, ValueError):
                pass
            CHECKED = time.monotonic()
        return CACHE if CACHE and (CACHE.get("as_of") or "") >= (local.get("as_of") or "") else local


def result_code(match, code):
    if match.get("result") == "draw":
        return "D"
    if match.get("result") == "tie":
        return "T"
    return "W" if match.get("winner") == code else "L"


def record(rows, code):
    results = [result_code(m, code) for m in rows]
    return {"played": len(results), "wins": results.count("W"), "losses": results.count("L"),
            "draws": results.count("D"), "ties": results.count("T"),
            "win_pct": round(100 * results.count("W") / len(results), 1) if results else None}


def head_to_head(fixture, archive):
    home, away = fixture["home_team"], fixture["away_team"]
    pair = {home, away}
    matches = [m for m in archive.get("matches", []) if m.get("cycle") in CYCLES
               and set(m.get("teams", [])) == pair]
    matches.sort(key=lambda m: m["start_date"], reverse=True)
    return {"cycles": list(CYCLES), "coverage": archive.get("coverage", {}),
            "ready": bool(archive.get("coverage")),
            "overall": {c: record(matches, c) for c in (home, away)},
            "at_home": {c: record([m for m in matches if m.get("host") == c], c) for c in (home, away)},
            "away": {c: record([m for m in matches if m.get("host") in pair - {c}], c) for c in (home, away)},
            "neutral": {c: record([m for m in matches if m.get("neutral")], c) for c in (home, away)},
            "matches": matches}


def outcome_for(m, f):
    if m.get("result") == "draw":
        return "DRAW"
    if m.get("result") == "tie":
        return "TIE"
    return "HOME_WIN" if m.get("winner") == f["home_team"] else "AWAY_WIN"


def enrich_completed(fixtures, archive):
    """Attach archive metadata only when match identity and result agree.
    Never modify the underlying outcome or points calculation."""
    from datetime import datetime
    matches = [m for m in archive.get("matches", []) if m.get("cycle") == "2025-27"]
    used = set()
    for f in fixtures:
        if f.get("status") != "completed":
            continue
        pair = {f["home_team"], f["away_team"]}
        candidates = [m for m in matches if set(m["teams"]) == pair and m["id"] not in used
                      and (not m.get("host") or m["host"] == f["home_team"])]
        value = f.get("start_date", "")
        exact = [m for m in candidates if m["start_date"] == value]
        if not exact:
            month = None
            for fmt in ("%b %Y", "%B %Y"):
                try:
                    month = datetime.strptime(value, fmt).strftime("%Y-%m")
                    break
                except (TypeError, ValueError):
                    pass
            ordinal = f.get("match_id", "").rsplit("_", 1)[-1]
            if month and ordinal.isdigit():
                exact = [m for m in candidates if m["start_date"][:7] == month
                         and m.get("match_number") == int(ordinal)]
        if len(exact) != 1:
            continue
        m = exact[0]
        if outcome_for(m, f) != f.get("outcome"):
            f["scorecard_note"] = "Archived result differs from stored fixture; scorecard withheld pending verification."
            continue
        used.add(m["id"])
        f["scorecard"] = m
    return fixtures
