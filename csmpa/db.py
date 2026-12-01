"""SQLite storage. One file (data/csmpa.db) holds everything the scraper collects."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id    INTEGER PRIMARY KEY,
    name        TEXT,
    slug        TEXT,
    event_type  TEXT,          -- MAJOR / INTLLAN / ...
    prize_usd   INTEGER,
    n_teams     INTEGER,
    location    TEXT,
    start_ts    INTEGER,
    end_ts      INTEGER,
    is_s_tier   INTEGER DEFAULT 0,
    top10_teams INTEGER,       -- distinct teams ranked HLTV top 10 at match time
    results_scraped_at INTEGER
);

CREATE TABLE IF NOT EXISTS teams (
    team_id INTEGER PRIMARY KEY,
    name    TEXT
);

CREATE TABLE IF NOT EXISTS players (
    player_id INTEGER PRIMARY KEY,
    nick      TEXT
);

CREATE TABLE IF NOT EXISTS matches (
    match_id     INTEGER PRIMARY KEY,
    event_id     INTEGER REFERENCES events(event_id),
    ts           INTEGER,      -- unix seconds, scheduled start
    team1_id     INTEGER REFERENCES teams(team_id),
    team2_id     INTEGER REFERENCES teams(team_id),
    team1_score  INTEGER,      -- maps won (BO3/BO5) or rounds (BO1)
    team2_score  INTEGER,
    winner_id    INTEGER,
    best_of      INTEGER,
    lan          INTEGER,
    format_note  TEXT,         -- e.g. "Best of 3 (LAN) * Quarter-final"
    status       TEXT,         -- finished / upcoming / live
    team1_hltv_rank INTEGER,   -- ranking at match time, as shown on the match page
    team2_hltv_rank INTEGER,
    team1_vrs_rank  INTEGER,
    team2_vrs_rank  INTEGER,
    scraped_at   INTEGER
);

CREATE TABLE IF NOT EXISTS vetoes (
    match_id INTEGER REFERENCES matches(match_id),
    step     INTEGER,
    team_id  INTEGER,
    action   TEXT,             -- removed / picked / left_over
    map      TEXT,
    PRIMARY KEY (match_id, step)
);

CREATE TABLE IF NOT EXISTS match_maps (
    match_id        INTEGER REFERENCES matches(match_id),
    map_order       INTEGER,
    map_name        TEXT,
    played          INTEGER,
    mapstats_id     INTEGER,
    team1_rounds    INTEGER,
    team2_rounds    INTEGER,
    picked_by       INTEGER,
    team1_first_side TEXT,
    half_scores     TEXT,
    PRIMARY KEY (match_id, map_order)
);

CREATE TABLE IF NOT EXISTS lineups (
    match_id  INTEGER REFERENCES matches(match_id),
    team_id   INTEGER,
    player_id INTEGER,
    PRIMARY KEY (match_id, player_id)
);

-- mapstats_id = 0 means the whole-match totals
CREATE TABLE IF NOT EXISTS player_stats (
    match_id    INTEGER REFERENCES matches(match_id),
    mapstats_id INTEGER,
    team_id     INTEGER,
    player_id   INTEGER,
    kills       INTEGER,
    deaths      INTEGER,
    adr         REAL,
    kast        REAL,
    swing       REAL,
    rating      REAL,
    rating_version TEXT,
    PRIMARY KEY (match_id, mapstats_id, player_id)
);

-- The latest prediction published for a match before it started (the "live" track record).
CREATE TABLE IF NOT EXISTS player_roles (
    player_id   INTEGER PRIMARY KEY,
    awp         INTEGER,      -- 1 if HLTV marks the player as "Main AWPer" (current snapshot)
    igl         INTEGER,      -- 1 if HLTV marks the player as "In-game leader"
    sniping     REAL,         -- HLTV "Sniping" attribute 0-100, only for players whose own page was fetched
    from_page   INTEGER,      -- player whose page this came from (teammate blocks carry pills too)
    scraped_at  INTEGER
);

CREATE TABLE IF NOT EXISTS predictions (
    match_id      INTEGER PRIMARY KEY REFERENCES matches(match_id),
    made_at       INTEGER,
    model_version TEXT,
    p_team1       REAL
);

CREATE INDEX IF NOT EXISTS idx_matches_ts ON matches(ts);
CREATE INDEX IF NOT EXISTS idx_player_stats_player ON player_stats(player_id);
"""


def connect(path: str | Path = "data/csmpa.db") -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(events)")}
    if "top10_teams" not in cols:  # databases created before this column existed
        con.execute("ALTER TABLE events ADD COLUMN top10_teams INTEGER")
    return con


def upsert(con: sqlite3.Connection, table: str, row: dict) -> None:
    cols = list(row)
    con.execute(
        f"INSERT OR REPLACE INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        [row[c] for c in cols],
    )


def save_match(con: sqlite3.Connection, parsed: dict) -> None:
    """Write one parsed match page, replacing anything stored for it before."""
    m = dict(parsed["match"])
    mid = m["match_id"]
    for side in ("team1", "team2"):
        if m[f"{side}_id"]:
            upsert(con, "teams", {"team_id": m[f"{side}_id"], "name": m[f"{side}_name"]})
    m.pop("team1_name"), m.pop("team2_name")
    m["lan"] = int(bool(m["lan"]))
    m["scraped_at"] = int(time.time())
    upsert(con, "matches", m)

    for table in ("vetoes", "match_maps", "lineups", "player_stats"):
        con.execute(f"DELETE FROM {table} WHERE match_id = ?", (mid,))
    for v in parsed["veto"]:
        upsert(con, "vetoes", {"match_id": mid, **v})
    for mp in parsed["maps"]:
        upsert(con, "match_maps", {"match_id": mid, **mp, "played": int(mp["played"])})
    for lu in parsed["lineups"]:
        upsert(con, "players", {"player_id": lu["player_id"], "nick": lu["nick"]})
        upsert(con, "lineups", {"match_id": mid, "team_id": lu["team_id"], "player_id": lu["player_id"]})
    for ps in parsed["player_stats"]:
        row = {k: ps.get(k) for k in ("match_id", "team_id", "player_id", "kills", "deaths", "adr", "kast", "swing", "rating", "rating_version")}
        row["mapstats_id"] = ps["mapstats_id"] or 0
        upsert(con, "players", {"player_id": ps["player_id"], "nick": ps["nick"]})
        upsert(con, "player_stats", row)
