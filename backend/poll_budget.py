"""Reserve CricketData requests before API access, including failed runs."""
import json
import os
import sys
from datetime import datetime, timezone

from backend.update_results import FIXTURES, RESULTS, MAPPING, read_json, active_fixtures


def plan(now, artifacts, active, mapping, previous):
    used = 0
    turn = 0
    slot = int(now.timestamp()) // 900
    for item in artifacts:
        name = item["name"]
        if not name.startswith("wtc-budget-"):
            continue
        when = datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
        if (now - when).total_seconds() >= 86400:
            continue
        if int(when.timestamp()) // 900 == slot:
            return 0, "skip", 0
        used += int(name.split("-")[2])
        turn = max(turn, int(name.split("-")[3]) + 1)
    known = all(mapping.get(f["match_id"]) or previous.get(f["match_id"], {}).get("provider_match_id")
                for f in active)
    # Discovery needs a series search plus a validation request. Keep it
    # hourly, including when active Tests still lack provider identities.
    if not active or (not known and slot % 4 == 1 and used <= 94):
        if slot % 4 != 1 or used > 94:
            return 0, "skip", turn
        return 2, "discover", turn
    return (1, "active", turn) if used < 96 else (0, "skip", turn)


if __name__ == "__main__":
    now = datetime.now(timezone.utc)
    previous = read_json(RESULTS, {})
    active = active_fixtures(read_json(FIXTURES, []), previous, now.date())
    count, mode, turn = plan(now, json.load(sys.stdin), active, read_json(MAPPING, {}), previous)
    print(f"CricketData: {mode}, reserving {count} request(s)")
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"count={count}\nmode={mode}\nturn={turn}", file=out)
