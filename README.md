# CSMPA: Counter-Strike Match Prediction & Analysis

Predicting the winners of CS2 S-tier matches (Majors and big international LANs) from public HLTV data.

The project runs in four stages:

1. **Data collection**: scrape S-tier events, results, map vetoes, map scores, lineups, rankings and per-player stats from HLTV into SQLite. *(in progress)*
2. **Cleaning, exploratory analysis and feature engineering**: Elo ratings, head-to-head, recent form, player form, map pools, match format.
3. **Modelling and evaluation**: baselines vs. logistic regression / gradient boosting, time-based splits, accuracy, log loss, Brier score, calibration.
4. **Website and automation**: a public site that predicts every upcoming S-tier match and tracks its own record.

## S-tier definition

Prize money alone is a poor signal (a $250k regional LAN is not an IEM), so events are classified in two passes:

1. **Candidates** (scraped): every HLTV Major event, including its stages, and every international LAN with a prize pool of at least $250,000.
2. **S-tier** (prediction targets): Majors, plus candidates where at least 4 distinct teams ranked in the HLTV top 10 at match time took part.

Non-S-tier candidates are kept because their matches still feed ratings and form features. Data starts at the CS2 release (September 2023).

## Running the scraper

HLTV is behind Cloudflare and blocks most cloud/datacenter IPs, so the scraper is meant to run on a personal computer.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m csmpa.scraper events --since 2023-09-01   # list S-tier events
python -m csmpa.scraper backfill                     # scrape every finished event (slow, polite: ~3-6 s per page)
python -m csmpa.scraper upcoming                     # upcoming S-tier matches + fresh results
python -m csmpa.scraper summary                      # row counts
```

Pages are cached under `data/cache/`, so re-runs only fetch what is new. The database lives at `data/csmpa.db`. The whole `data/` folder is git-ignored: the database stays on the machine that scrapes, and only derived outputs (the website's JSON) are committed.

## Features and model

`python -m csmpa.export` builds features, evaluates models and writes the website's JSON to `web/data/`.

Features (all team1 minus team2, computed only from information available before the match):

| feature | meaning |
|---|---|
| `elo_diff` | map-level Elo, seeded from the HLTV rank at a team's first appearance |
| `veto_logit` | series win probability from a simulated map veto (see below), as log-odds |
| `map_adv` | each team's strength on the maps the veto is expected to produce |
| `log_rank_ratio`, `log_vrs_ratio` | HLTV and Valve rankings at match time (log scale: #1 vs #5 matters more than #31 vs #35) |
| `map_winrate_diff` | win rate over each team's last 15 maps |
| `player_rating_diff` | mean HLTV rating of today's five players over their last 10 maps |
| `star_diff` | long-term skill of each team's best player (see below) |
| `depth_diff` | mean long-term skill of the other four players |
| `weakest_diff` | long-term skill of each team's weakest player |
| `h2h_diff` | head-to-head series wins minus losses over the last 12 months |
| `roster_stability_diff` | share of today's lineup that also played the team's previous 3 matches |
| `experience_diff` | matches at big events in the last 180 days |
| `rest_days_diff` | days since each team's previous match |
| `standin_diff` | HLTV reports a substitute for the team |
| `event_form_diff` | series won minus lost earlier in the same event |
| `load_7d_diff` | maps played in the previous 7 days (fatigue) |

### Player skill

Short-term form (last 10 maps) is noisy, so every player also gets a long-term skill estimate: an exponentially weighted average of their per-map HLTV rating (half-life 25 maps, up to 80 maps). Two adjustments:

- **Opponent strength:** +0.10 rating per 100 Elo the opponent is above 1500, so a 1.10 against Vitality is worth more than a 1.10 against a qualifier team.
- **Shrinkage:** 8 maps of an average player (1.00) are added to every estimate, so one great event does not make a star.

From today's five players the model takes the star, the supporting cast and the weakest link. A team carried by one star and a team of five solid players can have the same average, and these features tell them apart.

### Map veto model

Maps decide CS matches, so the model has a map layer:

1. **Team-on-map ratings:** next to its overall Elo, every team has an offset per map (e.g. +60 on Nuke, -40 on Ancient), updated after every map it plays and capped so a few results can't dominate.
2. **Veto habits:** from each team's vetoes over the last 180 days, how often it removes or picks each map, with first bans counted double (a permanent ban is the strongest signal).
3. **Veto simulation:** the active seven-map pool comes from recent vetoes, so map pool rotations are handled. The Bo1/Bo3/Bo5 veto is simulated 300 times with choices drawn from those habits, nudged towards strong maps for picks and weak maps for bans. Combining the per-map win chances over the simulated map lists gives the series win probability and the chance each map is played.

`metrics.json` reports how often the predicted maps match the real ones, against random guessing.

Evaluation is time-based: models train on every finished match before a cutoff and are tested only on S-tier matches after it. Baselines are "higher HLTV rank wins" and pure Elo. Models are symmetric (trained on both team orders), so HLTV's team order cannot leak into predictions. The published model is logistic regression, because its per-feature contributions explain each prediction on the site.

### Tuning

`python scripts/tune.py` tunes on a validation period (the last 30% of S-tier matches before the test cutoff) and scores the test period exactly once at the end. It searches Elo step sizes, regularisation, recency weighting and S-tier weighting, runs backward feature elimination, and fits a calibration temperature. Results on the test period (668 S-tier matches, Dec 2025 to Nov 2026):

| model | accuracy | log loss |
|---|---|---|
| Higher HLTV rank wins | 66.5% | - |
| Elo (k=12) | 67.5% | 0.616 |
| Logistic regression, all features | 67.8% | 0.610 |
| Gradient boosting | 66.0% | 0.611 |
| **Logistic regression, tuned (published)** | **68.0%** | **0.614** |

Tuning improved validation log loss from 0.641 to 0.624, but on the test period every model lands within about two points of the rank baseline. With these features the remaining randomness in top-level CS dominates. More signal has to come from new data, not more tuning.

### Walk-forward check

A single train/test split leaves only a few hundred test matches, which is too few to tell a 1-point edge from luck. `python -m csmpa.model.walk_forward` retrains the models before every month from January 2025 on, predicts that month's S-tier matches, and bootstraps 95% intervals. On 1,375 matches (December 2026):

| | Accuracy | 95% interval | Log loss |
|---|---|---|---|
| Higher HLTV rank wins | 66.2% | 63.7–68.7% | – |
| Elo | 66.5% | 64.0–69.0% | 0.614 |
| Match model alone | 66.9% | 64.4–69.4% | 0.612 |
| **Published ensemble (match + map model)** | **66.8%** | 64.3–69.3% | **0.608** |
| Ensemble minus rank | +0.6 points | −1.5 to +2.6 | |

The model is not yet clearly better than the simple baselines at picking winners. The ensemble's probabilities are slightly better (log loss 0.608 vs 0.614 for Elo, 95% interval for the gap −0.014 to +0.003). The same chart is on the site's Analysis page and refreshes with every export.

### Map model

`csmpa/model/map_model.py` trains on one row per played map (5,058 maps vs 2,317 matches): Elo gap, the two teams' Elo offsets and 365-day records on that map, who picked the map (+1/−1/0 for the decider), and the match model's player and form features. Series probabilities come from running the veto simulation with the map model as the per-map probability, including who picked each map. The published probability is the average of this and the match model.

Walk-forward on single S-tier maps, 2026: map model log loss 0.647 vs 0.660 for Elo with map offsets (accuracy 62.5% for both). Picking a map is worth about 52–53% for the picker. Once the overall Elo gap is known, the map-specific offsets and records add very little, which is a finding in itself.

Also tested and not adopted: regressing a team's Elo toward the average when two or more of its five players change (`EloConfig.roster_regress`). It fires about 90 times in the data and did not change validation log loss (0.6159 without, 0.6154 to 0.6162 with), probably because Elo recovers within a few maps and the player-skill features already see the new lineup. It stays off by default.

Also tested and not adopted: AWPer and rifler matchups. `python -m csmpa.scraper roles` reads each player's role pills (AWPer, IGL) from HLTV player pages into `player_roles` (726 players). `csmpa/features/build.py` turns them into AWPer-vs-AWPer skill, rifler-vs-rifler skill, best-rifler-vs-best-rifler and has-a-dedicated-AWPer differences, using our own historical player skill, not HLTV's attribute scores. In the walk-forward check (`scripts/role_eval.py`), adding them lowered 2025 log loss by about 0.005 but cost 1 to 2 points of accuracy in 2026 with no log-loss gain, and replacing the supporting-cast feature with them did no better. Rifler skill is 0.96 correlated with the supporting-cast feature, so most of the signal was already in the model. The features are computed and stored but are not in `MODEL_FEATURES`. The role labels are also a current snapshot, which adds a little noise for older matches.

### A leak worth knowing about

HLTV match pages show a VRS rank next to each team. It is recomputed daily and already includes results from the match day, so using it directly made the model look 75.6% accurate. The pipeline only uses the VRS rank from a team's previous match day, and `tests/test_model.py::test_same_day_vrs_rank_is_not_used` guards against this.

`scripts/daily_update.sh` runs the whole loop on the scraping machine: upcoming matches, new results, export, and a commit of `web/data/`.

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
