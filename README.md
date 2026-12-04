# CSMPA · Counter-Strike Match Prediction & Analysis

[![GitHub Pages deployment](https://github.com/David131131/CSMPA/actions/workflows/pages.yml/badge.svg?branch=main)](https://github.com/David131131/CSMPA/actions/workflows/pages.yml)
[![Pull request checks](https://github.com/David131131/CSMPA/actions/workflows/ci.yml/badge.svg?event=pull_request)](https://github.com/David131131/CSMPA/actions/workflows/ci.yml)

CSMPA predicts **Counter-Strike 2** matches at Majors and top international LANs using public HLTV data. The site publishes pre-match win probabilities, explains the model, and keeps a record of its predictions.

**[Open the match desk](https://csmpa.cn/)** · **[Try Major Pick’Em](https://csmpa.cn/pickem/)** · [简体中文](https://csmpa.cn/zh/)

## Explore the site

| View | What you can do |
| --- | --- |
| [Upcoming matches](https://csmpa.cn/) | Compare series win probabilities, likely maps, and lineups. |
| [Major Pick’Em](https://csmpa.cn/pickem/) | Drag teams into your own picks and see the estimated chance of **five or more correct picks**. Share your lineup as a link or export a draft. |
| [Track record](https://csmpa.cn/?view=record) | Filter results by event, team, or prediction source. Find published pre-match forecasts and historical backtests. |
| [Team rankings](https://csmpa.cn/?view=teams) | Compare team Elo histories, recent map performance, and player lineups. |
| [Model](https://csmpa.cn/?view=model) and [Analysis](https://csmpa.cn/?view=analysis) | Compare against Elo and HLTV rank baselines. Explore calibration, map trends, and month-by-month results. |

## How the predictions work

1. **Collect.** The Python pipeline gathers schedules, results, vetoes, rankings, lineups, and player statistics from [HLTV](https://www.hltv.org/) and stores them locally in SQLite.
2. **Predict.** BO3 and BO5 use five frozen logistic models combined on the log-odds scale. They use pre-match rankings, series Elo, team form, and player data. Two members incorporate simulated map odds. BO1 uses the original series and map ensemble.
3. **Evaluate.** Historical evaluation uses chronological splits and reports accuracy, log loss, and Brier score alongside simple baselines. The live record uses forecasts with a successful GitHub Pages deployment before kickoff.
4. **Publish.** The pipeline exports JSON to `web/data/`. GitHub Actions builds the static Vite site and publishes it to GitHub Pages.

The original Singapore Stage 3 Pick’Em board uses the published opening forecasts and Elo for later pairings. The full-model replay uses a 120-pair BO3 matrix reconstructed after kickoff from results observed by the original cutoff. A matrix generated before kickoff drives every round for a future stage with one available. When you change picks, the site rescans complete Swiss-stage simulations and reports the share in which your draft scores at least five correct slots. Official entries are submitted in CS2.

The Model page reports the BO3/BO5 ensemble’s historical 399 correct picks across 573 matches (69.63%) and grades the current revision separately on verified pre-kickoff forecasts. It also shows the previous model’s paired VRS trial. The [frozen release artifact](csmpa/model/artifacts/bo35-committee-v1.json) records the five members, their fitted coefficients, and the shared replay cohort.

Generate a full-model matrix for a future all-BO3 Swiss stage from its opening fixtures and kickoff metadata:

```sh
python -m csmpa.major_matrix --db data/csmpa.db --stage stage.json --event-id <event_id> --out stage-with-matrix.json
```

Install the generated manifest as `web/pickem/stage.json` before building the Pick’Em page. Before replacing a published manifest, copy it into `web/pickem/archives/` so existing share links keep the same simulations. For a past stage, `--replay` uses its recorded `asOf` cutoff and labels the matrix as a reconstruction.

<details>
<summary>Event coverage and model inputs</summary>

The pipeline collects Majors and international LANs with a prize pool of at least **$250,000**. All Majors qualify for published predictions. Other events qualify when at least four distinct HLTV top-ten teams took part. Matches from the other collected events still feed the ratings and recent form.

- **Team strength.** Map-level Elo, map-specific offsets, recent map win rates, and head-to-head history.
- **Player form.** Recent per-map performance and opponent-adjusted long-term skill, with small samples pulled toward the average. Lineup features capture the strongest player, supporting cast, and weakest link.
- **Schedule and context.** Tournament form, experience, rest days, recent maps played, and recorded stand-ins.
- **Map selection.** Ban and pick habits from the previous 180 days and the recently observed seven-map pool. The map model also accounts for which team picked each map.

For the current benchmark and fuller methodology, see the [Model page](https://csmpa.cn/?view=model) and the [analysis charts](https://csmpa.cn/?view=analysis).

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

Fresh BO3 and BO5 match pages fetched before kickoff also append a roster observation to the local database. Each observation includes its timestamp, the listed players on each side, and any explicit substitution notes. The archive keeps empty and incomplete listings as observations of availability. It can be compared with the eventual lineup after the match and is independent of the forecast archive.

### Production maintenance

- The schedule shows the published export time. The hourly [schedule health check](https://github.com/David131131/CSMPA/actions/workflows/site-health.yml) fails if the public feed is more than six hours and thirty minutes old. Enable failed workflow notifications in [GitHub notification settings](https://github.com/settings/notifications) to receive alerts for runs assigned to your account.
- The updater makes one consistent SQLite backup per UTC week in `data/backups/` before scraping. To run this step by hand, use `python -m csmpa.backup`. The copies are stored locally on the collection Mac.
- The updater refreshes the local Valve standings cache using the first published snapshot of each global table. `python -m csmpa.model.valve_standings` refreshes it manually. An unavailable or more than 45-day-old standings table contributes neutral points in the ensemble.
- The production build generates [sitemap.xml](https://csmpa.cn/sitemap.xml) for the English and Chinese landing pages, current events, recent matches, and archived Pick’Em stages. After verifying the production website in Search Console, submit `sitemap.xml` in its Sitemaps view. Keep the ownership file in `web/public/` so verification continues to work.

## Repository guide

| Path | Role |
| --- | --- |
| [`csmpa/scraper/`](csmpa/scraper/) and [`csmpa/db.py`](csmpa/db.py) | HLTV collection and SQLite schema for events, matches, vetoes, map results, lineups, and player stats. |
| [`csmpa/features/`](csmpa/features/) and [`csmpa/model/`](csmpa/model/) | Feature engineering, training, evaluation, and series forecasts. |
| [`web/`](web/) | Bilingual website, Pick’Em simulation, and published JSON feeds. |
| [`tests/`](tests/) and [`web/tests/`](web/tests/) | Python and Playwright tests. |
| [`docs/CODEX_HANDOFF.md`](docs/CODEX_HANDOFF.md) | Data formats shared by the pipeline and the website. |
