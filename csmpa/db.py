"""SQLite storage. One file (data/csmpa.db) holds everything the scraper collects."""

from __future__ import annotations

import json
import re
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
    results_scraped_at INTEGER,
    coverage    TEXT           -- 'core' (original S-tier candidates) / 'extended' (A-tier and below)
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

-- Append-only observations from match pages fetched before their scheduled start.
CREATE TABLE IF NOT EXISTS prematch_roster_observations (
    match_id     INTEGER NOT NULL REFERENCES matches(match_id),
    observed_at  INTEGER NOT NULL,
    start_ts     INTEGER NOT NULL,
    team1_id     INTEGER NOT NULL,
    team2_id     INTEGER NOT NULL,
    best_of      INTEGER NOT NULL CHECK (best_of IN (3, 5)),
    source_path  TEXT NOT NULL,
    lineups      TEXT NOT NULL,
    substitutions TEXT NOT NULL,
    PRIMARY KEY (match_id, observed_at),
    CHECK (observed_at < start_ts AND team1_id != team2_id)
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

-- Each observed per-map HLTV rating keeps its source version and collection time,
-- including revisions published under the same version label.
CREATE TABLE IF NOT EXISTS player_rating_snapshots (
    id INTEGER PRIMARY KEY,
    match_id INTEGER NOT NULL,
    mapstats_id INTEGER NOT NULL,
    player_id INTEGER NOT NULL,
    observed_at INTEGER NOT NULL,
    rating_version TEXT NOT NULL,
    rating REAL NOT NULL,
    UNIQUE(match_id, mapstats_id, player_id, observed_at, rating_version, rating)
);

CREATE TRIGGER IF NOT EXISTS snapshot_map_rating AFTER INSERT ON player_stats
WHEN NEW.mapstats_id != 0 AND NEW.rating IS NOT NULL
BEGIN
    INSERT INTO player_rating_snapshots
        (match_id, mapstats_id, player_id, observed_at, rating_version, rating)
    SELECT NEW.match_id, NEW.mapstats_id, NEW.player_id, m.scraped_at,
           COALESCE(NEW.rating_version, 'unreported'), NEW.rating
    FROM matches m WHERE m.match_id=NEW.match_id AND m.scraped_at IS NOT NULL
    ON CONFLICT(match_id, mapstats_id, player_id, observed_at, rating_version, rating) DO NOTHING;
END;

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

-- The deployment receipt is independent of the old local export ledger.
CREATE TABLE IF NOT EXISTS published_forecasts (
    match_id INTEGER NOT NULL,
    revision TEXT NOT NULL,
    made_at INTEGER NOT NULL,
    start_ts INTEGER NOT NULL,
    team1_id INTEGER NOT NULL,
    team2_id INTEGER NOT NULL,
    p_team1 REAL NOT NULL CHECK (p_team1 BETWEEN 0 AND 1),
    inputs TEXT NOT NULL,
    deployment_id INTEGER NOT NULL,
    published_at INTEGER NOT NULL,
    PRIMARY KEY (match_id, revision, deployment_id),
    CHECK (made_at <= published_at AND published_at < start_ts AND team1_id != team2_id)
);

CREATE TABLE IF NOT EXISTS synced_pages_deployments (
    deployment_id INTEGER PRIMARY KEY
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
    if "coverage" not in cols:  # every event stored before the extended ring was a core candidate
        with con:
            con.execute("ALTER TABLE events ADD COLUMN coverage TEXT")
            con.execute("UPDATE events SET coverage='core'")
    # Legacy rows can attest only to what the scraper saw on the collection date.
    if not con.execute("SELECT 1 FROM player_rating_snapshots LIMIT 1").fetchone():
        with con:
            con.execute("""INSERT OR IGNORE INTO player_rating_snapshots
                (match_id, mapstats_id, player_id, observed_at, rating_version, rating)
                SELECT p.match_id, p.mapstats_id, p.player_id, m.scraped_at,
                       COALESCE(p.rating_version, 'unreported'), p.rating
                FROM player_stats p JOIN matches m USING(match_id)
                WHERE m.scraped_at IS NOT NULL AND p.mapstats_id != 0 AND p.rating IS NOT NULL""")
    with con:
        # Reopen old backfills that were marked complete with no finished results,
        # or that saved an unresolved match page before marking the event complete.
        if con.execute("PRAGMA user_version").fetchone()[0] < 1:
            con.execute("""UPDATE events SET results_scraped_at=NULL
                WHERE results_scraped_at IS NOT NULL AND
                  (NOT EXISTS (SELECT 1 FROM matches m WHERE m.event_id=events.event_id AND m.status='finished')
                   OR EXISTS (SELECT 1 FROM matches m WHERE m.event_id=events.event_id AND m.status!='finished'))""")
            con.execute("PRAGMA user_version=1")
    return con


def upsert(con: sqlite3.Connection, table: str, row: dict) -> None:
    cols = list(row)
    con.execute(
        f"INSERT OR REPLACE INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        [row[c] for c in cols],
    )


_SUBSTITUTION_NOTE = re.compile(r"\b(?:substitut(?:e|es|ed|ing|ion|ions)|stand[- ]ins?|stands? in)\b", re.I)


def _record_prematch_roster(con, match, lineups, source_path):
    """Archive what the page shows. A listed five is not an organizer confirmation."""
    team1, team2 = match["team1_id"], match["team2_id"]
    if (match["status"] != "upcoming" or match["best_of"] not in (3, 5) or not team1 or not team2
            or team1 == team2 or match["ts"] is None or match["scraped_at"] >= match["ts"]):
        return
    sides = []
    for team in (team1, team2):
        players = sorted({p["player_id"] for p in lineups if p["team_id"] == team})
        status = "five_listed" if len(players) == 5 else "incomplete" if players else "missing"
        sides.append({"team_id": team, "players": players, "status": status})
    notes = (part.strip() for part in re.split(r"\s*\*+\s*", match["format_note"] or ""))
    substitutions = [note for note in notes if _SUBSTITUTION_NOTE.search(note)]
    con.execute(
        """INSERT INTO prematch_roster_observations
           (match_id, observed_at, start_ts, team1_id, team2_id, best_of, source_path, lineups, substitutions)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(match_id, observed_at) DO NOTHING""",
        (match["match_id"], match["scraped_at"], match["ts"], team1, team2, match["best_of"], source_path,
         json.dumps(sides), json.dumps(substitutions)),
    )


def save_match(con: sqlite3.Connection, parsed: dict, *, source_path: str | None = None) -> None:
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
    if source_path is not None:
        _record_prematch_roster(con, m, parsed["lineups"], source_path)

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


LEGACY_REVISION = "legacy"


def forecast_snapshots(con: sqlite3.Connection, revision: str | None = None, *, challenger: str | None = None) -> list[dict]:
    """First published forecast per match. Legacy forecasts retain their last-pick convention."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='published_forecasts'").fetchone():
        return []
    sql = """SELECT s.* FROM published_forecasts s JOIN matches m USING (match_id)
             WHERE s.published_at < m.ts AND
             ((s.team1_id=m.team1_id AND s.team2_id=m.team2_id) OR
              (s.team1_id=m.team2_id AND s.team2_id=m.team1_id))"""
    if revision is None:
        sql += " AND s.revision!=?"
        args = (LEGACY_REVISION,)
    else:
        sql += " AND s.revision=?"
        args = (revision,)
    if challenger is not None:
        sql += " AND json_extract(s.inputs, '$.challenger.revision')=?"
        args += (challenger,)
    order = "s.made_at DESC, s.published_at, s.deployment_id" if revision == LEGACY_REVISION else "s.published_at, s.deployment_id"
    cur = con.execute(sql + " ORDER BY s.match_id, " + order, args)
    columns = [c[0] for c in cur.description]
    first = {}
    for values in cur:
        row = dict(zip(columns, values))
        if row["match_id"] not in first:
            row["inputs"] = json.loads(row["inputs"])
            first[row["match_id"]] = row
    return list(first.values())


def record_publication(con, snapshot, deployment_id, published_at):
    """Record the exact forecast from one successful deployment."""
    con.execute("""INSERT INTO published_forecasts
        (match_id, revision, made_at, start_ts, team1_id, team2_id, p_team1, inputs, deployment_id, published_at)
        VALUES (:match_id, :revision, :made_at, :start_ts, :team1_id, :team2_id, :p_team1, :inputs, :deployment_id, :published_at)
        ON CONFLICT(match_id, revision, deployment_id) DO NOTHING""",
        {**snapshot, "inputs": json.dumps(snapshot["inputs"], allow_nan=False),
         "deployment_id": deployment_id, "published_at": published_at})


def rating_before(con, match_id, mapstats_id, player_id, cutoff):
    """Last HLTV rating actually observed before this forecast cutoff, or None."""
    return con.execute("""SELECT observed_at, rating_version, rating FROM player_rating_snapshots
        WHERE match_id=? AND mapstats_id=? AND player_id=? AND observed_at < ?
        ORDER BY observed_at DESC, id DESC LIMIT 1""",
        (match_id, mapstats_id, player_id, cutoff)).fetchone()
