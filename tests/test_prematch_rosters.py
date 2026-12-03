import json

from csmpa import db
from csmpa.scraper import pipeline


def match_page(status="upcoming", best_of=3, start=2000):
    return {
        "match": {
            "match_id": 44, "event_id": 8, "ts": start, "team1_id": 1, "team2_id": 2,
            "team1_name": "Red", "team2_name": "Blue", "status": status, "best_of": best_of,
            "lan": True, "format_note": "Best of 3 (LAN) * Quarter-final ** new (coach) substitutes old.",
        },
        "lineups": [{"team_id": 1, "player_id": p, "nick": str(p)} for p in range(10, 15)],
        "maps": [], "veto": [], "player_stats": [],
    }


def test_upcoming_scrape_preserves_roster_observations(monkeypatch, tmp_path):
    con = db.connect(tmp_path / "test.db")
    db.upsert(con, "events", {"event_id": 8, "coverage": "core", "event_type": "MAJOR"})
    fetched = []

    class Client:
        def get(self, path, *, use_cache):
            fetched.append((path, use_cache))
            return ""

    path = "/matches/44/red-vs-blue"
    monkeypatch.setattr(pipeline.parse, "parse_upcoming_matches",
                        lambda html, **options: [{"match_id": 44, "event_id": 8, "url": path}])
    page = match_page()
    monkeypatch.setattr(pipeline.parse, "parse_match_page", lambda html, mid: page)
    monkeypatch.setattr(db.time, "time", lambda: 1000)
    assert pipeline.update_upcoming(Client(), con) == [44]
    assert fetched == [("/matches", False), (path, False)]

    monkeypatch.setattr(db.time, "time", lambda: 1100)
    page["lineups"] = [{"team_id": 2, "player_id": 22, "nick": "blue-player"}]
    assert pipeline.update_upcoming(Client(), con) == [44]

    # Result writes replace the ordinary match lineup, but neither overwrite nor append observations.
    monkeypatch.setattr(db.time, "time", lambda: 2600)
    db.save_match(con, match_page("finished"), source_path=path)
    rows = con.execute("SELECT * FROM prematch_roster_observations ORDER BY observed_at").fetchall()
    assert [(r["observed_at"], r["start_ts"], r["source_path"]) for r in rows] == [
        (1000, 2000, path), (1100, 2000, path)]
    assert json.loads(rows[0]["lineups"]) == [
        {"team_id": 1, "players": [10, 11, 12, 13, 14], "status": "five_listed"},
        {"team_id": 2, "players": [], "status": "missing"},
    ]
    assert json.loads(rows[1]["lineups"]) == [
        {"team_id": 1, "players": [], "status": "missing"},
        {"team_id": 2, "players": [22], "status": "incomplete"},
    ]
    assert json.loads(rows[0]["substitutions"]) == ["new (coach) substitutes old."]


def test_unqualified_pages_do_not_create_observations(monkeypatch, tmp_path):
    con = db.connect(tmp_path / "test.db")
    monkeypatch.setattr(db.time, "time", lambda: 1000)
    db.save_match(con, match_page(start=1000), source_path="/matches/44/red-vs-blue")
    db.save_match(con, match_page(best_of=1), source_path="/matches/44/red-vs-blue")
    db.save_match(con, match_page(status="live"), source_path="/matches/44/red-vs-blue")
    db.save_match(con, match_page())
    assert con.execute("SELECT count(*) FROM prematch_roster_observations").fetchone()[0] == 0
