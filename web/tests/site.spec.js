import { test, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";
const fixture = async (name) =>
  JSON.parse(
    await readFile(
      new URL("../mock/" + name + ".json", import.meta.url),
      "utf8",
    ),
  );
test.beforeEach(async ({ page }) => {
  // Real exports can be added to the repository without changing fixture tests.
  await page.route("**/CSMPA/data/**", (route) =>
    route.fulfill({ status: 404 }),
  );
});
test("home shows local time, match links and summary probabilities", async ({
  page,
}) => {
  await page.goto("./");
  await expect(
    page.getByRole("heading", { name: "Schedule", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".match")).toHaveCount(3);
  await expect(page.locator(".day")).toHaveCount(2);
  await expect(page.getByRole("heading", { name: "Singapore Major 2026" })).toBeVisible();
  await expect(page.locator(".event-banner")).not.toContainText("Spirit");
  await expect(page.locator(".fixture:visible")).toHaveCount(3);
  await expect(page.locator(".fixture:visible time").first()).toHaveText("4:00 AM");
  await expect(page.getByRole("link", { name: /View details for/ })).toHaveCount(3);
  await expect(page.getByText("Prediction factors", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Player lineups", { exact: true })).toHaveCount(0);
  await expect(page.locator("#feed-status")).toContainText("Sample data");
  await expect(page.locator(".fixture:visible .prob").first()).toContainText("56%");
});
test("today includes results and next matches on the local date, with equal detail links", async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-12-03T20:00:00Z"));
  const feed = await fixture("upcoming");
  const [first, second, third] = feed.matches;
  first.start_time = "2026-12-04T00:00:00Z"; // still December 3 in New York
  feed.matches = [first, { ...third, start_time: "2026-12-04T13:00:00Z" }];
  feed.schedule = [
    { ...second, match_id: 5000, start_time: "2026-12-03T12:00:00Z", status: "finished", winner: "team2", score: "1-2", p_team1: null },
    { ...second, match_id: 5001, start_time: "2026-12-03T19:30:00Z", status: "live", p_team1: null },
  ];
  await page.route("**/data/upcoming.json", route => route.fulfill({ json: feed }));
  await page.goto("./");
  await expect(page.getByRole("heading", { name: "Match schedule" })).toBeVisible();
  await expect(page.locator(".fixture:visible")).toHaveCount(4);
  await expect(page.locator(".event-banner")).toContainText("1 match on a later date");
  await expect(page.locator(".day").first().getByRole("heading", { level: 3 })).toContainText("Today");
  await expect(page.locator(".fixture:visible").first()).toContainText("1 – 2");
  await expect(page.locator(".fixture:visible").nth(1)).toContainText("In progress");
  await expect(page.locator(".fixture:visible").nth(2)).toContainText("7:00 PM");

  const date = page.getByRole("combobox", { name: "Filter schedule by day" });
  await expect(date).toHaveValue("");
  await page.getByRole("link", { name: "View today’s matches" }).click();
  await expect(page.getByRole("heading", { name: "Today’s matches" })).toBeVisible();
  await expect(page.locator(".fixture:visible")).toHaveCount(3);
  await page.locator(".fixture:visible a").first().click();
  await expect(page).toHaveURL(/view=match&id=5000/);
  await expect(page.locator(".detail-result")).toContainText("1-2");
});

test("an active event remains featured on a day with no matches", async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-12-08T17:00:00Z"));
  await page.route("**/data/upcoming.json", route => route.fulfill({
    json: { generated_at: "2026-12-08T16:00:00Z", matches: [], schedule: [], events: [
      { id: 8302, name: "PGL Major Singapore 2026", is_major: true, start_date: "2026-12-02", end_date: "2026-12-13" },
    ] },
  }));
  await page.goto("./?lang=zh-CN");
  await expect(page.getByRole("heading", { name: "2026 新加坡 Major" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "今日比赛" })).toBeVisible();
  await expect(page.locator(".fixture:visible")).toHaveCount(0);
});

test("history filters compose and chart data is accessible", async ({
  page,
}) => {
  await page.goto("?view=record");
  await page
    .getByRole("combobox", { name: "Source", exact: true })
    .selectOption("live");
  await page
    .getByRole("combobox", { name: "Outcome", exact: true })
    .selectOption("false");
  await expect(page.locator("#results tbody tr")).toHaveCount(4);
  await page
    .getByRole("combobox", { name: "Event", exact: true })
    .selectOption("8038");
  await expect(
    page.getByText("No predictions match these filters."),
  ).toBeVisible();
  await page.locator("#calibration summary").click();
  await expect(page.locator("#calibration table")).toBeVisible();
});
test("real and mock feeds can coexist and an empty real export is authoritative", async ({
  page,
}) => {
  await page.route("**/data/upcoming.json", (route) =>
    route.fulfill({
      json: {
        generated_at: "2026-12-01T15:00:00Z",
        model_version: "production",
        matches: [],
      },
    }),
  );
  await page.goto("./");
  await expect(
    page.getByText("No upcoming S-tier matches are scheduled."),
  ).toBeVisible();
  await expect(page.locator(".sample")).toHaveCount(0);
  const metrics = await fixture("metrics");
  metrics.live = { n: 10, accuracy: 0.9, log_loss: 0.44 };
  await page.route("**/data/metrics.json", (route) =>
    route.fulfill({ json: metrics }),
  );
  await page.goto("?view=record");
  await expect(page.locator(".stat").last()).toContainText("90%");
  await expect(page.locator("#feed-status")).toContainText("Sample data");
});
test("malformed or failing real exports show a retry state", async ({
  page,
}) => {
  await page.route("**/data/upcoming.json", (route) =>
    route.fulfill({ status: 503 }),
  );
  await page.goto("./");
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
  await expect(page.locator(".match")).toHaveCount(0);
});
test("teams, methodology and about work on a narrow screen", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("./");
  await page.getByRole("button", { name: "Toggle navigation" }).click();
  await page.getByRole("button", { name: /mode/ }).click();
  const theme = await page.locator("html").getAttribute("data-theme");
  await page.getByRole("link", { name: "Team rankings" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
  await page
    .getByRole("combobox", { name: "Team", exact: true })
    .selectOption("7020");
  await expect(page.locator("#elo svg").first()).toHaveAttribute(
    "aria-label",
    "Spirit Elo history",
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.route("**/content/methodology.md", (r) =>
    r.fulfill({
      contentType: "text/markdown",
      body: "### Model notes\n\nA **time-based** split.",
    }),
  );
  await page.goto("?view=model");
  await expect(
    page.getByRole("heading", { name: "Model notes" }),
  ).toBeVisible();
  await expect(page.locator(".prose strong")).toHaveText("time-based");
  await page.goto("?view=about");
  await expect(
    page.getByRole("link", { name: "HLTV", exact: true }),
  ).toBeVisible();
});
for (const chart of ["bar", "line", "scatter", "heatmap"]) {
  test(
    "analysis discovers " + chart + " charts from the index",
    async ({ page }) => {
      await page.route("**/data/eda/index.json", (r) =>
        r.fulfill({ json: { charts: ["new-chart"] } }),
      );
      const spec = {
        id: "new-chart",
        title: "New chart",
        description: "Example",
        chart,
        x: { field: "rank", label: "Rank" },
        y: { field: "rate", label: "Rate", format: "percent" },
        series: [
          {
            name: "A",
            points: [
              { rank: 1, rate: 0.6, n: 4 },
              { rank: 2, rate: 0.7, n: 6 },
            ],
          },
          { name: "B", points: [{ rank: 1, rate: 0.7, n: 3 }] },
        ],
      };
      await page.route("**/data/eda/new-chart.json", (r) =>
        r.fulfill({ json: spec }),
      );
      await page.goto("?view=analysis");
      await expect(
        page.getByRole("heading", { name: "New chart" }),
      ).toBeVisible();
      await expect(page.locator(".plot svg").last()).toBeVisible();
      await expect(page.locator(".sample")).toHaveCount(0);
    },
  );
}

test("schedule filter opens a fixture's own detail page", async ({ page }) => {
  await page.goto("./");
  const filter = page.getByRole("combobox", { name: "Filter schedule by day" });
  await filter.selectOption({ index: 2 });
  await expect(page.locator(".day:visible")).toHaveCount(1);
  await expect(page.locator(".fixture:visible")).toHaveCount(1);
  await page.getByRole("link", { name: "View details for G2 vs FaZe" }).click();
  await expect(page).toHaveURL(/view=match&id=2401236/);
  await expect(page.getByRole("heading", { name: "G2 vs FaZe" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Map forecast" })).toBeVisible();
  await page.getByRole("link", { name: "Back to schedule" }).click();
  await expect(page.getByRole("heading", { name: "Schedule", exact: true })).toBeVisible();
  await expect(page.locator(".day:visible")).toHaveCount(2);
  await expect(page.locator(".fixture:visible")).toHaveCount(3);
});

test("a direct match link opens archived odds and final score when the match is over", async ({ page }) => {
  await page.goto("?view=match&id=2383844");
  await expect(page.getByRole("heading", { name: "Spirit vs MOUZ" })).toBeVisible();
  await expect(page.locator(".score-row.team2")).toContainText("MOUZ2");
  await expect(page.locator(".detail-result")).toContainText("1-2");
  await expect(page.locator(".detail-result")).toContainText("MOUZ won");
  await expect(page.locator(".detail-summary .prob")).toContainText("54%");
  await expect(page.getByRole("link", { name: "Match on HLTV" })).toHaveAttribute(
    "href", "https://www.hltv.org/matches/2383844/x",
  );
  await page.goto("?view=match&id=1111111");
  await expect(page.getByText("This match is unavailable in the current schedule and track record.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Back to schedule" })).toBeVisible();
});

test("history pagination resets when the filters change", async ({ page }) => {
  await page.goto("?view=record");
  await expect(page.locator("#results tbody tr")).toHaveCount(12);
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.locator(".paging")).toContainText("13–24 of 36");
  await page
    .getByRole("combobox", { name: "Source", exact: true })
    .selectOption("live");
  await expect(page.locator("#results tbody tr")).toHaveCount(12);
  await expect(page.locator(".paging")).toHaveCount(0);
});
test("leaderboard team opens its corresponding rating history", async ({
  page,
}) => {
  await page.goto("?view=teams");
  await page.getByRole("button", { name: "MOUZ", exact: true }).click();
  await expect(
    page.getByRole("combobox", { name: "Team", exact: true }),
  ).toHaveValue("4494");
  await expect(page.locator("#elo svg").first()).toHaveAttribute(
    "aria-label",
    "MOUZ Elo history",
  );
});

test("phone schedule and results remain readable without a side scroll", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("./");
  await expect(page.locator(".event-banner")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.getByRole("link", { name: "View details for Spirit vs MOUZ" }).click();
  await expect(page.locator("#prediction-factors li").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Spirit vs MOUZ" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  const jump = page.getByRole("navigation", { name: "Match sections" });
  await jump.getByRole("link", { name: "Player lineups" }).click();
  await expect(page).toHaveURL(/#player-lineups$/);
  await expect(page.getByRole("figure", { name: "Player form comparison" })).toBeInViewport();
  await page.reload();
  await expect(page.locator("#player-lineups h2")).toBeInViewport();
  await page.goto("?view=record");
  const first = page.locator("#results tbody tr").first();
  await expect(first).toHaveCSS("display", "grid");
  await expect(first.getByText("Prediction", { exact: true })).toBeVisible();
  expect(
    await page
      .locator("#results .scroll")
      .evaluate((el) => el.scrollWidth <= el.clientWidth),
  ).toBe(true);
});

test("Elo comparison uses a shared timeline and responds to resizing", async ({
  page,
}) => {
  await page.goto("?view=teams");
  const compare = page.getByRole("combobox", { name: "Compare with" });
  await compare.selectOption("7020");
  const elo = page.locator("#elo");
  await expect(
    elo
      .getByRole("img", { name: /Vitality and Spirit Elo history/ })
      .or(elo.locator('[aria-label="Vitality and Spirit Elo history"]'))
      .first(),
  ).toBeVisible();
  await elo.locator("summary").click();
  await expect(elo.locator("tbody")).toContainText("Spirit");
  await expect(elo.locator("tbody")).toContainText("Vitality");
  const chart = elo.locator("svg[viewBox]").last();
  const desktop = await chart.getAttribute("width");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(chart).not.toHaveAttribute("width", desktop);
  await expect(elo.locator("details")).toHaveAttribute("open", "");
  await page
    .getByRole("combobox", { name: "Team", exact: true })
    .selectOption("7020");
  await expect(compare).toHaveValue("");
});

test("CSMPA handoff fields render map odds, stars, live and veto scores", async ({
  page,
}) => {
  await page.goto("./");
  await expect(page).toHaveTitle(/CSMPA/);
  await page.getByRole("link", { name: "View details for Spirit vs MOUZ" }).click();
  const chart = page.getByRole("figure", { name: "Map win odds" });
  const nukeOdds = chart.getByRole("listitem").filter({ hasText: "Nuke" });
  await expect(nukeOdds).toContainText("Spirit 44%");
  await expect(nukeOdds).toContainText("MOUZ 56%");
  const form = page.getByRole("figure", { name: "Player form comparison" });
  await expect(form.getByRole("listitem").first()).toContainText("donk · Spirit");
  await page.getByText("Map probabilities table", { exact: true }).click();
  const maps = page.getByRole("table", { name: "Map forecast" });
  const nuke = maps.getByRole("row").filter({ hasText: "Nuke" });
  await expect(nuke.getByRole("cell", { name: "64%", exact: true })).toBeVisible();
  await expect(nuke.getByRole("cell", { name: "44%", exact: true })).toBeVisible();
  await expect(nuke.getByRole("cell", { name: "Leads 56%" })).toBeVisible();
  await expect(maps.getByRole("row").filter({ hasText: "Train" }).getByText("Leads")).toHaveCount(0);

  const lineup = page.getByRole("table", { name: "Spirit lineup" });
  const donk = lineup.getByRole("row").filter({ hasText: "donk" });
  await expect(donk.getByRole("rowheader", { name: "donk Star" })).toBeVisible();
  await expect(donk.getByRole("cell", { name: "1.31" })).toBeVisible();
  await expect(donk.getByRole("cell", { name: "80" })).toBeVisible();

  const ratings = page.getByRole("table", { name: "Pre-match team ratings" });
  await expect(ratings.getByRole("row").filter({ hasText: "Elo" }).locator(".team1")).toHaveText("Leads 1712");
  await expect(ratings.getByRole("row").filter({ hasText: "HLTV rank" }).locator(".team2")).toHaveText("Leads 2");
  await expect(page.locator("#prediction-factors li")).toHaveCount(3);
  await page.goto("?view=model");
  await expect(
    page.getByRole("table", { name: "Map veto accuracy by format" }),
  ).toContainText("42.9%");
  await expect(
    page.getByRole("table", { name: "Live prediction metrics" }),
  ).toBeVisible();
  await page.goto("?view=teams");
  await expect(page.locator("#team-lineups .roster")).toContainText("ZywOo");
});
test("legacy exports can omit maps, players and veto metrics", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2026-12-02T06:00:00Z"));
  const upcoming = await fixture("upcoming");
  for (const m of upcoming.matches) {
    delete m.maps;
    delete m.team1.players;
    delete m.team2.players;
  }
  await page.route("**/data/upcoming.json", (r) =>
    r.fulfill({ json: upcoming }),
  );
  await page.goto("./");
  await page.getByRole("link", { name: "View details for Spirit vs MOUZ" }).click();
  await expect(
    page.getByText("Not enough veto history for a forecast."),
  ).toBeVisible();
  const metrics = await fixture("metrics");
  metrics.veto = null;
  metrics.live = null;
  await page.route("**/data/metrics.json", (r) => r.fulfill({ json: metrics }));
  await page.goto("?view=model");
  await expect(
    page.getByText("Map veto evaluation is not available yet."),
  ).toBeVisible();
  await expect(page.getByText("No graded live predictions yet.")).toBeVisible();
});

test("long event and team names fit narrow phone filters", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 720 });
  for (const [view, selector] of [
    ["record", ".filters select"],
    ["teams", ".team-controls select"],
  ]) {
    await page.goto("?view=" + view);
    const selects = page.locator(selector);
    await expect(selects.first()).toBeVisible();
    await selects.evaluateAll((controls) =>
      controls.forEach((control) =>
        control.add(
          new Option(
            "International championship with a long tournament name",
            "long-name",
          ),
        ),
      ),
    );
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(320);
  }
});

test("the frozen cohort and the development benchmark are independently labeled", async ({ page }) => {
  const data = await fixture("metrics");
  data.evaluation_kind = "development_replay";
  data.prospective = { revision: "ensemble-kd-v1", from: "2026-12-03", n: 0 };
  await page.route("**/data/metrics.json", (route) => route.fulfill({ json: data }));
  await page.goto("?view=model&lang=zh-CN");
  await expect(page.getByRole("heading", { name: "独立赛前评估" })).toBeVisible();
  await expect(page.getByText("等待本版模型的首场赛前预测结算。")).toBeVisible();
  await expect(page.getByRole("heading", { name: "历史开发回测" })).toBeVisible();
  data.prospective = { ...data.prospective, n: 1,
    model: { n: 1, accuracy: 1, log_loss: 0.4 },
    elo: { n: 1, accuracy: 1, log_loss: 0.5 }, rank: { n: 1, accuracy: 0, log_loss: null } };
  await page.reload();
  await expect(page.getByRole("table", { name: "独立赛前评估" }).locator("tbody tr")).toHaveCount(3);
});

test("the Model page compares both VRS trial scores on the same matches", async ({ page }) => {
  const data = await fixture("metrics");
  data.vrs_trial = {
    revision: "ensemble-kd-vrs90-v1", n: 5, vrs_covered: 4,
    current: { n: 5, accuracy: 0.6, log_loss: 0.65, brier: 0.22 },
    candidate: { n: 5, accuracy: 0.6, log_loss: 0.62, brier: 0.21 },
  };
  await page.route("**/data/metrics.json", route => route.fulfill({ json: data }));
  await page.goto("?view=model&lang=zh-CN");
  const trial = page.getByRole("table", { name: "VRS 赛前并行验证" });
  await expect(trial.getByRole("row").filter({ hasText: "当前发布模型" })).toContainText("0.650");
  await expect(trial.getByRole("row").filter({ hasText: "VRS 候选模型" })).toContainText("0.620");
  await expect(page.getByText("共 5 场配对预测，其中 4 场具备可用的双方 VRS 排名。")).toBeVisible();
});

test("the current BO3 / BO5 model displays the historical result and a separate live cohort", async ({ page }) => {
  const artifact = JSON.parse(await readFile(new URL("../../csmpa/model/artifacts/bo35-committee-v1.json", import.meta.url), "utf8"));
  const data = await fixture("metrics");
  data.current_model = { revision: artifact.revision, replay: artifact.replay };
  data.prospective = { revision: artifact.revision, from: "2026-12-04", n: 0 };
  await page.route("**/data/metrics.json", route => route.fulfill({ json: data }));
  await page.goto("?view=model&lang=zh-CN");
  const comparison = page.getByRole("table", { name: "BO3／BO5 历史回测对比" });
  await expect(comparison.getByRole("row").filter({ hasText: "五模型加权组合" })).toContainText("69.63%");
  await expect(page.getByText("分赛制猜中场次 · BO3 382/554 · BO5 17/19")).toBeVisible();
  await expect(page.getByText("等待本版模型的首场赛前预测结算。")).toBeVisible();
});

test("Singapore Major stages use localized labels and distinct event filters", async ({ page }) => {
  const history = await fixture("history");
  const sample = history.matches[0];
  const major = { id: 8302, name: "PGL Major Singapore 2026", is_major: true };
  const stage1 = { ...major, id: 9303, name: major.name + " Stage 1" };
  const stage2 = { ...major, id: 9304, name: major.name + " Stage 2" };
  history.matches = [
    { ...sample, match_id: 2400762, event: major, start_time: "2026-12-02T04:00:00Z" },
    { ...sample, match_id: 2400756, event: major, start_time: "2026-12-02T04:00:00Z" },
    { ...sample, match_id: 2400755, event: stage2, start_time: "2026-12-01T13:00:00Z" },
    { ...sample, match_id: 2400738, event: stage1, start_time: "2026-11-27T06:00:00Z" },
    { ...sample, match_id: 2400789, event: major, start_time: "2026-12-10T04:00:00Z" },
  ];
  await page.route("**/data/history.json", route => route.fulfill({ json: history }));
  await page.goto("?view=record&lang=zh-CN");
  const rows = page.locator("#results tbody tr");
  await expect(rows.filter({ hasText: "2026 PGL 新加坡 Major · 第一阶段" })).toHaveCount(1);
  await expect(rows.filter({ hasText: "2026 PGL 新加坡 Major · 第二阶段" })).toHaveCount(1);
  const event = page.getByRole("combobox", { name: "赛事", exact: true });
  await event.selectOption({ label: "2026 PGL 新加坡 Major · 第三阶段" });
  await expect(rows).toHaveCount(2);
  await expect(rows.first()).toContainText("2026 PGL 新加坡 Major · 第三阶段");
  await rows.first().getByRole("link").click();
  await expect(page.locator(".match-detail-head p")).toHaveText("2026 PGL 新加坡 Major · 第三阶段");
  await page.goto("?view=record&lang=en");
  await expect(rows.filter({ hasText: "PGL Major Singapore 2026 · Stage 3" })).toHaveCount(2);
  await expect(rows.filter({ hasText: "PGL Major Singapore 2026 · Playoffs" })).toHaveCount(1);
});
