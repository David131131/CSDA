"""Import forecasts from immutable commits after GitHub Pages reports a successful deploy."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import sqlite3
import subprocess

from csmpa import db

REPO = "David131131/CSMPA"
API = f"https://api.github.com/repos/{REPO}"
RAW = f"https://raw.githubusercontent.com/{REPO}"
# First public model exports were published on this date.
FIRST_EXPORT_DATE = "2026-12-01T00:00:00Z"
LOG = logging.getLogger(__name__)


def _get_json(url):
    # The system curl uses the OS trust store on the publishing Mac.
    args = ["curl", "--disable", "--fail", "--silent", "--show-error", "--max-time", "15",
            "--header", "Accept: application/json", "--user-agent", "CSMPA-publication-sync",
            "--config", "-", url]
    config = ""
    if url.startswith(API + "/") and (token := os.environ.get("GITHUB_TOKEN")):
        config = "header = " + json.dumps(f"Authorization: Bearer {token}") + "\n"
    completed = subprocess.run(args, input=config, capture_output=True, text=True)
    if completed.returncode:
        raise OSError(completed.stderr.strip())
    return json.loads(completed.stdout)


def _timestamp(value):
    return int(dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def _snapshots(batch, published_at):
    legacy = re.fullmatch(r"ensemble-\d{4}-\d{2}-\d{2}", batch.get("model_version", ""))
    generated = _timestamp(batch["generated_at"])
    for match in batch["matches"]:
        start = _timestamp(match["start_time"])
        lineup = (match["team1"]["id"], match["team2"]["id"])
        snapshot = match.get("forecast_snapshot")
        if snapshot is None and legacy:
            snapshot = {"match_id": match["match_id"], "revision": db.LEGACY_REVISION,
                        "made_at": generated, "start_ts": start, "team1_id": lineup[0],
                        "team2_id": lineup[1], "p_team1": match["p_team1"], "inputs": {}}
        if snapshot is None:
            continue
        if not snapshot["made_at"] <= published_at < start:
            continue  # includes local forecasts that reached GitHub Pages after kickoff
        if (snapshot["match_id"] != match["match_id"]
                or (snapshot["team1_id"], snapshot["team2_id"]) != lineup
                or snapshot["start_ts"] != start
                or round(snapshot["p_team1"], 4) != match["p_team1"]):
            raise ValueError(f"Published forecast for match {match['match_id']} does not match its snapshot")
        yield snapshot


def sync_pages(con: sqlite3.Connection, get_json=_get_json) -> int:
    """Use successful deployments of main, including ones superseded by newer deployments."""
    stored = {row[0] for row in con.execute("SELECT deployment_id FROM synced_pages_deployments")}
    receipts = 0
    page = 1
    while True:
        try:
            deployments = get_json(f"{API}/deployments?environment=github-pages&ref=main&per_page=100&page={page}")
        except (ValueError, OSError) as exc:
            LOG.warning("Could not list Pages deployments. Previously verified forecasts remain available: %s", exc)
            break

        for deployment in deployments:
            deployment_id = deployment["id"]
            sha = deployment["sha"]
            if (deployment_id in stored or deployment["created_at"] < FIRST_EXPORT_DATE
                    or deployment["ref"] != "main" or deployment["environment"] != "github-pages"
                    or not re.fullmatch(r"[0-9a-f]{40}", sha)):
                continue
            try:
                statuses = get_json(f"{API}/deployments/{deployment_id}/statuses?per_page=100")
                published_at = min((_timestamp(status["created_at"]) for status in statuses
                                    if status["state"] == "success" and status.get("environment_url")), default=None)
                if published_at is None:
                    continue
                batch = get_json(f"{RAW}/{sha}/web/data/upcoming.json")
                snapshots = list(_snapshots(batch, published_at))
                with con:
                    for snapshot in snapshots:
                        db.record_publication(con, snapshot, deployment_id, published_at)
                    con.execute("INSERT OR IGNORE INTO synced_pages_deployments VALUES (?)", (deployment_id,))
                receipts += len(snapshots)
            except (ValueError, OSError, KeyError, sqlite3.IntegrityError) as exc:
                LOG.warning("Will retry Pages deployment %s: %s", deployment_id, exc)
        if len(deployments) < 100 or deployments[-1]["created_at"] < FIRST_EXPORT_DATE:
            break
        page += 1
    return receipts
