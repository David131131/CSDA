"""End-to-end checks of features, models and export on synthetic data with known team strengths."""

import json
import random

import numpy as np
import pytest

from csmpa import db
from csmpa.export import run
from csmpa.features.build import FEATURE_NAMES, build_features, load_tables
from csmpa.features.elo import series_win_prob

DAY = 86400
T0 = 1_700_000_000


@pytest.fixture()
def synthetic_db(tmp_path):
    rng = random.Random(0)
    con = db.connect(tmp_path / "s.db")
    strength = {100 + i: 1700 - 25 * i for i in range(16)}  # team 100 strongest
    rank = {t: i + 1 for i, t in enumerate(strength)}
    for e in range(10):
        db.upsert(con, "events", {"event_id": e, "name": f"Event {e}", "event_type": "INTLLAN", "prize_usd": 1_000_000,
                                  "start_ts": T0 + e * 30 * DAY, "end_ts": T0 + e * 30 * DAY + 7 * DAY, "is_s_tier": 1})
    for t in strength:
        db.upsert(con, "teams", {"team_id": t, "name": f"T{t}"})
        for k in range(5):
            db.upsert(con, "players", {"player_id": t * 10 + k, "nick": f"p{t}{k}"})
    mid = 1
    for e in range(10):
        for _ in range(40):
            t1, t2 = rng.sample(list(strength), 2)
            ts = T0 + e * 30 * DAY + rng.randrange(7 * DAY)
            p_map = 1 / (1 + 10 ** ((strength[t2] - strength[t1]) / 400))
            w1 = w2 = 0
            maps = []
            while max(w1, w2) < 2:
                won = rng.random() < p_map
                w1, w2 = w1 + won, w2 + (not won)
                maps.append((13, rng.randrange(3, 12)) if won else (rng.randrange(3, 12), 13))
            db.upsert(con, "matches", {"match_id": mid, "event_id": e, "ts": ts, "team1_id": t1, "team2_id": t2,
                                       "team1_score": w1, "team2_score": w2, "winner_id": t1 if w1 > w2 else t2,
                                       "best_of": 3, "lan": 1, "format_note": "Best of 3 (LAN)", "status": "finished",
                                       "team1_hltv_rank": rank[t1], "team2_hltv_rank": rank[t2]})
            for i, (r1, r2) in enumerate(maps, 1):
                db.upsert(con, "match_maps", {"match_id": mid, "map_order": i, "map_name": "Mirage", "mapstats_id": mid * 10 + i, "played": 1,
                                              "team1_rounds": r1, "team2_rounds": r2})
                for t, won in ((t1, r1 > r2), (t2, r2 > r1)):
                    for k in range(5):
                        db.upsert(con, "player_stats", {"match_id": mid, "mapstats_id": mid * 10 + i, "team_id": t,
                                                        "player_id": t * 10 + k, "kills": 20 if won else 15, "deaths": 15 if won else 20,
                                                        "rating": 1.1 if won else 0.9})
            for t in (t1, t2):
                for k in range(5):
                    db.upsert(con, "lineups", {"match_id": mid, "team_id": t, "player_id": t * 10 + k})
            mid += 1
    # one upcoming match far in the future: strongest vs weakest
    db.upsert(con, "matches", {"match_id": 99999, "event_id": 9, "ts": 4_000_000_000, "team1_id": 115, "team2_id": 100,
                               "best_of": 3, "lan": 1, "format_note": "Best of 3 (LAN) * Grand final", "status": "upcoming",
                               "team1_hltv_rank": 16, "team2_hltv_rank": 1})
    con.commit()
    return con


def test_series_win_prob():
    assert series_win_prob(0.6, 1) == pytest.approx(0.6)
    assert series_win_prob(0.6, 3) == pytest.approx(0.6**2 * (3 - 2 * 0.6))
    assert series_win_prob(0.5, 5) == pytest.approx(0.5)


def test_features_do_not_leak(synthetic_db):
    feats, _ = build_features(load_tables(synthetic_db))
    first = feats.sort_values("ts").iloc[0]
    # Before any match is played: no form, no head-to-head, no experience.
    assert first.h2h_diff == 0 and first.experience_diff == 0 and first.map_winrate_diff == 0
    assert not feats[FEATURE_NAMES].isna().any().any()


def test_feature_symmetry(synthetic_db):
    """Swapping team order flips every feature."""
    from csmpa.model.train import SymmetricModel, make_logreg

    feats, _ = build_features(load_tables(synthetic_db))
    done = feats[feats.y.notna()]
    model = SymmetricModel(make_logreg).fit(done[FEATURE_NAMES].to_numpy(), done.y.astype(int).to_numpy())
    X = done[FEATURE_NAMES].to_numpy()[:20]
    assert np.allclose(model.predict_proba(X), 1 - model.predict_proba(-X))


def test_export_end_to_end(synthetic_db, tmp_path):
    import time
    from csmpa.model import committee

    recent = int(time.time())
    for mid, status in ((90001, "finished"), (90002, "live"), (90003, "upcoming")):
        db.upsert(synthetic_db, "matches", {"match_id": mid, "event_id": 9, "ts": recent - 1800,
                  "team1_id": 100, "team2_id": 101, "status": status, "best_of": 3, "lan": 1,
                  "scraped_at": recent, "format_note": "Best of 3 (LAN)", "team1_score": 2 if status == "finished" else None,
                  "team2_score": 1 if status == "finished" else None, "winner_id": 100 if status == "finished" else None})
    out = tmp_path / "web"
    summary = run(synthetic_db, out)
    by_name = {m["name"]: m for m in summary["models"]}
    assert by_name["Logistic regression (tuned)"]["accuracy"] > 0.6  # strengths are real, the model should find them

    up = json.loads((out / "upcoming.json").read_text())
    assert len(up["matches"]) == 1
    recent_matches = {m["match_id"]: m for m in up["schedule"]}
    assert recent_matches[90001]["score"] == "2-1"
    assert recent_matches[90001]["p_team1"] is None
    assert recent_matches[90002]["status"] == "live"
    assert recent_matches[90003]["status"] == "pending_result"
    m = up["matches"][0]
    assert m["team2"]["id"] == 100 and m["p_team1"] < 0.5  # weakest vs strongest
    assert m["model_revision"] == m["forecast_snapshot"]["revision"] == committee.REVISION
    assert m["factors"] and all(f["favors"] in ("team1", "team2") for f in m["factors"])

    hist = json.loads((out / "history.json").read_text())
    assert hist["matches"] and {"backtest"} == {h["source"] for h in hist["matches"]}
    metrics = json.loads((out / "metrics.json").read_text())
    assert {"models", "calibration", "accuracy_by_month", "test_period"} <= set(metrics)
    # An export creates a portable snapshot. Only a deployment can enter the live ledger.
    assert m["forecast_snapshot"]["match_id"] == m["match_id"]
    inputs = m["forecast_snapshot"]["inputs"]
    member_p = np.array([member["p_team1"] for member in inputs["committee_members"]])
    weights = np.array([member["weight"] for member in committee.artifact()["members"]])
    expected = 1 / (1 + np.exp(-np.dot(np.log(member_p / (1 - member_p)), weights)))
    assert m["p_team1"] == round(expected, 4)
    assert metrics["current_model"]["replay"]["current"]["overall"]["n"] == 573
    trial = inputs["challenger"]
    assert trial["p_team1"] == pytest.approx((trial["p_match"] + inputs["p_map"]) / 2)
    assert not db.forecast_snapshots(synthetic_db)
    assert metrics["prospective"]["n"] == 0
    assert m["team1"]["lineup_source"] == "last_match"


def test_same_day_vrs_rank_is_not_used(synthetic_db):
    """HLTV's VRS badge can include the match day's results, so only earlier days may be used."""
    con = synthetic_db
    # Plant a perfectly leaky VRS rank: the winner of each match is shown as #1, the loser as #99.
    con.execute("UPDATE matches SET team1_vrs_rank = CASE WHEN winner_id = team1_id THEN 1 ELSE 99 END, "
                "team2_vrs_rank = CASE WHEN winner_id = team2_id THEN 1 ELSE 99 END WHERE status = 'finished'")
    con.commit()
    feats, _ = build_features(load_tables(con))
    done = feats[feats.y.notna()]
    leak_acc = ((done.log_vrs_ratio > 0) == (done.y == 1))[done.log_vrs_ratio != 0].mean()
    assert leak_acc < 0.8  # with the planted values used directly this would be 1.0


def test_parse_halves():
    from csmpa.features.build import parse_halves

    # team1 starts CT: 10 of 12 CT rounds, then 3 of 8 T rounds
    assert parse_halves("( 10 : 2 ; 3 : 5 )", "ct") == ((10, 12, 3, 8), (5, 8, 2, 12))
    assert parse_halves("( 3 : 9 ; 9 : 3 ) ( 4 : 7 )", "t") == ((9, 12, 3, 12), (9, 12, 3, 12))
    assert parse_halves("", "ct") is None


def test_upcoming_match_uses_last_known_lineup():
    import pandas as pd

    from csmpa.features.build import prediction_lineups

    matches = pd.DataFrame({"match_id": [1, 2, 3, 4], "ts": [10, 20, 30, 30],
                            "team1_id": [7] * 4, "team2_id": [8, 9, 10, 11],
                            "status": ["finished", "finished", "upcoming", "upcoming"],
                            "scraped_at": [15, 25, 29, 31]})
    original, changed = [70, 71, 72, 73, 74], [70, 71, 72, 73, 75]
    actual = {(1, 7): original, (2, 7): changed, (3, 7): original, (4, 7): original}
    lineups, source = prediction_lineups(matches, actual, [])
    assert lineups[(1, 7)] == [] and source[(1, 7)] == "unknown"
    assert lineups[(2, 7)] == original and source[(2, 7)] == "last_match"
    assert lineups[(3, 7)] == original and source[(3, 7)] == "reported"
    assert lineups[(4, 7)] == changed and source[(4, 7)] == "last_match"
    saved = [{"match_id": 2, "inputs": {"lineups": [
        {"team_id": 7, "players": [], "source": "unknown"}]}}]
    assert prediction_lineups(matches, actual, saved)[0][(2, 7)] == []


def test_walk_forward_only_uses_the_past(synthetic_db):
    from csmpa.model.walk_forward import summarize, walk_forward

    feats, _ = build_features(load_tables(synthetic_db))
    month = __import__("pandas").to_datetime(feats.ts.median(), unit="s").strftime("%Y-%m")
    wf = walk_forward(feats, month, warmup_days=0)
    assert len(wf) and set(wf.columns) >= {"p_model", "p_elo", "p_rank"}
    s = summarize(wf, n_boot=200)
    lo, mid, hi = s["model_minus_rank_accuracy"][1], s["model_minus_rank_accuracy"][0], s["model_minus_rank_accuracy"][2]
    assert lo <= mid <= hi


def test_roster_change_pulls_elo_toward_average():
    import pandas as pd

    from csmpa.features.elo import BASE, EloConfig, compute_elo

    matches = pd.DataFrame({"match_id": [1, 2], "ts": [0, 10], "team1_id": [7, 7], "team2_id": [8, 8],
                            "team1_hltv_rank": [1, 1], "team2_hltv_rank": [30, 30]})
    maps = pd.DataFrame(columns=["match_id", "map_order", "team1_rounds", "team2_rounds"])
    lineups = {(1, 7): [1, 2, 3, 4, 5], (2, 7): [1, 2, 3, 9, 10], (1, 8): [20, 21, 22, 23, 24], (2, 8): [20, 21, 22, 23, 24]}
    off = compute_elo(matches, maps, EloConfig(), lineups).pre_match.set_index("match_id")
    on = compute_elo(matches, maps, EloConfig(roster_regress=0.5), lineups).pre_match.set_index("match_id")
    assert off.loc[2, "team1_elo"] - BASE > on.loc[2, "team1_elo"] - BASE > 0
    assert on.loc[2, "team2_elo"] == off.loc[2, "team2_elo"]  # unchanged roster, unchanged rating


def test_map_model_rows_and_series_probability(synthetic_db):
    from csmpa.model.map_model import (
        MAP_FEATURES,
        MapContext,
        fit_map_model,
        series_prob,
    )

    tables = load_tables(synthetic_db)
    feats, elo = build_features(tables)
    ctx = MapContext(tables, feats, elo)
    rows = ctx.training_rows()
    played = synthetic_db.execute("SELECT COUNT(*) FROM match_maps WHERE played = 1").fetchone()[0]
    assert len(rows) == played and not rows[MAP_FEATURES].isna().any().any()
    model = fit_map_model(rows, int(rows.ts.max()))
    p, _ = series_prob(ctx, model, 99999)  # weakest (team1) vs strongest
    assert 0 < p < 0.4


def test_history_keeps_one_row_per_match(synthetic_db, tmp_path):
    out = tmp_path / "web"
    run(synthetic_db, out)
    first = json.loads((out / "history.json").read_text())["matches"][0]
    ts = synthetic_db.execute("SELECT ts FROM matches WHERE match_id=?", (first["match_id"],)).fetchone()[0]
    snapshot = {"match_id": first["match_id"], "revision": db.LEGACY_REVISION, "made_at": ts - 3600, "start_ts": ts,
                "team1_id": first["team1"]["id"], "team2_id": first["team2"]["id"], "p_team1": 0.42, "inputs": {}}
    db.record_publication(synthetic_db, snapshot, deployment_id=1, published_at=ts - 3540)
    synthetic_db.commit()
    run(synthetic_db, out)
    rows = [h for h in json.loads((out / "history.json").read_text())["matches"] if h["match_id"] == first["match_id"]]
    assert [(r["source"], r["p_team1"]) for r in rows] == [("live", 0.42)]


def test_hltv_revisions_cannot_change_model_input(synthetic_db):
    before = load_tables(synthetic_db)["player_maps"]
    assert len(before) and before.form.max() > 1
    synthetic_db.execute("UPDATE player_stats SET rating=99, rating_version='future'")
    after = load_tables(synthetic_db)["player_maps"]
    assert before.equals(after)


def test_first_forecast_survives_retry_side_swap_and_reschedule(synthetic_db, tmp_path):
    from csmpa.model.protocol import DEVELOPMENT_END

    out = tmp_path / "site"
    run(synthetic_db, out)
    batch = json.loads((out / "upcoming.json").read_text())
    first = batch["matches"][0]["forecast_snapshot"]
    assert first["start_ts"] > first["made_at"]
    synthetic_db.execute("""UPDATE matches SET team1_id=100, team2_id=115, winner_id=100,
                         team1_score=2, team2_score=0, status='finished' WHERE match_id=99999""")
    synthetic_db.commit()
    run(synthetic_db, out)
    assert json.loads((out / "metrics.json").read_text())["prospective"]["n"] == 0
    # Prove both snapshots were served, in the opposite order to when they were generated.
    later = {**first, "made_at": first["made_at"] - 1, "p_team1": 0.99}
    db.record_publication(synthetic_db, later, deployment_id=2, published_at=first["made_at"] + 2)
    db.record_publication(synthetic_db, first, deployment_id=1, published_at=first["made_at"] + 1)
    db.record_publication(synthetic_db, first, deployment_id=3, published_at=first["made_at"] + 3)
    run(synthetic_db, out)
    result = json.loads((out / "metrics.json").read_text())
    assert result["prospective"]["n"] == 1
    assert result["prospective"]["model"]["accuracy"] == 1
    assert result["prospective"]["model"]["log_loss"] == pytest.approx(-np.log(1 - first["p_team1"]))
    assert result["prospective"]["elo"]["n"] == result["prospective"]["rank"]["n"] == 1
    row = next(m for m in json.loads((out / "history.json").read_text())["matches"] if m["match_id"] == 99999)
    assert row["p_team1"] == round(1 - first["p_team1"], 4)
    assert result["models"][0]["n"] < synthetic_db.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    synthetic_db.execute("UPDATE matches SET ts=? WHERE match_id=99999", (first["made_at"] + 1,))
    assert not db.forecast_snapshots(synthetic_db)
    synthetic_db.execute("UPDATE matches SET ts=?, team2_id=110 WHERE match_id=99999", (DEVELOPMENT_END + 86400,))
    assert not db.forecast_snapshots(synthetic_db)


def test_nested_selection_cannot_see_outer_labels(synthetic_db):
    from csmpa.model.selection import nested_walk_forward

    feats, _ = build_features(load_tables(synthetic_db))
    designs = {"elo": ["elo_diff"], "form": ["elo_diff", "player_form_diff"]}
    before = nested_walk_forward(feats, designs, "2024-04")
    assert len(before) > 0
    first = before[before.month == before.month.min()]
    changed = feats.copy()
    affected = changed.match_id.isin(first.match_id)
    changed.loc[affected, "y"] = 1 - changed.loc[affected, "y"]
    after = nested_walk_forward(changed, designs, "2024-04")
    assert first.drop(columns="y").equals(after[after.month == first.month.iloc[0]].drop(columns="y"))
