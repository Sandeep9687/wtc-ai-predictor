import unittest
from backend.icc_scores import enrich_icc_scores

class ICCScoresTests(unittest.TestCase):
    def test_official_precedence(self):
        row={"match_id":"WTC25_SL_BAN_1","home_team":"SL","away_team":"BAN","status":"completed","outcome":"DRAW","score":[{"r":1}]}
        enrich_icc_scores([row])
        self.assertEqual(row["score_source"],"ICC")
        self.assertEqual(row["scorecard"]["innings"][0]["runs"],485)
        self.assertEqual(row["outcome"],"DRAW")
    def test_missing_and_conflict(self):
        row={"match_id":"WTC25_SL_BAN_1","home_team":"SL","away_team":"BAN","status":"completed","outcome":"HOME_WIN"}
        enrich_icc_scores([row])
        self.assertNotIn("scorecard",row)
        self.assertEqual(row["outcome"],"HOME_WIN")
