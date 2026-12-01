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
  await page.route("**/CSDA/data/**", (route) =>
    route.fulfill({ status: 404 }),
  );
});
test("home shows local time, mock provenance, groups and factors", async ({
  page,
}) => {
  await page.goto("./");
  await expect(
    page.getByRole("heading", { name: "Upcoming matches" }),
  ).toBeVisible();
  await expect(page.locator(".match")).toHaveCount(3);
  await expect(page.locator(".day")).toHaveCount(2);
  await expect(page.locator(".featured time")).toHaveText("4:00 AM");
  await expect(page.locator(".featured .factors li")).toHaveCount(3);
  await expect(page.locator("#feed-status")).toContainText("Sample data");
  await expect(page.locator(".featured .prob")).toContainText("56%");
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

test("schedule day selection and comparison preserve the featured match", async ({
  page,
}) => {
  await page.goto("./");
  const filter = page.getByRole("combobox", { name: "Filter schedule by day" });
  await filter.selectOption({ index: 2 });
  await expect(page.locator(".day:visible")).toHaveCount(1);
  await expect(page.locator(".fixture:visible")).toHaveCount(1);
  await page.getByText("Compare team ratings").click();
  await expect(
    page.getByRole("table", { name: "Pre-match team ratings" }),
  ).toContainText("1712");
  await filter.selectOption("");
  await expect(page.locator(".day:visible")).toHaveCount(2);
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
