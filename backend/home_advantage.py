"""Transparent, configurable post-model home advantage for the five requested teams."""
import math

HOME_ADVANTAGE_TEAMS = frozenset({"IND", "SA", "ENG", "AUS", "NZ"})
HOME_ADVANTAGE_BONUS = 0.10  # 10 percentage points, taken from away-win probability
PROB_FIELDS = ("prob_home_win", "prob_draw", "prob_away_win")


def adjust_fixture_probabilities(fixtures):
    """Apply once to freshly loaded fixture rows; never change completed results."""
    for fixture in fixtures:
        if fixture.get("status") == "completed" or fixture.get("outcome"):
            continue
        try:
            values = [float(fixture.get(k)) for k in PROB_FIELDS]
            total = sum(values)
            if not all(math.isfinite(v) and v >= 0 for v in values) or not math.isfinite(total) or total <= 0:
                raise ValueError("Invalid probabilities")
            home, draw, away = (v / total for v in values)
        except (TypeError, ValueError, OverflowError):
            home, draw, away = 0.33, 0.34, 0.33
        bonus = min(HOME_ADVANTAGE_BONUS, away) if fixture.get("home_team") in HOME_ADVANTAGE_TEAMS else 0.0
        fixture.update(zip(PROB_FIELDS, (home + bonus, draw, away - bonus)))
        fixture["home_advantage_pp"] = round(bonus * 100, 2)
    return fixtures
