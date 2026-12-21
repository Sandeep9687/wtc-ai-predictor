from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

from backend import update_results as sync
from backend.poll_budget import plan

NOW = datetime(2026, 12, 21, 10, 17, tzinfo=timezone.utc)
F = dict(match_id="WTC27_AUS_NZ_2", home_team="AUS", away_team="NZ",
         start_date="2026-12-17", status="upcoming", outcome=None)
IDS = {F["match_id"]: "aus"}
M = dict(id="aus", name="Australia vs New Zealand, 2nd Test", matchType="test",
         teams=["Australia","New Zealand"], date="2026-12-17", status="Match drawn",
         matchEnded=True, matchStarted=True)


class PollTests(TestCase):
    def test_rolling_day_and_duplicate(self):
        history = []
        for i in range(192):
            now = NOW + timedelta(minutes=15*i)
            count, mode, turn = plan(now, history, [F], IDS, {})
            self.assertEqual((count, mode, turn), (1, "active", i))
            history.append(dict(name=f"wtc-budget-1-{turn}-123-1", created_at=now.isoformat()))
            self.assertEqual(plan(now, history, [F], IDS, {})[0], 0)
        history[-1]["created_at"] = (now-timedelta(minutes=16)).isoformat()
        self.assertEqual(plan(now, history, [F], IDS, {})[0], 0)

    def test_off_day_and_unknown_ids(self):
        self.assertEqual(plan(NOW, [], [], {}, {})[:2], (2, "discover"))
        self.assertEqual(plan(NOW + timedelta(minutes=15), [], [], {}, {})[0], 0)
        self.assertEqual(plan(NOW, [], [F], {}, {})[:2], (2, "discover"))

    def test_day_five_and_completed(self):
        self.assertEqual(sync.active_fixtures([F], {}, NOW.date()), [F])
        self.assertEqual(sync.active_fixtures([F], {F["match_id"]: {"status":"completed"}}, NOW.date()), [])

    def test_one_call_result(self):
        with patch.object(sync, "request", return_value={"data":M}) as req:
            updates, *_ = sync.poll_active("test", [F], {}, IDS.copy(), [F], 0)
            req.assert_called_once_with("test", "match_info", id="aus")
            self.assertEqual(updates[F["match_id"]]["outcome"], "DRAW")

    def test_simultaneous_rotation(self):
        other = dict(F, match_id="WTC27_SA_ENG_1", home_team="SA", away_team="ENG")
        fixtures = [F, other]
        mapping = {**IDS, other["match_id"]: "sa"}
        with patch.object(sync, "request", side_effect=[{"data":[]},{"data":M},{"data":[]},{"data":{"id":"sa"}}]) as req:
            for i in range(4):
                sync.poll_active("test", fixtures, {}, mapping, fixtures, i)
            self.assertEqual([c.kwargs.get("id") for c in req.call_args_list], [None,"aus",None,"sa"])
