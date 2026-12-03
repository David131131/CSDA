"""Extended coverage (A-tier and below) is collected but kept out of the model by default."""

import sqlite3

from csmpa import db
from csmpa.features.build import load_tables
from csmpa.scraper import pipeline


def test_coverage_rings():
    cov = pipeline.coverage
    assert cov({"event_type": "MAJOR", "name": "Austin Major", "prize_usd": None}) == "core"
    assert cov({"event_type": "INTLLAN", "prize_usd": 1_000_000}) == "core"
    assert cov({"event_type": "INTLLAN", "prize_usd": 200_000}) == "extended"
    assert cov({"event_type": "ONLINE", "prize_usd": 500_000}) == "extended"
    assert cov({"event_type": "REGIONALLAN", "prize_usd": 300_000}) == "extended"
    # Event pages found through upcoming matches carry no archive type, only a location.
    assert cov({"location": "Europe (Online)", "prize_usd": 400_000}) == "extended"
    assert cov({"location": "Cologne, Germany", "prize_usd": 400_000}) == "core"
    assert cov({"event_type": "ONLINE", "prize_usd": 50_000}) is None


def test_scrape_events_extended_ring_keeps_existing_labels(tmp_path, monkeypatch):
    con = db.connect(tmp_path / "e.db")
    db.upsert(con, "events", {"event_id": 1, "name": "Old", "prize_usd": 150_000, "coverage": "core",
                              "results_scraped_at": 123})
    pages = {"INTLLAN": [(1, 150_000), (2, 150_000)], "ONLINE": [(3, 120_000)], "REGIONALLAN": []}
    seen = []

    def archive(kind, event_type):
        return [{"event_id": i, "slug": f"e{i}", "name": f"Event {i}", "prize_usd": prize, "event_type": event_type,
                 "n_teams": 8, "location": "", "start_ts": None, "end_ts": None} for i, prize in pages[kind]]

    class Client:
        def get(self, path, use_cache=True):
            seen.append(path)
            return path.split("eventType=")[1].split("&")[0]

    monkeypatch.setattr(pipeline.parse, "parse_events_archive", archive)
    pipeline.scrape_events(Client(), con, "2026-01-01", "2026-06-30", ("extended",))
    rows = {r["event_id"]: (r["coverage"], r["results_scraped_at"], r["event_type"])
            for r in con.execute("SELECT * FROM events")}
    assert rows == {1: ("core", 123, "INTLLAN"), 2: ("extended", None, "INTLLAN"), 3: ("extended", None, "ONLINE")}
    assert seen and not any("MAJOR" in p for p in seen)  # the core ring was not requested
    assert all("prizeMax=249999" in p for p in seen if "INTLLAN" in p)  # core LANs are not listed twice


def test_extended_events_are_never_s_tier(tmp_path):
    con = db.connect(tmp_path / "s.db")
    db.upsert(con, "events", {"event_id": 1, "name": "Online Cup", "event_type": "ONLINE", "prize_usd": 1_000_000,
                              "coverage": "extended"})
    for i in range(4):
        db.upsert(con, "matches", {"match_id": i, "event_id": 1, "team1_id": 2 * i, "team2_id": 2 * i + 1,
                                   "team1_hltv_rank": i + 1, "team2_hltv_rank": i + 5})
    pipeline.classify_events(con)
    assert con.execute("SELECT is_s_tier FROM events").fetchone()[0] == 0


def test_model_tables_leave_out_extended_matches_unless_asked(tmp_path, monkeypatch):
    con = db.connect(tmp_path / "m.db")
    db.upsert(con, "events", {"event_id": 1, "name": "Core", "coverage": "core"})
    db.upsert(con, "events", {"event_id": 2, "name": "A-tier", "coverage": "extended"})
    for mid, ev in ((10, 1), (20, 2), (30, None)):
        db.upsert(con, "matches", {"match_id": mid, "event_id": ev, "ts": 1_800_000_000 + mid,
                                   "team1_id": 1, "team2_id": 2, "status": "finished", "winner_id": 1})
        db.upsert(con, "lineups", {"match_id": mid, "team_id": 1, "player_id": 7})
        db.upsert(con, "vetoes", {"match_id": mid, "step": 1, "team_id": 1, "action": "removed", "map": "Nuke"})
        db.upsert(con, "match_maps", {"match_id": mid, "map_order": 1, "map_name": "Nuke", "played": 1, "mapstats_id": mid})
        db.upsert(con, "player_stats", {"match_id": mid, "mapstats_id": mid, "player_id": 7, "team_id": 1,
                                        "kills": 20, "deaths": 15})
    con.commit()

    monkeypatch.delenv("CSMPA_COVERAGE", raising=False)
    core = load_tables(con)
    for key in ("matches", "maps", "lineups", "vetoes", "player_maps"):
        assert sorted(core[key].match_id.unique()) == [10, 30], key
    assert list(core["events"].event_id) == [1]

    wide = load_tables(con, coverage="extended")
    assert sorted(wide["matches"].match_id) == [10, 20, 30]
    monkeypatch.setenv("CSMPA_COVERAGE", "extended")
    assert sorted(load_tables(con)["player_maps"].match_id) == [10, 20, 30]


def test_existing_databases_are_labelled_core(tmp_path):
    path = tmp_path / "old.db"
    con = db.connect(path)
    db.upsert(con, "events", {"event_id": 1, "name": "Old"})
    con.commit()
    con.close()
    raw = sqlite3.connect(path)
    raw.execute("ALTER TABLE events DROP COLUMN coverage")
    raw.commit()
    raw.close()
    assert db.connect(path).execute("SELECT coverage FROM events").fetchone()[0] == "core"
