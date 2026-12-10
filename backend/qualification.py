"""Qualification exploration and individual final PCT bounds."""
import numpy as np
from backend.wtc_engine import WTC_TEAMS, compute_standings

OUTCOMES = ("HOME_WIN", "DRAW", "AWAY_WIN")


def eligible_picks(fixtures, picks):
    ids = {f.match_id for f in fixtures if f.status != "completed" and not f.outcome}
    return {k: v for k, v in (picks or {}).items() if k in ids and v in (*OUTCOMES, "TIE")}


def setup(fixtures, picks):
    picks = eligible_picks(fixtures, picks)
    table = {t.code: t for t in compute_standings(fixtures, picks)}
    codes = list(WTC_TEAMS)
    ix = {c: i for i, c in enumerate(codes)}
    unlocked = [f for f in fixtures if f.status != "completed" and not f.outcome and f.match_id not in picks]
    totals = np.array([sum(c in (f.home_team, f.away_team) for f in fixtures) for c in codes])
    raw = np.array([12*table[c].wins + 4*table[c].draws + 6*table[c].ties - table[c].penalty_points for c in codes])
    remaining = np.zeros(len(codes), dtype=int)
    for f in unlocked:
        raw[ix[f.home_team]] -= f.home_penalty
        raw[ix[f.away_team]] -= f.away_penalty
        remaining[ix[f.home_team]] += 1
        remaining[ix[f.away_team]] += 1
    return picks, table, codes, ix, unlocked, totals, raw, remaining


def pct_ranges(fixtures, picks=None):
    _, table, codes, _, _, totals, raw, remaining = setup(fixtures, picks)
    denominator = np.maximum(12*totals, 1)
    low = np.round(100*np.maximum(raw, 0)/denominator, 2)
    high = np.round(100*np.maximum(raw+12*remaining, 0)/denominator, 2)
    return {c: {"min_pct": float(low[i]), "max_pct": float(high[i]), "current_pct": table[c].pct,
                "remaining": int(remaining[i])} for i,c in enumerate(codes)}


def explore(fixtures, team, picks=None, samples=16000):
    """Sample paths; neither an exhaustive proof nor a probability estimate."""
    picks, table, codes, ix, unlocked, totals, raw, remaining = setup(fixtures, picks)
    target = ix[team]
    n = max(3, min(samples, 20000)) if unlocked else 1
    rng = np.random.default_rng(2027)
    choices = rng.integers(0, 3, size=(n, len(unlocked)), dtype=np.int8)
    points = np.tile(raw, (n, 1))
    wins = np.tile([table[c].wins for c in codes], (n, 1))
    added = np.zeros(n, dtype=int)
    for j,f in enumerate(unlocked):
        probs = np.array([f.prob_home_win, f.prob_draw, f.prob_away_win])
        favorite = int(np.argmax(probs)) if np.isfinite(probs).all() and (probs >= 0).all() and probs.sum() else 1
        choices[0,j] = favorite
        choices[1,j] = 0 if f.home_team == team else 2 if f.away_team == team else favorite
        choices[2,j] = 2 if f.home_team == team else 0 if f.away_team == team else favorite
        h,a = ix[f.home_team],ix[f.away_team]
        home,draw,away = choices[:,j]==0,choices[:,j]==1,choices[:,j]==2
        points[:,h] += 12*home+4*draw
        points[:,a] += 12*away+4*draw
        wins[:,h] += home
        wins[:,a] += away
        if h==target: added += home
        elif a==target: added += away
    points = np.maximum(points,0)
    pct = np.round(100*points/np.maximum(12*totals,1),2)
    p,w,pt = pct[:,target:target+1],wins[:,target:target+1],points[:,target:target+1]
    better = (pct>p)|((pct==p)&((wins>w)|((wins==w)&(points>pt))))
    equal = (pct==p)&(wins==w)&(points==pt)
    best = 1+better.sum(axis=1)
    worst = better.sum(axis=1)+equal.sum(axis=1)
    candidates = np.flatnonzero(worst<=2)
    result = {"team":team,"samples":n,"team_remaining":int(remaining[target]),
              "range":pct_ranges(fixtures,picks)[team],"best_rank_found":int(best.min()),
              "worst_rank_found":int(worst.max()),"minimum_wins_found":None,"example":None}
    if len(candidates):
        order = np.lexsort((-pct[candidates,target],worst[candidates],added[candidates]))
        i = int(candidates[order[0]])
        example = {**picks,**{f.match_id:OUTCOMES[int(choices[i,j])] for j,f in enumerate(unlocked)}}
        final = compute_standings(fixtures,example)
        result["minimum_wins_found"] = int(added[i])
        result["example"] = {"picks":example,"rank":next(j for j,t in enumerate(final,1) if t.code==team),
            "pct":next(t.pct for t in final if t.code==team),"finalists":[t.code for t in final[:2]],
            "matches":[{"match_id":f.match_id,"home_team":f.home_team,"away_team":f.away_team,
                        "date":f.start_date,"outcome":example[f.match_id]} for f in unlocked]}
    return result
