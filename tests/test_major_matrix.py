import pandas as pd
import pytest

from csmpa.major_matrix import frozen_tables, stage_cutoff


def test_replay_disallows_results_collected_after_cutoff():
    matches = pd.DataFrame({
        "match_id": [1, 2, 3, 4, 5], "ts": [10, 20, 100, 40, 50],
        "scraped_at": [15, 200, 101, 41, 51], "status": ["finished"] * 4 + ["upcoming"],
        "winner_id": [1, 1, 1, None, None],
    })
    tables = {"matches": matches, **{key: matches[["match_id"]] for key in ("maps", "lineups", "player_maps", "vetoes")},
              "forecast_snapshots": [{"match_id": 1, "published_at": 9}, {"match_id": 2, "published_at": 19}]}
    frozen = frozen_tables(tables, 100)
    for key in ("matches", "maps", "lineups", "player_maps", "vetoes"):
        assert frozen[key].match_id.tolist() == [1]
    assert frozen["forecast_snapshots"] == [tables["forecast_snapshots"][0]]


def test_live_matrix_requires_prestart_generation():
    stage = {"asOf": "1970-01-01T00:00:10Z", "firstMatch": "1970-01-01T00:00:20Z"}
    assert stage_cutoff(stage, now=19, replay=False) == 19
    with pytest.raises(ValueError):
        stage_cutoff(stage, now=20, replay=False)
    assert stage_cutoff(stage, now=20, replay=True) == 10
