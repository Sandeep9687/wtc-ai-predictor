import unittest
from backend.home_advantage import adjust_fixture_probabilities, HOME_ADVANTAGE_TEAMS

class HomeAdvantageTests(unittest.TestCase):
    def row(self, team="IND", status="upcoming", probs=(.4,.25,.35), outcome=None):
        return dict(home_team=team, status=status, outcome=outcome,
                    prob_home_win=probs[0], prob_draw=probs[1], prob_away_win=probs[2])
    def test_selected_teams(self):
        for team in HOME_ADVANTAGE_TEAMS:
            row=self.row(team)
            adjust_fixture_probabilities([row])
            self.assertAlmostEqual(row["prob_home_win"],.5)
            self.assertAlmostEqual(row["prob_draw"],.25)
            self.assertAlmostEqual(row["prob_away_win"],.25)
            self.assertEqual(row["home_advantage_pp"],10)
    def test_other_teams(self):
        row=self.row("PAK")
        adjust_fixture_probabilities([row])
        self.assertAlmostEqual(row["prob_home_win"],.4)
        self.assertEqual(row["home_advantage_pp"],0)
    def test_completed_unchanged(self):
        row=self.row(status="completed",outcome="AWAY_WIN",probs=(0,0,1))
        before=dict(row)
        adjust_fixture_probabilities([row])
        self.assertEqual(row,before)
    def test_low_away_probability(self):
        row=self.row(probs=(.85,.12,.03))
        adjust_fixture_probabilities([row])
        self.assertAlmostEqual(row["prob_home_win"],.88)
        self.assertEqual(row["prob_away_win"],0)
        self.assertEqual(row["home_advantage_pp"],3)
    def test_invalid_probabilities(self):
        row=self.row(probs=(None,float("nan"),0))
        adjust_fixture_probabilities([row])
        self.assertAlmostEqual(sum(row[k] for k in ("prob_home_win","prob_draw","prob_away_win")),1)
        self.assertAlmostEqual(row["prob_home_win"],.43)
