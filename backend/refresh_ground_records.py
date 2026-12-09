"""Download Cricsheet men's Tests and summarize actual match outcomes by venue."""
import argparse
import json
import tempfile
import zipfile
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen
from backend.match_insights import HISTORY, TEAMS, ground_key, summary

URL = "https://cricsheet.org/downloads/tests_male_json.zip"


def build_records(path):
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
            for team in teams:
                if team in TEAMS:
                    r = "D" if result == "draw" else "T" if result == "tie" else "W" if winner == team else "L"
                    records[venue][TEAMS[team]].append(r)
    return dict(source="Cricsheet, ODC-BY 1.0", source_url=URL,
                as_of=max(dates) if dates else None, from_date=min(dates) if dates else None,
                grounds={v: {c: summary(r) for c, r in teams.items()} for v, teams in records.items()})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.archive:
        data = build_records(args.archive)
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
            data = build_records(path)
    if not data["as_of"] or len(data["grounds"]) < 10:
        raise RuntimeError("Incomplete archive; existing records preserved")
    old = json.loads(HISTORY.read_text()) if HISTORY.exists() else {}
    if old.get("as_of") and data["as_of"] < old["as_of"]:
        raise RuntimeError("Archive is older than stored data")
    tmp = HISTORY.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(HISTORY)
    print(f"Loaded {len(data['grounds'])} grounds through {data['as_of']}")


if __name__ == "__main__":
    main()
