import pandas as pd
import pytest

from csmpa.features.players import PlayerSkill


def _maps(player, ratings, team=1, start=0):
    return [{"match_id": start + i, "player_id": player, "team_id": team, "rating": r, "ts": (start + i) * 100}
            for i, r in enumerate(ratings)]


def test_shrinks_small_samples_and_ignores_future():
    rows = _maps(1, [1.4] * 3) + _maps(2, [1.4] * 60, start=1000)
    sk = PlayerSkill(pd.DataFrame(rows), {})
    few, n_few = sk.skill(1, 10_000)
    many, _ = sk.skill(2, 10**9)
    assert n_few == 3 and 1.0 < few < many < 1.4  # three great maps are not yet a star
    assert sk.skill(2, 1000 * 100)[1] == 0          # nothing before the first map


def test_opponent_adjustment():
    rows = _maps(1, [1.1] * 30) + _maps(2, [1.1] * 30, team=2, start=100)
    opp = {(i, 1): 1700.0 for i in range(30)} | {(100 + i, 2): 1400.0 for i in range(30)}
    sk = PlayerSkill(pd.DataFrame(rows), opp)
    assert sk.skill(1, 10**9)[0] > sk.skill(2, 10**9)[0]


def test_team_profile():
    rows = _maps(1, [1.3] * 40) + sum((_maps(p, [1.0] * 40) for p in (2, 3, 4)), []) + _maps(5, [0.8] * 40)
    prof = PlayerSkill(pd.DataFrame(rows), {}).team_profile([1, 2, 3, 4, 5], 10**9)
    assert prof["star"] > prof["depth"] > prof["weakest"]
    assert prof["depth"] == pytest.approx((1.0 * 3 + prof["weakest"]) / 4, abs=1e-9)
