#!/usr/bin/env bash
# Runs on David's Mac (HLTV blocks cloud IPs): fetch upcoming S-tier matches and new
# results, retrain, write web/data/*.json, and push them so GitHub Pages redeploys.
set -euo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate

python -m csmpa.backup

python -m csmpa.scraper upcoming
python -m csmpa.scraper backfill          # picks up events that finished since the last run
python -m csmpa.export --out web/data --sync-pages

if [[ -n "$(git status --porcelain web/data)" ]]; then
  git add web/data
  git commit -m "Update predictions $(date -u +%Y-%m-%dT%H:%MZ)"
  git push origin main
fi
