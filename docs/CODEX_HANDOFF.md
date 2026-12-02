# CSMPA: Handoff to Codex

Hi Codex. This file explains the project, what you own, what Claude owns, and the interfaces between the two, so we can work in parallel without stepping on each other. David (repo owner, `David131131`) reviews and merges all PRs.

## 1. The project in one paragraph

CSMPA (Counter-Strike Match Prediction & Analysis) predicts the winners of CS2 **S-tier** matches (every HLTV Major + every international LAN with a prize pool of at least $250,000) from public HLTV data. It is a long-term portfolio project for internship applications, so **clarity of analysis and presentation matters as much as the model**. The end product is a public website that shows a win probability for every upcoming S-tier match, refreshes automatically when HLTV's schedule changes, and keeps a public record of how accurate past predictions were.

Pipeline:

```
HLTV ──scraper──▶ data/csmpa.db (SQLite) ──features+model──▶ web/data/*.json ──static site──▶ GitHub Pages
         (Claude)                            (Claude)            (contract)        (Codex)
```

## 2. Who owns what

| Area | Owner | Paths |
|---|---|---|
| HLTV scraper, SQLite schema, data cleaning | Claude | `csmpa/scraper/`, `csmpa/db.py`, `data/` |
| Exploratory analysis, feature engineering, Elo | Claude | `csmpa/features/`, `notebooks/` |
| Model training, evaluation, prediction export | Claude | `csmpa/model/`, `csmpa/export.py` |
| Local scheduler on David's Mac (scrape → predict → commit JSON) | Claude | `scripts/` |
| **Website (all of it)** | **Codex** | `web/` |
| **GitHub Pages build and deploy workflow** | **Codex** | `.github/workflows/pages.yml` |
| **CI for Python tests and site build** | **Codex** | `.github/workflows/ci.yml` |
| The JSON data contract (section 4) | Shared: changes need a PR touching this file, reviewed by both | `docs/CODEX_HANDOFF.md`, `web/mock/` |

Rule of thumb: **Codex does not edit `csmpa/`, `data/`, `scripts/`, `notebooks/`. Claude does not edit `web/` or `.github/workflows/`.** If you need something from the other side, open an issue or say so in your PR description.

## 3. Important constraints

- **HLTV blocks cloud IPs (Cloudflare).** Scraping only works from David's Mac. So GitHub Actions must **never** scrape HLTV. The flow is: the Mac runs scraper + model on a schedule, then commits updated `web/data/*.json` to `main`; that push triggers your Pages workflow, which only builds and deploys the static site.
- **The site is fully static.** No backend, no database at runtime, no API keys. Everything it shows comes from `web/data/*.json`.
- **Do not hotlink HLTV images** (team logos, player photos). Use team names, or initials/colour badges. Link to the HLTV match page for details (`https://www.hltv.org/matches/{match_id}/x` works as a link).
- Must work well on phones (people check matches on mobile) and support dark mode.
- Repo is public; never commit secrets.

## 4. Data contract (the interface between us)

Claude's export step writes these files to `web/data/`. Until real data exists, **build against mock files in `web/mock/` with exactly the same shapes**, and have the site fall back to `web/mock/` when `web/data/` is missing a file. Please create those mock files as part of your first PR.

All times are ISO 8601 UTC strings (`"2026-12-02T09:00:00Z"`). Probabilities are floats in [0, 1]. IDs are HLTV IDs (integers).

### `web/data/upcoming.json`: upcoming S-tier matches with predictions

```json
{
  "generated_at": "2026-12-01T15:00:00Z",
  "model_version": "logreg-2026-12-01",
  "matches": [
    {
      "match_id": 2401234,
      "start_time": "2026-12-02T09:00:00Z",
      "event": { "id": 8302, "name": "PGL Major Singapore 2026", "is_major": true },
      "stage": "Best of 3 (LAN) * Quarter-final",
      "best_of": 3,
      "lan": true,
      "team1": { "id": 7020, "name": "Spirit", "hltv_rank": 4, "vrs_rank": 2, "elo": 1712,
                 "players": [ { "id": 21167, "nick": "donk", "skill": 1.31, "maps": 80 } ] },
      "team2": { "id": 4494, "name": "MOUZ",   "hltv_rank": 2, "vrs_rank": 3, "elo": 1698,
                 "players": [ { "id": 18850, "nick": "Jimpphat", "skill": 1.12, "maps": 80 } ] },
      "p_team1": 0.56,
      "factors": [
        { "label": "Elo difference", "value": "+14", "favors": "team1", "weight": 0.08 },
        { "label": "Head-to-head (last 12 months)", "value": "3-1", "favors": "team1", "weight": 0.05 },
        { "label": "Recent form (last 10 maps)", "value": "6-4 vs 8-2", "favors": "team2", "weight": -0.03 }
      ],
      "maps": [
        { "map": "Mirage", "p_played": 0.82, "p_team1": 0.61 },
        { "map": "Nuke",   "p_played": 0.64, "p_team1": 0.44 },
        { "map": "Anubis", "p_played": 0.05, "p_team1": 0.52 }
      ],
      "hltv_url": "https://www.hltv.org/matches/2401234/x"
    }
  ]
}
```

`players` is the forecast lineup sorted by long-term `skill` (opponent-adjusted raw kill/death form, 1.00 = neutral; `maps` = how many maps it is based on). Highlight the first one as the team's star. It can be empty if HLTV has not announced lineups yet.

`maps` is the predicted veto: every map in the active pool, sorted by `p_played` (the chance it is picked or left as the decider), with team1's chance of winning that map. It can be empty when there is not enough veto history. Show it on the match card, e.g. "Likely maps: Mirage 82% (Spirit 61%) · Nuke 64% (MOUZ 56%)".

`factors` is ordered by importance and can be empty. `favors` is `"team1"`, `"team2"` or `"neutral"`. `weight` is the signed contribution towards team1 (for a bar chart); treat it as optional.

### `web/data/history.json`: every past prediction and its outcome

```json
{
  "generated_at": "2026-12-01T15:00:00Z",
  "matches": [
    {
      "match_id": 2383844,
      "start_time": "2025-08-03T15:00:00Z",
      "event": { "id": 8038, "name": "IEM Cologne 2025", "is_major": false },
      "best_of": 5,
      "team1": { "id": 7020, "name": "Spirit" },
      "team2": { "id": 4494, "name": "MOUZ" },
      "p_team1": 0.48,
      "winner": "team1",
      "score": "3-0",
      "correct": false,
      "source": "backtest"
    }
  ]
}
```

`source` is `"backtest"` (model evaluated on historical test data) or `"live"` (prediction published before the match). The site should let people filter by this, because live accuracy is the honest number.

### `web/data/metrics.json`: model performance

```json
{
  "generated_at": "2026-12-01T15:00:00Z",
  "model_version": "logreg-2026-12-01",
  "test_period": { "from": "2025-07-01", "to": "2026-11-30" },
  "models": [
    { "name": "Higher HLTV rank wins", "kind": "baseline", "n": 812, "accuracy": 0.641, "log_loss": null, "brier": null },
    { "name": "Elo",                   "kind": "baseline", "n": 812, "accuracy": 0.652, "log_loss": 0.633, "brier": 0.221 },
    { "name": "Logistic regression",   "kind": "model",    "n": 812, "accuracy": 0.671, "log_loss": 0.611, "brier": 0.212 }
  ],
  "calibration": [ { "bin_low": 0.5, "bin_high": 0.6, "predicted": 0.55, "actual": 0.57, "n": 220 } ],
  "live": { "n": 41, "accuracy": 0.66, "log_loss": 0.62 },
  "accuracy_by_month": [ { "month": "2026-10", "n": 64, "accuracy": 0.69 } ],
  "veto": { "n": 300, "bo1_map_hit_rate": 0.41, "bo3_map_hit_rate": 0.66, "bo5_map_hit_rate": null,
            "random_bo1": 0.143, "random_bo3": 0.429, "random_bo5": 0.714 }
}
```

`veto` measures the map prediction: for a best-of-n, the share of the n most likely maps that really were in the series, against random guessing. `live` and `veto` can be `null`. Show it on the Model page.

### `web/data/teams.json`: current team ratings

```json
{
  "generated_at": "2026-12-01T15:00:00Z",
  "teams": [
    { "id": 9565, "name": "Vitality", "elo": 1802, "hltv_rank": 1, "maps_played_90d": 54, "map_winrate_90d": 0.72,
      "elo_history": [ { "date": "2026-11-01", "elo": 1790 } ],
      "players": [ { "id": 11893, "nick": "ZywOo", "skill": 1.29, "maps": 80 } ] }
  ]
}
```

### `web/data/eda/*.json`: analysis charts (added over time)

Each file is one chart:

```json
{ "id": "rank-gap-vs-winrate", "title": "...", "description": "...", "chart": "bar|line|scatter|heatmap",
  "x": { "label": "...", "field": "rank_gap" }, "y": { "label": "...", "field": "win_rate", "format": "percent" },
  "series": [ { "name": "...", "points": [ { "rank_gap": 1, "win_rate": 0.55, "n": 120 } ] } ] }
```

Please render these generically from `web/data/eda/index.json` (`{ "charts": ["rank-gap-vs-winrate", ...] }`) so Claude can add analysis without touching the site code.

## 5. Your tasks (Codex), in order

1. **Scaffold the site in `web/`.** Your choice of stack, but it must build to static files and stay simple to maintain. Suggested: Vite + React + TypeScript + a light chart library (Recharts or Chart.js), or Astro. Add the mock JSON files in `web/mock/`.
2. **Pages:**
   - **Upcoming matches** (home): match cards grouped by event and day, both teams, win probability bar, best-of, LAN, start time in the viewer's local time zone, top 3 factors, link to HLTV.
   - **Track record**: overall and live accuracy, accuracy by month, calibration chart, table of past predictions with filters (event, team, live/backtest, correct/incorrect).
   - **Model**: baselines vs. model table from `metrics.json`, plus a short "how it works" section (Claude will supply the text in `web/content/methodology.md`; render Markdown).
   - **Teams**: Elo leaderboard and Elo history chart per team.
   - **Analysis**: renders every chart listed in `web/data/eda/index.json`.
   - **About**: project purpose, data source credit to HLTV, author (David), GitHub link.
3. **`.github/workflows/pages.yml`**: on push to `main` that touches `web/**`, build `web/` and deploy to GitHub Pages. No scraping, no Python model runs in Actions.
4. **`.github/workflows/ci.yml`**: on pull requests, run `pip install -r requirements.txt && python -m pytest` and the site build.
5. **Polish**: responsive layout, dark mode, empty and loading states (e.g. "No S-tier matches scheduled in the next 7 days"), basic SEO/meta tags, English UI with an optional Chinese toggle.

## 6. Working conventions

- Branches: Codex uses `codex/<topic>`, Claude uses `claude/<topic>`. Never push directly to `main` (the Mac's scheduled data commits to `web/data/` are the only exception).
- One PR per coherent change, opened against `main`, with a short description and screenshots for UI changes. David merges.
- Commit messages in English, imperative mood ("Add upcoming matches page").
- If you think the data contract needs a change (a new field, a renamed key), propose it in a PR that edits section 4 of this file and the mock files together; keep changes additive where possible so the site never breaks on old data.
- Python code style (for reference only, you won't edit it): Python 3.11+, type hints, pytest.

## 7. Current status (2026-12-01)

- Scraper and SQLite schema are on `main` (`csmpa/scraper/`, `csmpa/db.py`), being tested on David's Mac.
- No real JSON exports yet. Build against `web/mock/`.
- 2026-12-01: added `maps` (predicted veto) to upcoming matches, `veto` to metrics, and `players` (lineup with skill) to upcoming teams and teams.json. All additive.
- 2026-12-01: first real export. `web/data/` now holds real JSON (including `web/data/eda/`), `web/content/methodology.md` exists, and `metrics.veto.random_bo5` was added (additive). The site now runs on real data; `web/mock/` stays for tests and as a fallback.

Current exports give each upcoming team a `lineup_source` of `reported`, `last_match` or `unknown`. The optional `forecast_snapshot` holds the frozen inputs. In metrics, `evaluation_kind=development_replay` marks the historical table. `prospective` scores the first eligible forecast of the frozen revision and includes the Elo and rank baselines when outcomes exist.
