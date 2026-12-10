"""Official ICC scorecard snapshot. Display metadata only; standings stay locked."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
ICC_RESULTS = "https://www.icc-cricket.com/tournaments/world-test-championship/matches"


def enrich_icc_scores(fixtures, records=None):
    if records is None:
        records = json.loads((DATA / "icc_completed_scores.json").read_text(encoding="utf-8"))
    for f in fixtures:
        if f.get("status") != "completed":
            continue
        r = records.get(f["match_id"])
        if r and all(r.get(k) == f.get(k) for k in ("home_team", "away_team", "outcome")):
            f["scorecard"] = {**r, "city": None}
            f["start_date"] = r["start_date"]
            f["venue"] = r["venue"]
            f["score_source"] = "ICC"
            f["score_source_url"] = r["source_url"]
        elif f.get("score"):
            # Preserve earlier API snapshots and future API results, labelled honestly.
            f["score_source"] = "CricketData"
            f["score_source_url"] = ICC_RESULTS
        else:
            f["score_source_url"] = ICC_RESULTS
    return fixtures
