# CSDA: Counter-Strike Data Analysis

Predicting the winners of CS2 S-tier matches (Majors and big international LANs) from public HLTV data.

The project runs in four stages:

1. **Data collection**: scrape S-tier events, results, map vetoes, map scores, lineups, rankings and per-player stats from HLTV into SQLite. *(in progress)*
2. **Cleaning, exploratory analysis and feature engineering**: Elo ratings, head-to-head, recent form, player form, map pools, match format.
3. **Modelling and evaluation**: baselines vs. logistic regression / gradient boosting, time-based splits, accuracy, log loss, Brier score, calibration.
4. **Website and automation**: a public site that predicts every upcoming S-tier match and tracks its own record.

## S-tier definition

Every HLTV-classified Major, plus every international LAN with a prize pool of at least $250,000. Data starts at the CS2 release (September 2023).

## Running the scraper

HLTV is behind Cloudflare and blocks most cloud/datacenter IPs, so the scraper is meant to run on a personal computer.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m csda.scraper events --since 2023-09-01   # list S-tier events
python -m csda.scraper backfill                     # scrape every finished event (slow, polite: ~3-6 s per page)
python -m csda.scraper upcoming                     # upcoming S-tier matches + fresh results
python -m csda.scraper summary                      # row counts
```

Pages are cached under `data/cache/` (git-ignored), so re-runs only fetch what is new. The database lives at `data/csda.db`.

## Data model

| table | one row per |
|---|---|
| `events` | event (type, prize pool, dates, location) |
| `matches` | match (teams, score, winner, best-of, LAN, HLTV and VRS rank at match time) |
| `vetoes` | veto step (team, removed/picked/left over, map) |
| `match_maps` | map of a match (rounds, picked by, starting side, half scores) |
| `lineups` | player in a team's lineup for a match |
| `player_stats` | player per map (`mapstats_id`) and per match (`mapstats_id = 0`): K, D, ADR, KAST, Swing, Rating |

## Tests

```bash
python -m pytest
```
