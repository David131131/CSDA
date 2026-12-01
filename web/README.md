# CSMPA website

Use Node 24. From `web/`, run `npm ci` and `npm run dev`. To preview the deployable files, run `npm run build` and `npm run preview`.

## Data

The app requests each file from `data/`. A 404 switches that file to its counterpart in `mock/` and the view displays a sample-data label. An empty real export is valid. Other errors surface on the page. Match times use the visitor's local timezone.

The build copies `data/`, `mock/` and `content/` into the static artifact. Add model notes at `content/methodology.md` and list new chart IDs in `data/eda/index.json`. The contract is in [the handoff](../docs/CODEX_HANDOFF.md).

## Tests and deployment

Run `npm run build`, `npx playwright install chromium` and `npm test`. Browser tests serve the artifact at `/CSMPA/` and exercise mock, live, mixed and failed exports.

Select **GitHub Actions** under the repository's **Settings → Pages → Build and deployment**. Merging website changes into `main` triggers the Pages workflow. Data updates take the same path.

## Major Pick’Em

The Stage 3 board uses a frozen pre-stage snapshot in `pickem/singapore-stage3.json`. The eight opening probabilities and team Elo values come from the linked CSMPA export. The first eight seeds follow the invited teams’ [Valve pre-event order](https://github.com/ValveSoftware/counter-strike_regional_standings/blob/main/live/2026/standings_global_2026_11_02.md). Each opener pairs seed 1–8 with its counterpart 9–16. Singapore Stage 3 uses BO3 throughout.

Vite computes the static board during the build. Later daily exports leave these pre-stage picks reproducible. The board targets expected correct slots and reports the five-hit rate on a separate set of simulated stages.
