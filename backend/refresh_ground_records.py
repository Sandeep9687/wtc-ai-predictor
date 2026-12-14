"""Download Cricsheet men's Tests and summarize actual match outcomes by venue."""
import argparse
import json
import tempfile
import zipfile
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen
from backend.match_insights import HISTORY, TEAMS, ground_key, summary
from backend.update_results import FIXTURES, RESULTS, read_json, save_json

URL = "https://cricsheet.org/downloads/tests_male_json.zip"


def build_records(path, match_results=None):
    records = defaultdict(lambda: defaultdict(list))
    dates = []
    seen = set()
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            if not member.filename.endswith(".json") or member.file_size > 20_000_000:
                continue
            mid = Path(member.filename).stem
            if mid in seen:
                continue
            seen.add(mid)
            info = json.loads(archive.read(member)).get("info", {})
            if info.get("match_type") != "Test" or info.get("gender") != "male":
                continue
            teams = info.get("teams", [])
            venue = ground_key(info.get("venue"))
            outcome = info.get("outcome", {})
            winner, result = outcome.get("winner"), outcome.get("result")
            if not venue or len(teams) != 2 or not info.get("dates"):
                continue
            if winner not in teams and result not in ("draw", "tie"):
                continue
            dates.extend(info["dates"])
            if match_results is not None and min(info["dates"]) >= "2025-06-17" and all(t in TEAMS for t in teams):
                match_results.append({"teams": [TEAMS[t] for t in teams], "start_date": min(info["dates"]), "venue": info.get("venue"), "winner": TEAMS.get(winner), "result": result, "archive_id": mid})
            for team in teams:
                if team in TEAMS:
                    r = "D" if result == "draw" else "T" if result == "tie" else "W" if winner == team else "L"
                    records[venue][TEAMS[team]].append(r)
    return dict(source="Cricsheet, ODC-BY 1.0", source_url=URL,
                as_of=max(dates) if dates else None, from_date=min(dates) if dates else None,
                grounds={v: {c: summary(r) for c, r in teams.items()} for v, teams in records.items()})


def recover_results(fixtures, previous, archive):
    """Only exact dated WTC fixtures; never guess a month or replace a final."""
    updates = dict(previous)
    for f in fixtures:
        mid = f["match_id"]
        if f["status"] == "completed" or previous.get(mid, {}).get("status") == "completed":
            continue
        pair = {f["home_team"], f["away_team"]}
        candidates = [m for m in archive if set(m["teams"]) == pair and m["start_date"] == f["start_date"]]
        if len(candidates) != 1:
            continue
        m = candidates[0]
        if m["result"] == "draw":
            outcome = "DRAW"
        elif m["result"] == "tie":
            outcome = "TIE"
        elif m["winner"] in pair:
            outcome = "HOME_WIN" if m["winner"] == f["home_team"] else "AWAY_WIN"
        else:
            continue
        updates[mid] = {**previous.get(mid, {}), "status": "completed", "outcome": outcome,
                        "start_date": m["start_date"], "venue": m["venue"] or f["venue"],
                        "result_source": "Cricsheet", "archive_match_id": m["archive_id"],
                        "result_description": "Match drawn" if outcome == "DRAW" else "Match tied" if outcome == "TIE" else "Match completed"}
    return updates


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    match_results = []
    if args.archive:
        data = build_records(args.archive, match_results)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tests.zip"
            with urlopen(URL, timeout=90) as response, path.open("wb") as out:
                total = 0
                while chunk := response.read(1024 * 1024):
                    total += len(chunk)
                    if total > 300_000_000:
                        raise RuntimeError("Archive unexpectedly large")
                    out.write(chunk)
            data = build_records(path, match_results)
    if not data["as_of"] or len(data["grounds"]) < 10:
        raise RuntimeError("Incomplete archive; existing records preserved")
    old = json.loads(HISTORY.read_text()) if HISTORY.exists() else {}
    if old.get("as_of") and data["as_of"] < old["as_of"]:
        raise RuntimeError("Archive is older than stored data")
    tmp = HISTORY.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(HISTORY)
    print(f"Loaded {len(data['grounds'])} grounds through {data['as_of']}")
    previous = read_json(RESULTS, {})
    updates = recover_results(read_json(FIXTURES, []), previous, match_results)
    if updates != previous:
        save_json(RESULTS, updates)
    print("Archive result recovery:", sum(previous.get(k) != v for k,v in updates.items()))


if __name__ == "__main__":
    main()
