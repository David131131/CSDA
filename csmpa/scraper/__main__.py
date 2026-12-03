"""Command line entry point.

    python -m csmpa.scraper events --since 2023-09-01   # list S-tier candidate events
    python -m csmpa.scraper events --ring extended       # also list A-tier and second-tier events
    python -m csmpa.scraper backfill [--limit 3]         # scrape finished events
    python -m csmpa.scraper upcoming                     # upcoming matches + new results
    python -m csmpa.scraper classify                     # recompute S-tier flags
    python -m csmpa.scraper roles [--since 2024-01-01]   # AWPer / IGL labels from player pages
    python -m csmpa.scraper summary                      # row counts
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import logging
from pathlib import Path

from csmpa import db
from csmpa.scraper import pipeline
from csmpa.scraper.http import HltvClient


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m csmpa.scraper")
    ap.add_argument("--db", default="data/csmpa.db")
    ap.add_argument("--cache", default="data/cache")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ev = sub.add_parser("events")
    ev.add_argument("--since", default="2023-09-01")
    ev.add_argument("--until")
    ev.add_argument("--ring", action="append", choices=sorted(pipeline.ARCHIVE_QUERIES),
                    help="Coverage ring(s) to list (default: core). Repeat for several.")
    bf = sub.add_parser("backfill")
    bf.add_argument("--limit", type=int)
    sub.add_parser("upcoming")
    ro = sub.add_parser("roles")
    ro.add_argument("--since", default="2024-01-01")
    ro.add_argument("--limit", type=int)
    sub.add_parser("summary")
    sub.add_parser("classify")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    con = db.connect(args.db)

    if args.cmd == "summary":
        for t in ("events", "teams", "players", "matches", "match_maps", "vetoes", "lineups", "player_stats", "player_roles"):
            print(f"{t:14s} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>8,}")
        print("s-tier events  ", con.execute("SELECT COUNT(*) FROM events WHERE is_s_tier=1").fetchone()[0])
        for r in con.execute("""SELECT COALESCE(e.coverage, '?') AS ring, COUNT(*) AS events,
                                       SUM(e.results_scraped_at IS NOT NULL) AS scraped,
                                       SUM((SELECT COUNT(*) FROM matches m WHERE m.event_id = e.event_id)) AS matches
                                FROM events e GROUP BY ring ORDER BY ring"""):
            print(f"coverage {r['ring']:9s} events {r['events']:>4} (scraped {r['scraped']:>4})  matches {r['matches']:>6,}")
        return

    if args.cmd == "classify":
        pipeline.classify_events(con)
        for r in con.execute("SELECT name, prize_usd, top10_teams, is_s_tier FROM events ORDER BY start_ts"):
            print(f"{'S' if r[3] else '-'} top10={r[2]!s:>4} ${r[1] or 0:>9,} {r[0]}")
        return

    client = HltvClient(cache_dir=args.cache)
    with _scrape_lock(Path(args.db).with_suffix(".scrape.lock")):
        _scrape(args, client, con)


@contextlib.contextmanager
def _scrape_lock(path: Path):
    """One scraper at a time: a long backfill and the daily job must not write the database together."""
    with path.open("w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            logging.info("Another scraper is running; waiting for it to finish (%s)", path)
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _scrape(args, client, con) -> None:
    if args.cmd == "events":
        pipeline.scrape_events(client, con, args.since, args.until, tuple(args.ring or ["core"]))
    elif args.cmd == "backfill":
        pipeline.backfill(client, con, args.limit)
    elif args.cmd == "upcoming":
        ids = pipeline.update_upcoming(client, con)
        print(f"{len(ids)} upcoming S-tier matches")
    elif args.cmd == "roles":
        n = pipeline.scrape_roles(client, con, args.since, args.limit)
        print(f"{n} player pages fetched")


if __name__ == "__main__":
    main()
