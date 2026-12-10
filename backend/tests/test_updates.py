import unittest
from backend.update_results import merge_results, identify, date_matches
from backend.live_results import overlay_results

F = {"match_id": "WTC26_PAK_SL_2", "home_team": "PAK", "away_team": "SL",
     "start_date": "Nov 2026", "status": "upcoming", "outcome": None}
M = {"id": "provider-1", "name": "Pakistan vs Sri Lanka, 2nd Test",
     "teams": ["Sri Lanka", "Pakistan"], "date": "2026-11-12",
     "matchType": "test", "matchStarted": True, "matchEnded": True,
     "status": "Sri Lanka won by 5 wickets"}

class UpdateTests(unittest.TestCase):
    def test_results(self):
        for status, outcome in [("Pakistan won by 4 wickets", "HOME_WIN"),
                                ("Sri Lanka won by 5 wickets", "AWAY_WIN"),
                                ("Match drawn", "DRAW"), ("Match tied", "TIE")]:
            updates, _ = merge_results([F], [{**M, "status": status}], {}, {})
            self.assertEqual(updates[F["match_id"]]["outcome"], outcome)

    def test_future_fixture_metadata(self):
        from datetime import date, timedelta
        start = (date.today() + timedelta(days=5)).isoformat()
        f = {**F, "start_date": start}
        m = {**M, "date": start, "matchStarted": False, "matchEnded": False, "status": "Match not started", "venue": "New venue"}
        updates, _ = merge_results([f], [m], {}, {})
        row = overlay_results([dict(f)], updates)[0]
        self.assertEqual(row["status"], "upcoming")
        self.assertEqual(row["venue"], "New venue")
        self.assertIsNone(row["outcome"])

    def test_live(self):
        updates, _ = merge_results([F], [{**M, "matchEnded": False, "status": "Day 2"}], {}, {})
        self.assertEqual(updates[F["match_id"]]["status"], "live")

    def test_wrong_match(self):
        for change in [{"name": "Pakistan vs Sri Lanka, 1st Test"},
                       {"date": "2026-10-12"}, {"matchType": "odi"},
                       {"name": "Pakistan vs Sri Lanka"}]:
            self.assertIsNone(identify({**M, **change}, [F], {}))

    def test_utc_date_boundary(self):
        from datetime import date
        self.assertTrue(date_matches("2027-01-04", date(2027, 1, 3)))
        self.assertFalse(date_matches("2027-01-04", date(2027, 1, 2)))

    def test_manual_mapping(self):
        self.assertEqual(identify({**M, "date": "2026-10-12"}, [F],
                                  {F["match_id"]: M["id"]}), F)

    def test_abandoned(self):
        self.assertEqual(merge_results([F], [{**M, "status": "Match abandoned"}], {}, {})[0], {})

    def test_conflict(self):
        self.assertEqual(merge_results([F], [M, {**M, "id": "other"}], {}, {})[0], {})

    def test_idempotent(self):
        updates, _ = merge_results([F], [M], {}, {})
        self.assertEqual(merge_results([F], [M], updates, {})[0], updates)

    def test_skip_historical_completed(self):
        f={**F,"status":"completed","outcome":"AWAY_WIN"}
        updates,_=merge_results([f],[{**M,"score":[{"r":250}]}],{}, {})
        self.assertEqual(updates,{})
    def test_lock_newly_completed(self):
        updates,_=merge_results([F],[M],{}, {})
        changed,_=merge_results([F],[{**M,"status":"Pakistan won by 4 wickets"}],updates,{})
        self.assertEqual(changed,updates)
    def test_live_to_final(self):
        live={**M,"matchEnded":False,"status":"Day 2","score":[{"r":50}]}
        prior,_=merge_results([F],[live],{}, {})
        self.assertEqual(prior[F["match_id"]]["status"],"live")
        final,_=merge_results([F],[M],prior,{})
        self.assertEqual(final[F["match_id"]]["status"],"completed")
        self.assertNotIn("score",final[F["match_id"]])
        self.assertEqual(final[F["match_id"]]["outcome"],"AWAY_WIN")
    def test_overlay(self):
        updates, _ = merge_results([F], [M], {}, {})
        row = overlay_results([{**F, "prob_home_win": .5}], updates)[0]
        self.assertEqual(row["status"], "completed")
        self.assertEqual(row["prob_home_win"], .5)
        self.assertEqual(overlay_results([{**F, "status": "completed", "outcome": "DRAW"}],
                                         updates)[0]["outcome"], "DRAW")


if __name__ == "__main__":
    unittest.main()
