import unittest
import json
import tempfile
import zipfile
from pathlib import Path
from backend.match_insights import add_insights, ground_key
from backend.refresh_ground_records import build_records

def row(mid, outcome=None, venue="Perth Stadium"):
    return dict(match_id=mid, home_team="AUS", away_team="NZ", start_date="Nov 2026",
                venue=venue, outcome=outcome, status="completed" if outcome else "upcoming")

class TestInsights(unittest.TestCase):
    def test_form(self):
        rows = [row("m_1", "HOME_WIN"), row("m_2", "DRAW"), row("m_3", venue="Optus Stadium")]
        i = add_insights(rows, {})[-1]["match_insights"]
        self.assertEqual([r["result"] for r in i["teams"][0]["recent"]], ["D", "W"])
        self.assertEqual([r["result"] for r in i["teams"][1]["recent"]], ["D", "L"])
        self.assertEqual(i["teams"][0]["ground"]["played"], 2)
        self.assertIsNone(rows[-1]["outcome"])

    def test_missing(self):
        i = add_insights([row("m_1", venue="TBA")], {})[0]["match_insights"]
        self.assertIsNone(i["venue"])
        self.assertIsNone(i["teams"][0]["ground"])
        self.assertIsNone(i["teams"][0]["form"]["win_pct"])
        self.assertNotEqual(ground_key("WACA Ground"), ground_key("Perth Stadium"))

    def test_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tests.zip"
            with zipfile.ZipFile(path, "w") as z:
                for n, outcome in enumerate([{"winner": "Australia"}, {"result": "draw"}, {"result": "no result"}]):
                    z.writestr(str(n) + ".json", json.dumps({"info": {
                        "gender": "male", "match_type": "Test", "venue": "Perth Stadium",
                        "teams": ["Australia", "New Zealand"], "dates": ["2025-01-01"], "outcome": outcome}}))
            data = build_records(path)
        i = add_insights([row("m_1", venue="Optus Stadium")], data)[0]["match_insights"]
        self.assertEqual(i["teams"][0]["ground"]["win_pct"], 50.0)
        self.assertEqual(i["teams"][0]["ground"]["played"], 2)
