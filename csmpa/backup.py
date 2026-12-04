"""Create one consistent SQLite copy per UTC week on the collection machine."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3
import tempfile


def weekly_backup(source: Path, directory: Path, today: date | None = None) -> Path | None:
    today = today or datetime.now(timezone.utc).date()
    monday = today - timedelta(days=today.weekday())
    destination = directory / f"csmpa-{monday.isoformat()}.db"
    if destination.exists():
        return None
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=directory, suffix=".db", delete=False) as staging:
        temporary = Path(staging.name)
    try:
        with (
            closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as live,
            closing(sqlite3.connect(temporary)) as backup,
        ):
            live.backup(backup)
            if backup.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise sqlite3.DatabaseError("The weekly SQLite backup failed quick_check")
        try:
            os.link(temporary, destination)
        except FileExistsError:
            return None
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/csmpa.db"))
    parser.add_argument("--out", type=Path, default=Path("data/backups"))
    args = parser.parse_args()
    created = weekly_backup(args.db, args.out)
    if created is not None:
        print(f"Weekly SQLite backup: {created}")


if __name__ == "__main__":
    main()
