"""Read persisted public match updates without making visitor-triggered CricketData calls."""
import json
import logging
import os
import threading
import time
from pathlib import Path
from urllib.request import urlopen

DATA = Path(__file__).resolve().parent / "data"
PUBLIC_URL = "https://raw.githubusercontent.com/Sandeep9687/wtc-ai-predictor/main/backend/data/live_results.json"
LOCK = threading.Lock()
CACHE = None
CHECKED = -float("inf")
OUTCOMES = {"HOME_WIN", "AWAY_WIN", "DRAW", "TIE"}


def load_updates():
    global CACHE, CHECKED
    local = json.loads((DATA / "live_results.json").read_text(encoding="utf-8"))
    url = os.getenv("WTC_RESULTS_URL") or (PUBLIC_URL if os.getenv("VERCEL") else "")
    if not url:
        return local
    with LOCK:
        if time.monotonic() - CHECKED >= 60:
            try:
                with urlopen(url, timeout=4) as response:
                    remote = json.load(response)
                if not isinstance(remote, dict):
                    raise ValueError("Invalid results")
                CACHE = remote
            except Exception:
                logging.warning("Could not refresh match results; using last available snapshot")
            CHECKED = time.monotonic()
        return {**local, **(CACHE or {})}


def overlay_results(fixtures, updates):
    for fixture in fixtures:
        update = updates.get(fixture["match_id"])
        if not isinstance(update, dict):
            continue
        if fixture.get("status") == "completed" and (update.get("status") != "completed" or update.get("outcome") != fixture.get("outcome")):
            continue
        status = update.get("status")
        outcome = update.get("outcome")
        if status == "completed" and outcome in OUTCOMES:
            fixture.update(status=status, outcome=outcome)
            # Preserve the original model predictions; display actual result instead.
            fixture["insights"] = ["Match completed: " + outcome.replace("_", " ")]
        elif status in ("live", "upcoming") and outcome is None:
            fixture["status"] = status
        else:
            continue
        for field in ("start_date", "result_description", "provider_match_id", "venue", "result_source", "archive_match_id"):
            if field in update:
                fixture[field] = update[field]
    return fixtures
