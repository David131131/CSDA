"""Frozen specification and the exclusive upper bound of its development cohort."""
from datetime import datetime, timezone

REVISION = "ensemble-kd-v1"
DEVELOPMENT_END = int(datetime(2026, 12, 3, tzinfo=timezone.utc).timestamp())
