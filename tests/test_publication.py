from csmpa import db
from csmpa.export import iso
from csmpa.model.protocol import REVISION
from csmpa.publication import API, RAW, sync_pages


def test_only_successful_prestart_deployments_enter_the_ledger(tmp_path):
    con = db.connect(tmp_path / "publication.db")
    kickoff = 1796263200
    db.upsert(con, "matches", {"match_id": 3, "ts": kickoff, "team1_id": 20, "team2_id": 10})
    good = {"match_id": 3, "start_time": iso(kickoff), "team1": {"id": 10}, "team2": {"id": 20}, "p_team1": 0.6}
    snapshot = {"match_id": 3, "revision": REVISION, "made_at": kickoff - 3600, "start_ts": kickoff,
                "team1_id": 10, "team2_id": 20, "p_team1": 0.6, "inputs": {"lineups": []}}
    batch = {"generated_at": iso(snapshot["made_at"]), "model_version": REVISION,
             "matches": [{**good, "forecast_snapshot": snapshot}]}
    deployments = [{"id": i, "sha": str(i) * 40, "created_at": iso(kickoff - 3600),
                    "ref": "main" if i != 4 else "feature", "environment": "github-pages"}
                   for i in (5, 4, 3, 2, 1)]
    statuses = {
        1: [{"state": "success", "created_at": iso(kickoff - 60), "environment_url": "https://example.com"},
            {"state": "inactive", "created_at": iso(kickoff + 60), "environment_url": ""}],
        2: [{"state": "success", "created_at": iso(kickoff), "environment_url": "https://example.com"}],
        3: [{"state": "failure", "created_at": iso(kickoff - 60), "environment_url": ""}],
        5: [{"state": "success", "created_at": iso(kickoff - 100), "environment_url": "https://example.com"}],
    }

    def get_json(url):
        if url.startswith(f"{API}/deployments?"):
            return deployments
        if url.startswith(f"{API}/deployments/"):
            return statuses[int(url.split("/")[-2])]
        if url == f"{RAW}/{'5' * 40}/web/data/upcoming.json":
            return {**batch, "matches": [{**good, "forecast_snapshot": {**snapshot, "p_team1": 0.7}}]}
        assert url in [f"{RAW}/{str(i) * 40}/web/data/upcoming.json" for i in (1, 2)]
        return batch

    assert sync_pages(con, get_json) == 1
    saved = db.forecast_snapshots(con, REVISION)
    assert len(saved) == 1
    assert saved[0]["deployment_id"] == 1 and saved[0]["p_team1"] == 0.6
    assert sync_pages(con, get_json) == 0
    assert db.forecast_snapshots(con, REVISION) == saved
