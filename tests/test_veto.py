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


def test_major_and_event_orders_respect_event_and_time():
    # Singapore Stage 1 #2400601 and Stage 3 #2400756, relative to the first actor.
    vetoes, matches = _history()
    matches = matches.assign(event_id=7, best_of=3, status="finished", team1_id=1, team2_id=2)
    vetoes.loc[vetoes.step == 5, "team_id"] = 2
    vetoes.loc[vetoes.step == 6, "team_id"] = 1
    model = VetoModel(vetoes, matches)
    major_bo1 = model.order_for(1, 0, 99, True)
    major_bo3 = model.order_for(3, 0, 99, True)
    assert major_bo1 == [(actor, "removed") for actor in "AABBBA"]
    assert major_bo3 == list(zip("ABABBA", ["removed", "removed", "picked", "picked", "removed", "removed"]))
    assert list(model.order_for(3, 1, 7)) == major_bo3
    assert model.order_for(3, 0, 7) != major_bo3  # the first game cannot supply its own order
    assert model.order_for(3, DAY, 8) != major_bo3
    assert list(model.order_for(3, DAY, 7, stage="playoffs")) != major_bo3
    model.cfg.stage_orders[7, "playoffs", 3] = major_bo3
    assert model.order_for(3, DAY, 7, stage="playoffs") == major_bo3


@pytest.mark.parametrize("match_id,event_id,bo,actual", [
    (2400601, 9303, 1, [(12774, "removed", "Ancient"), (12774, "removed", "Mirage"),
                         (6248, "removed", "Anubis"), (6248, "removed", "Cache"),
                         (6248, "removed", "Dust2"), (12774, "removed", "Nuke")]),
    (2400756, 8302, 3, [(8474, "removed", "Anubis"), (11283, "removed", "Dust2"),
                         (8474, "picked", "Cache"), (11283, "picked", "Mirage"),
                         (11283, "removed", "Ancient"), (8474, "removed", "Inferno")]),
])
def test_singapore_observed_veto(match_id, event_id, bo, actual):
    vetoes, matches = _history()
    assert match_id not in set(matches.match_id)
    model = VetoModel(vetoes, matches)
    predicted = model.order_for(bo, 0, event_id, True, "swiss")
    assert len({mp for _, _, mp in actual}) == 6
    assert predicted == [("A" if team == actual[0][0] else "B", action) for team, action, _ in actual]
