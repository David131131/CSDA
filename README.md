# CSMPA · Counter-Strike Match Prediction & Analysis

[![GitHub Pages deployment](https://github.com/David131131/CSMPA/actions/workflows/pages.yml/badge.svg?branch=main)](https://github.com/David131131/CSMPA/actions/workflows/pages.yml)
[![Pull request checks](https://github.com/David131131/CSMPA/actions/workflows/ci.yml/badge.svg?event=pull_request)](https://github.com/David131131/CSMPA/actions/workflows/ci.yml)

CSMPA predicts **Counter-Strike 2** matches at Majors and top international LANs using public HLTV data. The site publishes pre-match win probabilities, explains the model, and keeps a record of its predictions.

**[Open the match desk](https://david131131.github.io/CSMPA/)** · **[Try Major Pick’Em](https://david131131.github.io/CSMPA/?view=pickem)** · [简体中文](https://david131131.github.io/CSMPA/?lang=zh-CN)

## Explore the site

| View | What you can do |
| --- | --- |
| [Upcoming matches](https://david131131.github.io/CSMPA/) | Compare series win probabilities, likely maps, and lineups. |
| [Major Pick’Em](https://david131131.github.io/CSMPA/?view=pickem) | Drag teams into your own picks and see the estimated chance of **five or more correct picks** as soon as you drop a team. Export or import a draft for the same stage. |
| [Track record](https://david131131.github.io/CSMPA/?view=record) | Filter results by event, team, or prediction source. Find published pre-match forecasts and historical backtests. |
| [Team rankings](https://david131131.github.io/CSMPA/?view=teams) | Compare team Elo histories, recent map performance, and player lineups. |
| [Model](https://david131131.github.io/CSMPA/?view=model) and [Analysis](https://david131131.github.io/CSMPA/?view=analysis) | Compare against Elo and HLTV rank baselines. Explore calibration, map trends, and month-by-month results. |

## How the predictions work

1. **Collect.** The Python pipeline gathers schedules, results, vetoes, rankings, lineups, and player statistics from [HLTV](https://www.hltv.org/) and stores them locally in SQLite.
2. **Predict.** The published ensemble averages a series-level logistic regression and a map-level logistic regression. It uses team Elo, map-specific strength, recent veto habits, player form, and event form. A simulated veto estimates which maps enter the series.
3. **Evaluate.** Historical evaluation uses chronological splits and reports accuracy, log loss, and Brier score alongside simple baselines. The live record uses forecasts with a successful GitHub Pages deployment before kickoff.
4. **Publish.** The pipeline exports JSON to `web/data/`. GitHub Actions builds the static Vite site and publishes it to GitHub Pages.

For Major Pick’Em, the opening matches use a frozen pre-stage forecast. Later pairings use Elo-based odds. When you change picks, the site rescans complete Swiss-stage simulations and reports the share in which your draft scores at least five correct slots. Official entries are submitted in CS2.

<details>
<summary>Event coverage and model inputs</summary>

The pipeline collects Majors and international LANs with a prize pool of at least **$250,000**. All Majors qualify for published predictions. Other events qualify when at least four distinct HLTV top-ten teams took part. Matches from the other collected events still feed the ratings and recent form.

- **Team strength.** Map-level Elo, map-specific offsets, recent map win rates, and head-to-head history.
- **Player form.** Recent per-map performance and opponent-adjusted long-term skill, with small samples pulled toward the average. Lineup features capture the strongest player, supporting cast, and weakest link.
- **Schedule and context.** Tournament form, experience, rest days, recent maps played, and recorded stand-ins.
- **Map selection.** Ban and pick habits from the previous 180 days and the recently observed seven-map pool. The map model also accounts for which team picked each map.

For the current benchmark and fuller methodology, see the [Model page](https://david131131.github.io/CSMPA/?view=model) and the [analysis charts](https://david131131.github.io/CSMPA/?view=analysis).

</details>

## Run locally

### Website

Use Node.js 24 from the repository root.

```bash
cd web
npm ci
npm run dev
```

The site can run from the checked-in data exports. See the [website guide](web/README.md) for the production build, browser tests, and deployment workflow.

### Data and predictions

Use Python 3.11 or newer from the repository root.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

python -m csmpa.scraper events --since 2023-09-01
python -m csmpa.scraper backfill
python -m csmpa.scraper upcoming
python -m csmpa.export --out web/data
python -m pytest
```

The scraper is designed to run on the data collection machine. It caches pages in `data/cache/` and stores the database at `data/csmpa.db`. New clones can use the website immediately. Rebuilding the predictions requires populating the database first. The scheduled update entry point is [`scripts/daily_update.sh`](scripts/daily_update.sh). It also verifies past forecasts against GitHub Pages deployments. To perform that check in a manual export, pass `--sync-pages`.

## Repository guide

| Path | Role |
| --- | --- |
| [`csmpa/scraper/`](csmpa/scraper/) and [`csmpa/db.py`](csmpa/db.py) | HLTV collection and SQLite schema for events, matches, vetoes, map results, lineups, and player stats. |
| [`csmpa/features/`](csmpa/features/) and [`csmpa/model/`](csmpa/model/) | Feature engineering, training, evaluation, and series forecasts. |
| [`web/`](web/) | Bilingual website, Pick’Em simulation, and published JSON feeds. |
| [`tests/`](tests/) and [`web/tests/`](web/tests/) | Python and Playwright tests. |
| [`docs/CODEX_HANDOFF.md`](docs/CODEX_HANDOFF.md) | Data formats shared by the pipeline and the website. |
