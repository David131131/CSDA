from datetime import date, datetime, timedelta, timezone
import sqlite3

import pytest

from csmpa.backup import weekly_backup
from scripts.check_site_freshness import schedule_age


def test_weekly_backup_copies_committed_wal_data_and_keeps_the_first_snapshot(tmp_path):
    source = tmp_path / "schedule.db"
    backups = tmp_path / "backups"
    with sqlite3.connect(source) as live:
        live.execute("PRAGMA journal_mode=WAL")
        live.execute("CREATE TABLE matches (id INTEGER)")
        live.execute("INSERT INTO matches VALUES (1)")
        live.commit()
        first = weekly_backup(source, backups, date(2026, 12, 3))
        assert first == backups / "csmpa-2026-11-30.db"

        live.execute("INSERT INTO matches VALUES (2)")
        live.commit()
        assert weekly_backup(source, backups, date(2026, 12, 6)) is None
        next_week = weekly_backup(source, backups, date(2026, 12, 7))

    with sqlite3.connect(first) as saved:
        assert saved.execute("SELECT id FROM matches").fetchall() == [(1,)]
    with sqlite3.connect(next_week) as saved:
        assert saved.execute("SELECT id FROM matches ORDER BY id").fetchall() == [(1,), (2,)]


def test_missing_database_does_not_create_an_empty_backup(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        weekly_backup(tmp_path / "missing.db", tmp_path / "backups")
    assert not list((tmp_path / "backups").iterdir())


def test_schedule_age_requires_a_valid_public_timestamp():
    now = datetime(2026, 12, 4, 1, tzinfo=timezone.utc)
    assert schedule_age({"generated_at": "2026-12-03T18:30:00Z", "matches": []}, now) == timedelta(hours=6, minutes=30)
    with pytest.raises(ValueError, match="future"):
        schedule_age({"generated_at": "2026-12-04T02:00:00Z", "matches": []}, now)
    with pytest.raises(ValueError, match="Malformed"):
        schedule_age({"generated_at": "2026-12-03T18:30:00", "matches": []}, now)
