import pandas as pd
import pytest

from csmpa.features.veto import VetoModel, series_prob_from_maps

POOL = ["Ancient", "Anubis", "Dust2", "Inferno", "Mirage", "Nuke", "Train"]
DAY = 86400


def test_series_prob_from_maps():
    assert series_prob_from_maps([0.7], 1) == pytest.approx(0.7)
    p1, p2, p3 = 0.6, 0.3, 0.8
    assert series_prob_from_maps([p1, p2, p3], 3) == pytest.approx(p1 * p2 + p1 * (1 - p2) * p3 + (1 - p1) * p2 * p3)
    assert series_prob_from_maps([0.5] * 5, 5) == pytest.approx(0.5)


def _history():
    """Team 1 always bans Nuke first and picks Mirage; team 2 always bans Train first and picks Inferno."""
    vetoes, matches = [], []
    for i in range(20):
        matches.append({"match_id": i, "ts": i * DAY})
        order = [(1, "removed", "Nuke"), (2, "removed", "Train"), (1, "picked", "Mirage"), (2, "picked", "Inferno"),
                 (1, "removed", "Ancient"), (2, "removed", "Anubis")]
        for step, (team, action, mp) in enumerate(order, 1):
            vetoes.append({"match_id": i, "step": step, "team_id": team, "action": action, "map": mp})
        vetoes.append({"match_id": i, "step": 7, "team_id": None, "action": "left_over", "map": "Dust2"})
    return pd.DataFrame(vetoes), pd.DataFrame(matches)


def test_veto_simulation_follows_habits():
    vetoes, matches = _history()
    model = VetoModel(vetoes, matches)
    assert model.active_pool(30 * DAY) == POOL
    sim = model.simulate(1, 2, 30 * DAY, 3, 1500, 1500, {"Mirage": 80}, {"Inferno": 80})
    played = {d["map"]: d["p_played"] for d in sim["maps"]}
    assert played["Mirage"] > 0.8 and played["Inferno"] > 0.8  # each team's habitual pick
    assert played["Nuke"] < 0.15 and played["Train"] < 0.15    # each team's habitual first ban
    assert 0.3 < sim["p_series"] < 0.7                         # symmetric map strengths


def test_veto_needs_history():
    vetoes, matches = _history()
    assert VetoModel(vetoes, matches).simulate(1, 2, 0, 3, 1500, 1500, {}, {}) is None
