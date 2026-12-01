"""Scraping pipeline: which pages to fetch, in what order, and how to store them.

S-tier definition used throughout the project:
  * every event HLTV classifies as a Major (eventType=MAJOR), plus
  * international LAN events (eventType=INTLLAN) with a prize pool of at least $250,000.
"""

from __future__ import annotations

import datetime as dt
import logging
import sqlite3
import time

from csda import db
from csda.scraper import parse
from csda.scraper.http import HltvClient

log = logging.getLogger(__name__)

S_TIER_MIN_PRIZE = 250_000


def is_s_tier(event: dict) -> bool:
    if event.get("event_type") == "MAJOR" or "major" in (event.get("name") or "").lower():
        return True
    return (event.get("prize_usd") or 0) >= S_TIER_MIN_PRIZE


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
                    ev["is_s_tier"] = int(is_s_tier(ev))
                    existing = con.execute("SELECT results_scraped_at FROM events WHERE event_id=?", (ev["event_id"],)).fetchone()
                    ev["results_scraped_at"] = existing["results_scraped_at"] if existing else None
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
    """Scrape results for every finished S-tier event that has not been scraped yet."""
    now = int(time.time())
    events = con.execute(
        "SELECT event_id, name FROM events WHERE is_s_tier=1 AND end_ts < ? AND results_scraped_at IS NULL ORDER BY start_ts",
        (now - 86400,),
    ).fetchall()
    for i, ev in enumerate(events[:limit] if limit else events, start=1):
        log.info("[%d/%d] %s", i, len(events), ev["name"])
        n = scrape_event_results(client, con, ev["event_id"])
        con.execute("UPDATE events SET results_scraped_at=? WHERE event_id=?", (int(time.time()), ev["event_id"]))
        con.commit()
        log.info("    %d new matches", n)


def update_upcoming(client: HltvClient, con: sqlite3.Connection) -> list[int]:
    """Fetch upcoming S-tier matches and refresh results of ongoing S-tier events.

    Returns the match ids of upcoming S-tier matches with both teams known.
    """
    upcoming = parse.parse_upcoming_matches(client.get("/matches", use_cache=False))

    known = {r["event_id"]: r["is_s_tier"] for r in con.execute("SELECT event_id, is_s_tier FROM events")}
    for event_id in {m["event_id"] for m in upcoming if m["event_id"]} - set(known):
        ev = parse.parse_event_page(client.get(f"/events/{event_id}/x", use_cache=False), event_id)
        ev["is_s_tier"] = int(is_s_tier(ev))
        db.upsert(con, "events", ev)
        known[event_id] = ev["is_s_tier"]
    con.commit()

    s_tier_ids = []
    for m in upcoming:
        if not known.get(m["event_id"]):
            continue
        parsed = parse.parse_match_page(client.get(m["url"], use_cache=False), m["match_id"])
        db.save_match(con, parsed)
        s_tier_ids.append(m["match_id"])
    con.commit()

    # Ongoing / just-finished S-tier events: pick up new results.
    now = int(time.time())
    for (event_id,) in con.execute(
        "SELECT event_id FROM events WHERE is_s_tier=1 AND start_ts <= ? AND end_ts >= ?", (now, now - 3 * 86400)
    ).fetchall():
        scrape_event_results(client, con, event_id, refresh=True)
    return s_tier_ids
