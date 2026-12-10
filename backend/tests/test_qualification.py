import unittest
from backend.wtc_engine import Fixture, compute_standings
from backend.qualification import pct_ranges, explore

class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.fixtures = [Fixture("a","Series","IND","AUS","Ground","2026-01-01","completed","HOME_WIN"),
                         Fixture("b","Series","IND","AUS","Ground","2027-01-01","upcoming"),
                         Fixture("c","Series","SA","NZ","Ground","2027-01-01","upcoming")]
    def test_bounds(self):
        r=pct_ranges(self.fixtures)["IND"]
        self.assertEqual((r["min_pct"],r["max_pct"]),(50.0,100.0))
    def test_locked(self):
        r=pct_ranges(self.fixtures,{"a":"AWAY_WIN","b":"DRAW"})["IND"]
        self.assertEqual(r["min_pct"],66.67)
        self.assertEqual(r["max_pct"],66.67)
    def test_example(self):
        result=explore(self.fixtures,"IND",{"b":"DRAW"},samples=100)
        self.assertIsNotNone(result["example"])
        picks=result["example"]["picks"]
        self.assertEqual(picks["b"],"DRAW")
        self.assertNotIn("a",picks)
        self.assertIn("IND",[t.code for t in compute_standings(self.fixtures,picks)[:2]])
    def test_no_unlocked(self):
        result=explore(self.fixtures,"IND",{"b":"HOME_WIN","c":"DRAW"})
        self.assertEqual(result["samples"],1)
        self.assertEqual(result["minimum_wins_found"],0)
