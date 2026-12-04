#!/usr/bin/env bash
# Runs on David's Mac (HLTV blocks cloud IPs): fetch upcoming S-tier matches and new
# results, refresh ranking inputs, write web/data/*.json, and push for GitHub Pages.
set -euo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate

python -m csmpa.backup

if ! python -m csmpa.model.valve_standings; then
  echo "Valve standings refresh failed. Using the latest local snapshot, if available." >&2
fi

python -m csmpa.scraper upcoming
python -m csmpa.scraper backfill          # picks up events that finished since the last run
python -m csmpa.export --out web/data --sync-pages

if [[ -n "$(git status --porcelain web/data)" ]]; then
  git add web/data
  git commit -m "Update predictions $(date -u +%Y-%m-%dT%H:%MZ)"
  git push origin main
fi
