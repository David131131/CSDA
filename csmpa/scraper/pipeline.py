"""Scraping pipeline: which pages to fetch, in what order, and how to store them.

Prize money alone is a poor tier signal ($250k regional events vs. $250k IEMs), so
events are classified in two passes:

  1. Candidates (scraped): every HLTV Major event (incl. its stages) and every
     international LAN with a prize pool of at least $250,000.
  2. S-tier (used as prediction targets): Majors, plus candidates where at least
     S_TIER_MIN_TOP10 distinct teams ranked HLTV top 10 at match time took part.

Non-S-tier candidates are still kept: their matches help the ratings and form features.
"""

from __future__ import annotations

import datetime as dt
import logging
import sqlite3
import time

from csmpa import db
from csmpa.scraper import parse
from csmpa.scraper.http import HltvClient

log = logging.getLogger(__name__)

S_TIER_MIN_PRIZE = 250_000
S_TIER_MIN_TOP10 = 4


def is_major(event: dict) -> bool:
    return event.get("event_type") == "MAJOR" or "major" in (event.get("name") or "").lower()


def is_candidate(event: dict) -> bool:
    return is_major(event) or (event.get("prize_usd") or 0) >= S_TIER_MIN_PRIZE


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
               WHEN event_type = 'MAJOR' OR LOWER(name) LIKE '%major%' THEN 1
               WHEN COALESCE(prize_usd, 0) >= ? AND top10_teams >= ? THEN 1
               ELSE 0 END""",
        (S_TIER_MIN_PRIZE, S_TIER_MIN_TOP10),
    )
    con.commit()


def scrape_events(client: HltvClient, con: sqlite3.Connection, since: str, until: str | None = None) -> int:
    """Fill the events table from the HLTV archive, one calendar year at a time."""
    start = dt.date.fromisoformat(since)
    end = dt.date.fromisoformat(until) if until else dt.date.today()
    found = 0
    for year in range(start.year, end.year + 1):
        y0 = max(start, dt.date(year, 1, 1))
        y1 = min(end, dt.date(year, 12, 31))
        for event_type, extra in (("MAJOR", ""), ("INTLLAN", f"&prizeMin={S_TIER_MIN_PRIZE}&prizeMax=10000000")):
            offset = 0
            while True:
                path = f"/events/archive?startDate={y0}&endDate={y1}&eventType={event_type}{extra}&offset={offset}"
                rows = parse.parse_events_archive(client.get(path, use_cache=y1 < dt.date.today()), event_type)
                for ev in rows:
                    existing = con.execute("SELECT results_scraped_at, is_s_tier, top10_teams FROM events WHERE event_id=?", (ev["event_id"],)).fetchone()
                    for col in ("results_scraped_at", "is_s_tier", "top10_teams"):
                        ev[col] = existing[col] if existing else None
                    db.upsert(con, "events", ev)
                found += len(rows)
                con.commit()
                if len(rows) < 50:
                    break
                offset += len(rows)
    log.info("events: %d rows from archive", found)
    return found


def scrape_event_results(client: HltvClient, con: sqlite3.Connection, event_id: int, refresh: bool = False) -> int:
    """Fetch every finished match of one event."""
    match_links, offset = [], 0
    while True:
        html = client.get(f"/results?event={event_id}&offset={offset}", use_cache=not refresh)
        page = parse.parse_results_list(html)
        match_links.extend(page)
        pg = parse.parse_pagination(html)
        if not pg or pg[1] >= pg[2] or not page:
            break
        offset = pg[1]

    done = {r[0] for r in con.execute("SELECT match_id FROM matches WHERE event_id=? AND status='finished'", (event_id,))}
    n = 0
    for link in match_links:
        if link["match_id"] in done:
            continue
        try:
            parsed = parse.parse_match_page(client.get(link["url"]), link["match_id"])
        except FileNotFoundError:
            log.warning("match %s disappeared", link["match_id"])
            continue
        db.save_match(con, parsed)
        con.commit()
        n += 1
    return n


def backfill(client: HltvClient, con: sqlite3.Connection, limit: int | None = None) -> None:
    """Scrape results for every finished candidate event that has not been scraped yet."""
    now = int(time.time())
    events = con.execute(
        "SELECT event_id, name FROM events WHERE end_ts < ? AND results_scraped_at IS NULL ORDER BY start_ts",
        (now - 86400,),
    ).fetchall()
    for i, ev in enumerate(events[:limit] if limit else events, start=1):
        log.info("[%d/%d] %s", i, len(events), ev["name"])
        n = scrape_event_results(client, con, ev["event_id"])
        con.execute("UPDATE events SET results_scraped_at=? WHERE event_id=?", (int(time.time()), ev["event_id"]))
        con.commit()
        log.info("    %d new matches", n)
    classify_events(con)


def update_upcoming(client: HltvClient, con: sqlite3.Connection) -> list[int]:
    """Fetch upcoming S-tier matches and refresh results of ongoing S-tier events.

    Returns the match ids of upcoming S-tier matches with both teams known.
    """
    upcoming = parse.parse_upcoming_matches(client.get("/matches", use_cache=False))

    candidates = {r["event_id"]: is_candidate(dict(r)) for r in con.execute("SELECT event_id, name, event_type, prize_usd FROM events")}
    for event_id in {m["event_id"] for m in upcoming if m["event_id"]} - set(candidates):
        ev = parse.parse_event_page(client.get(f"/events/{event_id}/x", use_cache=False), event_id)
        candidates[event_id] = is_candidate(ev)
        if candidates[event_id]:
            db.upsert(con, "events", ev)
    con.commit()

    for m in upcoming:
        if candidates.get(m["event_id"]):
            db.save_match(con, parse.parse_match_page(client.get(m["url"], use_cache=False), m["match_id"]))
    con.commit()

    # Ongoing / just-finished S-tier events: pick up new results.
    now = int(time.time())
    for (event_id,) in con.execute(
        "SELECT event_id FROM events WHERE start_ts <= ? AND end_ts >= ?", (now, now - 3 * 86400)
    ).fetchall():
        scrape_event_results(client, con, event_id, refresh=True)

    classify_events(con)
    s_tier = {r[0] for r in con.execute("SELECT event_id FROM events WHERE is_s_tier=1")}
    return [m["match_id"] for m in upcoming if m["event_id"] in s_tier]
