"""Scraping pipeline: which pages to fetch, in what order, and how to store them.

Prize money alone is a poor tier signal ($250k regional events vs. $250k IEMs), so
events are classified in two passes:

  1. Candidates (scraped): every HLTV Major event (incl. its stages) and every
     international LAN with a prize pool of at least $250,000.
  2. S-tier (used as prediction targets): Majors, plus candidates where at least
     S_TIER_MIN_TOP10 distinct teams ranked HLTV top 10 at match time took part.

Non-S-tier candidates are still kept: their matches help the ratings and form features.

Coverage. Events scraped by the rules above have coverage 'core'. A wider second ring
('extended': A-tier and second-tier events) adds every other event with a prize pool of
at least A_TIER_MIN_PRIZE: international LANs below $250,000, regional LANs and online
events. Extended events are stored but left out of the model's tables unless they are
asked for (see csmpa.features.build.load_tables), so collecting them does not change
the published forecasts until they have been evaluated.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import sqlite3
import time
from dataclasses import dataclass

from csmpa import db
from csmpa.scraper import parse
from csmpa.scraper.http import HltvClient

log = logging.getLogger(__name__)

S_TIER_MIN_PRIZE = 250_000
S_TIER_MIN_TOP10 = 4
A_TIER_MIN_PRIZE = 100_000

# HLTV archive queries per coverage ring: (eventType, extra query string).
ARCHIVE_QUERIES = {
    "core": [("MAJOR", ""), ("INTLLAN", f"&prizeMin={S_TIER_MIN_PRIZE}&prizeMax=10000000")],
    "extended": [
        ("INTLLAN", f"&prizeMin={A_TIER_MIN_PRIZE}&prizeMax={S_TIER_MIN_PRIZE - 1}"),
        ("REGIONALLAN", f"&prizeMin={A_TIER_MIN_PRIZE}&prizeMax=10000000"),
        ("ONLINE", f"&prizeMin={A_TIER_MIN_PRIZE}&prizeMax=10000000"),
    ],
}


def is_major(event: dict) -> bool:
    return event.get("event_type") == "MAJOR" or "major" in (event.get("name") or "").lower()


def is_online(event: dict) -> bool:
    return event.get("event_type") == "ONLINE" or "online" in (event.get("location") or "").lower()


def coverage(event: dict) -> str | None:
    """'core' (the original S-tier candidates), 'extended' (A-tier and below), or None (not scraped)."""
    prize = event.get("prize_usd") or 0
    if is_major(event) or (prize >= S_TIER_MIN_PRIZE and not is_online(event)
                           and event.get("event_type") not in ("REGIONALLAN", "LOCALLAN")):
        return "core"
    if prize >= A_TIER_MIN_PRIZE:
        return "extended"
    return None


def is_candidate(event: dict) -> bool:
    return coverage(event) is not None


def classify_events(con: sqlite3.Connection) -> None:
    """Recompute top10_teams and is_s_tier for every event from the matches stored so far."""
    con.execute("""
        UPDATE events SET top10_teams = (
            SELECT COUNT(DISTINCT team_id) FROM (
                SELECT team1_id AS team_id FROM matches WHERE event_id = events.event_id AND team1_hltv_rank <= 10
                UNION
                SELECT team2_id FROM matches WHERE event_id = events.event_id AND team2_hltv_rank <= 10))""")
    con.execute(
        """UPDATE events SET is_s_tier = CASE
               WHEN COALESCE(coverage, 'core') != 'core' THEN 0  -- extended events are never prediction targets
               WHEN event_type = 'MAJOR' OR LOWER(name) LIKE '%major%' THEN 1
               WHEN COALESCE(prize_usd, 0) >= ? AND top10_teams >= ? THEN 1
               ELSE 0 END""",
        (S_TIER_MIN_PRIZE, S_TIER_MIN_TOP10),
    )
    con.commit()


def _save_event(con: sqlite3.Connection, ev: dict) -> None:
    """Upsert an event row, keeping scrape state, tier flags and an existing coverage label."""
    existing = con.execute("SELECT results_scraped_at, is_s_tier, top10_teams, coverage FROM events WHERE event_id=?",
                           (ev["event_id"],)).fetchone()
    for col in ("results_scraped_at", "is_s_tier", "top10_teams"):
        ev[col] = existing[col] if existing else None
    # Coverage is decided once, when an event is first seen, so later prize edits on HLTV
    # cannot silently move an event in or out of the model's data.
    ev["coverage"] = (existing["coverage"] if existing and existing["coverage"] else None) or coverage(ev)
    db.upsert(con, "events", ev)


def scrape_events(client: HltvClient, con: sqlite3.Connection, since: str, until: str | None = None,
                  rings: tuple[str, ...] = ("core",)) -> int:
    """Fill the events table from the HLTV archive, one calendar year at a time."""
    start = dt.date.fromisoformat(since)
    end = dt.date.fromisoformat(until) if until else dt.date.today()
    found = 0
    for year in range(start.year, end.year + 1):
        y0 = max(start, dt.date(year, 1, 1))
        y1 = min(end, dt.date(year, 12, 31))
        for event_type, extra in [q for ring in rings for q in ARCHIVE_QUERIES[ring]]:
            offset = 0
            while True:
                path = f"/events/archive?startDate={y0}&endDate={y1}&eventType={event_type}{extra}&offset={offset}"
                rows = parse.parse_events_archive(client.get(path, use_cache=y1 < dt.date.today()), event_type)
                for ev in rows:
                    if coverage(ev) in rings:
                        _save_event(con, ev)
                found += len(rows)
                con.commit()
                if len(rows) < 50:
                    break
                offset += len(rows)
    log.info("events: %d rows from archive", found)
    return found


@dataclass
class EventResults:
    added: int
    complete: bool


def _finished_result(parsed: dict) -> bool:
    match = parsed["match"]
    required = ("team1_id", "team2_id", "team1_score", "team2_score", "ts")
    return match["status"] == "finished" and all(match[field] is not None for field in required)


def _fetch_result(client, url, match_id, refresh):
    if not refresh:
        try:
            cached = parse.parse_match_page(client.get(url), match_id)
        except (FileNotFoundError, ValueError):
            pass
        else:
            if _finished_result(cached):
                return cached
    return parse.parse_match_page(client.get(url, use_cache=False), match_id)


def scrape_event_results(client: HltvClient, con: sqlite3.Connection, event_id: int, refresh: bool = False) -> EventResults:
    """Save available results and report whether all entries in the live result list were resolved."""
    links, offset, expected = {}, 0, 0
    listing_available = True
    while True:
        try:
            html = client.get(f"/results?event={event_id}&offset={offset}", use_cache=False)
        except FileNotFoundError:
            log.warning("Could not find the result list for event %s", event_id)
            listing_available = False
            break
        page = parse.parse_results_list(html)
        if not page:
            break
        links.update((match["match_id"], match["url"]) for match in page)
        pagination = parse.parse_pagination(html)
        if not pagination:
            break
        _, page_end, total = pagination
        expected = max(expected, total)
        if page_end >= total or page_end <= offset:
            break
        offset = page_end

    complete = listing_available and bool(links) and len(links) >= expected
    done = {row[0] for row in con.execute("""SELECT match_id FROM matches WHERE event_id=? AND status='finished'
        AND team1_id IS NOT NULL AND team2_id IS NOT NULL AND team1_score IS NOT NULL
        AND team2_score IS NOT NULL AND ts IS NOT NULL""", (event_id,))}
    added = 0
    for match_id, url in links.items():
        if match_id in done:
            continue
        try:
            parsed = _fetch_result(client, url, match_id, refresh)
        except (FileNotFoundError, ValueError) as exc:
            log.warning("Will retry event %s match %s: %s", event_id, match_id, exc)
            complete = False
            continue
        if not _finished_result(parsed):
            log.warning("Will retry event %s match %s without a final result", event_id, match_id)
            complete = False
            continue
        with con:
            db.save_match(con, parsed)
        added += 1
    return EventResults(added, complete)


def backfill(client: HltvClient, con: sqlite3.Connection, limit: int | None = None) -> None:
    """Scrape results for every finished candidate event that has not been scraped yet."""
    now = int(time.time())
    events = con.execute(
        "SELECT event_id, name FROM events WHERE end_ts < ? AND results_scraped_at IS NULL ORDER BY start_ts",
        (now - 86400,),
    ).fetchall()
    for i, ev in enumerate(events[:limit] if limit else events, start=1):
        log.info("[%d/%d] %s", i, len(events), ev["name"])
        result = scrape_event_results(client, con, ev["event_id"])
        if result.complete:
            with con:
                con.execute("UPDATE events SET results_scraped_at=? WHERE event_id=?",
                            (int(time.time()), ev["event_id"]))
        log.info("    %d new matches, event %s", result.added, "complete" if result.complete else "queued for retry")
    classify_events(con)


def update_upcoming(client: HltvClient, con: sqlite3.Connection) -> list[int]:
    """Fetch upcoming S-tier matches and refresh results of ongoing S-tier events.

    Returns the match ids of upcoming S-tier matches with both teams known.
    """
    upcoming = parse.parse_upcoming_matches(client.get("/matches", use_cache=False), include_live=True)

    candidates = {r["event_id"]: r["coverage"] is not None
                  for r in con.execute("SELECT event_id, coverage FROM events")}
    for event_id in {m["event_id"] for m in upcoming if m["event_id"]} - set(candidates):
        ev = parse.parse_event_page(client.get(f"/events/{event_id}/x", use_cache=False), event_id)
        candidates[event_id] = is_candidate(ev)
        if candidates[event_id]:
            _save_event(con, ev)
    con.commit()

    finished = {row[0] for row in con.execute("SELECT match_id FROM matches WHERE status='finished'")}
    for m in upcoming:
        if candidates.get(m["event_id"]) and m["match_id"] not in finished:
            path = m["url"]
            try:
                parsed = parse.parse_match_page(client.get(path, use_cache=False), m["match_id"])
            except (FileNotFoundError, ValueError) as exc:
                if not m.get("live"):
                    raise
                log.info("Live match %s moved or became unavailable: %s", m["match_id"], exc)
                continue
            if parsed["match"]["status"] == "live":
                # Keep live status for the schedule. Partial results enter the model only after the match.
                parsed.update(maps=[], veto=[], player_stats=[])
            db.save_match(con, parsed, source_path=path)
    con.commit()

    # Ongoing / just-finished S-tier events: pick up new results.
    now = int(time.time())
    for (event_id,) in con.execute(
        # HLTV's event start date can be later than the first match (time zones), so allow a day of slack.
        "SELECT event_id FROM events WHERE start_ts <= ? AND end_ts >= ?", (now + 86400, now - 3 * 86400)
    ).fetchall():
        scrape_event_results(client, con, event_id, refresh=True)

    classify_events(con)
    s_tier = {r[0] for r in con.execute("SELECT event_id FROM events WHERE is_s_tier=1")}
    return [m["match_id"] for m in upcoming if m["event_id"] in s_tier and not m.get("live")]


def scrape_roles(client: HltvClient, con: sqlite3.Connection, since: str = "2024-01-01", limit: int | None = None) -> int:
    """Fetch HLTV player pages for AWPer / IGL role pills.

    Players are taken from lineups of matches since `since`, most recently active first. A page also
    shows the pills of the player's current teammates, so most players need no page of their own.
    Roles are a current snapshot: the model only uses the binary AWPer / IGL labels, which rarely change.
    """
    since_ts = int(time.mktime(time.strptime(since, "%Y-%m-%d")))
    todo = con.execute(
        """SELECT l.player_id, p.nick, MAX(m.ts) AS last_ts FROM lineups l
           JOIN matches m USING (match_id) LEFT JOIN players p USING (player_id)
           WHERE m.ts >= ? AND l.player_id NOT IN (SELECT player_id FROM player_roles)
           GROUP BY l.player_id ORDER BY last_ts DESC""",
        (since_ts,),
    ).fetchall()
    done = 0
    for i, r in enumerate(todo[:limit] if limit else todo, start=1):
        pid = r["player_id"]
        if con.execute("SELECT 1 FROM player_roles WHERE player_id = ?", (pid,)).fetchone():
            continue  # filled in from a teammate's page meanwhile
        slug = re.sub(r"[^a-z0-9]+", "-", (r["nick"] or "x").lower()).strip("-") or "x"
        rows = parse.parse_player_page(client.get(f"/player/{pid}/{slug}"), pid)
        now = int(time.time())
        db.upsert(con, "player_roles", {**rows[0], "scraped_at": now})
        for t in rows[1:]:
            con.execute("INSERT OR IGNORE INTO player_roles (player_id, awp, igl, sniping, from_page, scraped_at) "
                        "VALUES (?, ?, ?, ?, ?, ?)", (t["player_id"], t["awp"], t["igl"], t["sniping"], t["from_page"], now))
        con.commit()
        done += 1
        if i % 25 == 0:
            log.info("roles: %d pages, %d players known", done, con.execute("SELECT COUNT(*) FROM player_roles").fetchone()[0])
    return done
