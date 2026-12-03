from pathlib import Path

from csmpa.scraper.parse import parse_match_page

FIX = Path(__file__).parent / "fixtures"


def test_match_page_core_fields():
    data = parse_match_page((FIX / "match_2383844_trimmed.html").read_text(), 2383844)
    m = data["match"]
    assert (m["team1_id"], m["team2_id"]) == (7020, 4494)
    assert (m["team1_score"], m["team2_score"], m["winner_id"]) == (3, 0, 7020)
    assert m["event_id"] == 8038 and m["best_of"] == 5 and m["lan"] is True
    assert m["status"] == "finished" and m["ts"] == 1754233200
    assert (m["team1_hltv_rank"], m["team2_hltv_rank"], m["team1_vrs_rank"]) == (4, 2, 2)


def test_format_note_ignores_veto_prediction_widget():
    html = (FIX / "match_2383844_trimmed.html").read_text().replace(
        '<div class="standard-box veto-box"><div class="padding preformatted-text">',
        '<div class="standard-box veto-box"><div class="veto-simulation">Veto simulation 1. MOUZ removes Cache 91%</div>'
        '<div class="padding preformatted-text">')
    assert "veto-simulation" in html
    assert parse_match_page(html, 2383844)["match"]["format_note"] == "Best of 5 (LAN) * Grand final"


def test_veto_and_maps():
    data = parse_match_page((FIX / "match_2383844_trimmed.html").read_text(), 2383844)
    assert data["veto"][0] == {"step": 1, "action": "removed", "map": "Dust2", "team_id": 4494}
    assert data["veto"][-1] == {"step": 7, "action": "left_over", "map": "Train", "team_id": None}
    mirage, ancient, overpass = data["maps"]
    assert (mirage["map_name"], mirage["team1_rounds"], mirage["team2_rounds"]) == ("Mirage", 13, 7)
    assert mirage["picked_by"] == 4494 and mirage["mapstats_id"] == 204203
    assert mirage["team1_first_side"] == "ct" and ancient["team1_first_side"] == "t"
    assert overpass["played"] is False and overpass["team1_rounds"] is None


def test_player_stats_and_lineups():
    data = parse_match_page((FIX / "match_2383844_trimmed.html").read_text(), 2383844)
    donk_all = next(p for p in data["player_stats"] if p["player_id"] == 21167 and p["mapstats_id"] is None)
    assert (donk_all["kills"], donk_all["deaths"], donk_all["adr"], donk_all["kast"]) == (62, 41, 99.8, 84.1)
    assert donk_all["rating"] == 1.64 and donk_all["swing"] == 6.94 and donk_all["rating_version"] == "3.0"
    donk_map = next(p for p in data["player_stats"] if p["player_id"] == 21167 and p["mapstats_id"] == 204203)
    assert donk_map["kills"] == 17
    assert len(data["lineups"]) == 10


def test_save_match_roundtrip(tmp_path):
    from csmpa import db

    con = db.connect(tmp_path / "t.db")
    db.save_match(con, parse_match_page((FIX / "match_2383844_trimmed.html").read_text(), 2383844))
    db.save_match(con, parse_match_page((FIX / "match_2383844_trimmed.html").read_text(), 2383844))  # idempotent
    assert con.execute("SELECT winner_id FROM matches").fetchone()[0] == 7020
    assert con.execute("SELECT COUNT(*) FROM match_maps").fetchone()[0] == 3
    assert con.execute("SELECT COUNT(*) FROM player_stats WHERE mapstats_id=0").fetchone()[0] == 2
    assert con.execute("SELECT COUNT(*) FROM teams").fetchone()[0] == 2


def test_money_ignores_non_dollar_values():
    from csmpa.scraper.parse import _money

    assert _money("$1,250,000") == 1250000
    assert _money("2") is None and _money("") is None


def test_classify_events(tmp_path):
    from csmpa import db
    from csmpa.scraper.pipeline import classify_events

    con = db.connect(tmp_path / "t.db")
    db.upsert(con, "events", {"event_id": 1, "name": "Big LAN", "event_type": "INTLLAN", "prize_usd": 1_000_000})
    db.upsert(con, "events", {"event_id": 2, "name": "Regional LAN", "event_type": "INTLLAN", "prize_usd": 250_000})
    db.upsert(con, "events", {"event_id": 3, "name": "Some Major Stage 1", "event_type": "MAJOR", "prize_usd": None})
    for i, (ev, r1, r2) in enumerate([(1, 1, 2), (1, 3, 4), (2, 5, 40), (2, 60, 70)]):
        db.upsert(con, "matches", {"match_id": i, "event_id": ev, "team1_id": 10 * i + 1, "team2_id": 10 * i + 2,
                                   "team1_hltv_rank": r1, "team2_hltv_rank": r2})
    classify_events(con)
    flags = dict(con.execute("SELECT event_id, is_s_tier FROM events").fetchall())
    assert flags == {1: 1, 2: 0, 3: 1}


def test_parse_player_page_roles():
    from pathlib import Path

    from csmpa.scraper.parse import parse_player_page

    html = (Path(__file__).parent / "fixtures" / "player_11893_trimmed.html").read_text()
    rows = {r["player_id"]: r for r in parse_player_page(html, 11893)}
    assert rows[11893]["awp"] == 1 and rows[11893]["igl"] == 0 and rows[11893]["sniping"] == 87
    assert rows[7322]["igl"] == 1 and rows[7322]["awp"] == 0  # apEX, from the teammate card
    assert set(rows) == {11893, 7322, 11816, 16693, 18462}


def test_scrape_roles_uses_teammate_pills(tmp_path):
    from pathlib import Path

    from csmpa import db
    from csmpa.scraper.pipeline import scrape_roles

    html = (Path(__file__).parent / "fixtures" / "player_11893_trimmed.html").read_text()
    con = db.connect(tmp_path / "r.db")
    db.upsert(con, "matches", {"match_id": 1, "ts": 1_800_000_000, "team1_id": 1, "team2_id": 2})
    for pid in (11893, 7322, 11816, 16693, 18462):
        db.upsert(con, "lineups", {"match_id": 1, "team_id": 1, "player_id": pid})
    db.upsert(con, "matches", {"match_id": 2, "ts": 1_800_000_100, "team1_id": 1, "team2_id": 3})
    db.upsert(con, "lineups", {"match_id": 2, "team_id": 1, "player_id": 11893})  # most recent: fetched first

    class Client:
        calls = 0

        def get(self, path):
            Client.calls += 1
            return html

    assert scrape_roles(Client(), con, since="2020-01-01") == 1  # one page covers the whole lineup
    assert con.execute("SELECT COUNT(*) FROM player_roles").fetchone()[0] == 5


def test_ongoing_event_refreshes_cached_upcoming_match_pages(tmp_path):
    from csmpa import db
    from csmpa.scraper.pipeline import scrape_event_results

    finished = (FIX / "match_2383844_trimmed.html").read_text()
    upcoming = finished.replace('<div class="won">3</div>', '<div class="score">-</div>').replace(
        '<div class="lost">0</div>', '<div class="score">-</div>').replace("Match over", "Upcoming")
    results = '<div class="result-con"><a href="/matches/2383844/spirit-vs-mouz">x</a></div>'
    con = db.connect(tmp_path / "o.db")

    class Client:
        def get(self, path, use_cache=True):
            if path.startswith("/results"):
                return results
            return upcoming if use_cache else finished  # the cache still holds the pre-match page

    assert scrape_event_results(Client(), con, 8038, refresh=True).added == 1
    row = con.execute("SELECT status, winner_id FROM matches WHERE match_id=2383844").fetchone()
    assert tuple(row) == ("finished", 7020)


def test_map_rating_snapshots_use_collection_time_and_keep_same_version_revisions(tmp_path, monkeypatch):
    import sqlite3
    from csmpa import db

    path = tmp_path / "ratings.db"
    con = db.connect(path)
    data = parse_match_page((FIX / "match_2383844_trimmed.html").read_text(), 2383844)
    args = (2383844, 204203, 21167)
    ts = data["match"]["ts"]
    monkeypatch.setattr(db.time, "time", lambda: ts + 3600)
    db.save_match(con, data)
    con.commit()
    # Simulate a database from before the migration. Its first observation is the
    # actual collection time, even if the original match is several years older.
    con.close()
    with sqlite3.connect(path) as legacy:
        legacy.executescript("DROP TRIGGER snapshot_map_rating; DROP TABLE player_rating_snapshots;")
    con = db.connect(path)
    assert db.rating_before(con, *args, ts + 3600) is None
    initial = tuple(db.rating_before(con, *args, ts + 3601))
    row = next(p for p in data["player_stats"] if p["mapstats_id"] == 204203 and p["player_id"] == 21167)
    assert initial == (ts + 3600, row["rating_version"], row["rating"])
    row["rating"] += 0.2
    monkeypatch.setattr(db.time, "time", lambda: ts + 7200)
    db.save_match(con, data)
    db.save_match(con, data)
    assert tuple(db.rating_before(con, *args, ts + 7000)) == initial
    assert tuple(db.rating_before(con, *args, ts + 7201)) == (ts + 7200, row["rating_version"], row["rating"])
    assert con.execute("SELECT COUNT(*) FROM player_rating_snapshots WHERE match_id=? AND mapstats_id=? AND player_id=?", args).fetchone()[0] == 2


def test_backfill_retries_stale_and_missing_result_pages(tmp_path):
    from csmpa import db
    from csmpa.scraper.pipeline import backfill

    finished = (FIX / "match_2383844_trimmed.html").read_text()
    upcoming = finished.replace("Match over", "Upcoming")
    result_list = '<div class="result-con"><a href="/matches/2383844/example">x</a></div>'
    con = db.connect(tmp_path / "backfill.db")
    db.upsert(con, "events", {"event_id": 8038, "name": "Test event", "end_ts": 1754233200})
    # This event was marked complete by the previous implementation.
    db.upsert(con, "matches", {"match_id": 2383844, "event_id": 8038, "status": "upcoming"})
    con.execute("UPDATE events SET results_scraped_at=1760000000")
    con.execute("PRAGMA user_version=0")
    con.commit()
    con.close()
    con = db.connect(tmp_path / "backfill.db")

    class Client:
        fresh_match = None

        def get(self, path, use_cache=True):
            if path.startswith("/results"):
                assert not use_cache
                return result_list
            if use_cache:
                return upcoming
            if self.fresh_match is None:
                raise FileNotFoundError(path)
            return self.fresh_match

    client = Client()
    for payload in (None, upcoming, "<html>Unexpected response</html>"):
        client.fresh_match = payload
        backfill(client, con)
        assert con.execute("SELECT results_scraped_at FROM events").fetchone()[0] is None
        assert tuple(con.execute("SELECT status, winner_id FROM matches").fetchone()) == ("upcoming", None)
    client.fresh_match = finished
    backfill(client, con)
    assert con.execute("SELECT results_scraped_at FROM events").fetchone()[0] is not None
    assert tuple(con.execute("SELECT status, winner_id FROM matches").fetchone()) == ("finished", 7020)


def test_incomplete_result_list_preserves_finished_matches_for_retry(tmp_path):
    from csmpa import db
    from csmpa.scraper.pipeline import scrape_event_results

    fixture = (FIX / "match_2383844_trimmed.html").read_text()
    first_page = ('<span class="pagination-data">1 - 1 of 2</span>'
                  '<div class="result-con"><a href="/matches/2383844/example">x</a></div>')
    con = db.connect(tmp_path / "pagination.db")

    class Client:
        def get(self, path, use_cache=True):
            if path.endswith("offset=0"):
                return first_page
            if path.endswith("offset=1"):
                raise FileNotFoundError(path)
            return fixture

    result = scrape_event_results(Client(), con, 8038)
    assert result.added == 1 and not result.complete
    assert con.execute("SELECT winner_id FROM matches").fetchone()[0] == 7020


def test_match_listing_can_include_live_without_duplicate_requests():
    from csmpa.scraper.parse import parse_upcoming_matches

    live = """<div class="match-wrapper" live="true" team1="1" team2="2" data-match-id="10">
      <a href="/matches/10/red-v-blue">match</a></div>"""
    scheduled = """<div class="match-wrapper" live="false" team1="1" team2="3" data-match-id="11">
      <a href="/matches/11/red-v-green">match</a></div>"""
    assert [m["match_id"] for m in parse_upcoming_matches(live + scheduled)] == [11]
    listed = parse_upcoming_matches(live + scheduled + live, include_live=True)
    assert [(m["match_id"], m["live"]) for m in listed] == [(10, True), (11, False)]
