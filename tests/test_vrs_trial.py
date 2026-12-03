import pandas as pd
import pytest

from csmpa import db
from csmpa.model import vrs_trial
from csmpa.model.protocol import DEVELOPMENT_END, REVISION


def test_vrs_requires_two_recent_ranks_from_an_earlier_day():
    day = 86400
    matches = pd.DataFrame([
        (1, day, 101, 202, 8, 24, "finished"),
        (2, day + 100, 202, 101, 20, 10, "finished"),
        (3, 2 * day, 101, 202, 1, 50, "upcoming"),
        (4, 3 * day, 202, 101, None, None, "upcoming"),
        (5, 92 * day, 101, 202, None, None, "upcoming"),
    ], columns=["match_id", "ts", "team1_id", "team2_id", "team1_vrs_rank", "team2_vrs_rank", "status"])
    features = vrs_trial.rank_features(matches)
    assert features[2]["gap"] == 0
    assert not features[2]["used"]
    assert features[3]["gap"] == pytest.approx(0.693147)
    assert features[4]["gap"] == -features[3]["gap"]
    assert not features[5]["used"]


def test_grading_uses_first_published_pair_and_correct_orientation(tmp_path):
    con = db.connect(tmp_path / "trial.db")
    ts = DEVELOPMENT_END + 100
    db.upsert(con, "matches", {"match_id": 9, "ts": ts, "team1_id": 20, "team2_id": 10})
    snapshot = {"match_id": 9, "revision": REVISION, "made_at": ts-80, "start_ts": ts,
                "team1_id": 10, "team2_id": 20, "p_team1": 0.6, "inputs": {}}
    db.record_publication(con, snapshot, 1, ts-70)
    trial = {"revision": vrs_trial.REVISION, "p_team1": 0.3, "vrs": {"used": True}}
    db.record_publication(con, {**snapshot, "inputs": {"challenger": trial}}, 2, ts-50)
    db.record_publication(con, {**snapshot, "inputs": {"challenger": {**trial, "p_team1": 0.8}}}, 3, ts-30)
    assert db.forecast_snapshots(con, REVISION)[0]["deployment_id"] == 1
    pairs = db.forecast_snapshots(con, REVISION, challenger=vrs_trial.REVISION)
    assert [s["deployment_id"] for s in pairs] == [2]
    finished = pd.DataFrame({"ts": [ts], "team1_id": [20], "y": [1]}, index=[9])
    result = vrs_trial.grade_trial(finished, pairs)
    assert result["n"] == result["vrs_covered"] == 1
    assert result["current"]["accuracy"] == 0
    assert result["candidate"]["accuracy"] == 1
    assert result["candidate"]["log_loss"] < result["current"]["log_loss"]
