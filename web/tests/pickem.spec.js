import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { chanceOfFive, collectOutcomes } from "../pickem/score.js";
import { forecast, allocate } from "../pickem/swiss.js";
const stage = JSON.parse(
  readFileSync(new URL("../pickem/stage.json", import.meta.url)),
);

test("Swiss record totals and slot allocation conserve the sixteen-team field", () => {
  const board = forecast(stage, 2500);
  for (const [slot, count] of [
    ["unbeaten", 2],
    ["advance", 6],
    ["winless", 2],
    ["qualify", 8],
  ]) {
    expect(board.teams.reduce((n, t) => n + t[slot], 0)).toBeCloseTo(count, 8);
    if (slot !== "qualify")
      expect(board.teams.filter((t) => t.pick === slot)).toHaveLength(count);
  }
  expect(board.passChance).toBeGreaterThan(0);
  expect(board.passChance).toBeLessThan(1);
  expect(() => forecast({ ...stage, asOf: stage.firstMatch }, 1)).toThrow();
});
test("global slot allocation handles a team that is valuable in two slots", () => {
  const teams = [
    { unbeaten: 0.4, advance: 0.58, winless: 0 },
    { unbeaten: 0.39, advance: 0.1, winless: 0 },
    { unbeaten: 0.38, advance: 0.1, winless: 0 },
    ...Array.from({ length: 5 }, () => ({
      unbeaten: 0.04,
      advance: 0.55,
      winless: 0.02,
    })),
    ...Array.from({ length: 8 }, () => ({
      unbeaten: 0.01,
      advance: 0.1,
      winless: 0.25,
    })),
  ];
  const picks = allocate(teams);
  expect(picks.find((p) => p.index === 0).slot).toBe("advance");
  expect(new Set(picks.map((p) => p.index)).size).toBe(10);
});
test("scores a five-hit threshold against complete simulated outcomes", () => {
  const picks = [
    { index: 0, slot: "unbeaten" },
    { index: 3, slot: "advance" },
    { index: 6, slot: "advance" },
    { index: 10, slot: "advance" },
    { index: 13, slot: "winless" },
    { index: 15, slot: "winless" },
  ];
  const stages = [4, 5, 6].map((hits) => {
    const outcome = Array(16).fill(null);
    for (const { index, slot } of picks.slice(0, hits)) outcome[index] = slot;
    return outcome;
  });
  let run = 0;
  const samples = collectOutcomes(stages.length, () => stages[run++]);
  expect(chanceOfFive(samples, picks)).toBe(2 / 3);
  expect(chanceOfFive(samples, [...picks].reverse())).toBe(2 / 3);
  expect(chanceOfFive(samples, picks.slice(0, 4))).toBe(0);
  const differentSlot = [
    ...picks.slice(0, 4),
    { index: 13, slot: "advance" },
    picks.at(-1),
  ];
  expect(chanceOfFive(samples, differentSlot)).toBe(1 / 3);
});

test("Major Pick’Em shows a frozen board, disjoint picks and sortable odds on phones", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("./");
  await page.getByRole("button", { name: "Toggle navigation" }).click();
  await page.getByRole("link", { name: "Major Pick’Em" }).click();
  await expect(page.getByRole("heading", { name: stage.event })).toBeVisible();
  await expect(page.locator(".pick-card li")).toHaveCount(10);
  await expect(page.locator("#pick-table tbody tr")).toHaveCount(16);
  await page.getByRole("combobox", { name: "Sort by" }).selectOption("seed");
  await expect(page.locator("#pick-table tbody tr").first()).toContainText(
    "MOUZ",
  );
  await expect(page.locator("#pick-table .selected-odds")).toHaveCount(10);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

test("slot picker saves a phone draft and restores the pre-stage recommendations", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("./?view=pickem");
  const first = page.locator('.team-slot[data-slot="0"]');
  const pass = page.locator(".pick-pass");
  await expect(first).toHaveAccessibleName(/Vitality/);
  const modelChance = await pass.innerText();
  await first.click();
  const picker = page.getByRole("dialog");
  await expect(picker.locator("[data-pick]")).toHaveCount(16);
  await picker.locator('[data-pick="5995"]').click();
  await expect(first).toHaveAccessibleName(/G2/);
  await expect(pass).toHaveText(/^\d+(\.\d+)?%$/);
  await expect(pass).not.toHaveText(modelChance);
  const customChance = await pass.innerText();
  await expect(page.locator(".pick-reference")).toHaveText(
    "Model picks: " + modelChance,
  );
  await expect(page.locator(".pick-save-status")).toHaveText(
    "Saved on this browser",
  );
  await page.reload();
  await expect(first).toHaveAccessibleName(/G2/);
  await expect(pass).toHaveText(customChance);
  await first.click();
  await picker.getByRole("button", { name: "Clear slot" }).click();
  await expect(page.locator(".pick-count")).toHaveText("9 / 10 picks");
  expect(parseFloat(await pass.innerText())).toBeLessThan(
    parseFloat(customChance),
  );
  await page.getByRole("button", { name: "Restore model picks" }).click();
  await expect(first).toHaveAccessibleName(/Vitality/);
  await expect(pass).toHaveText(modelChance);
});

test("the phone team sheet follows a drag, returns after a short pull, and dismisses on a full pull", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("./?view=pickem");
  const edit = page.getByRole("button", { name: "Edit picks", exact: true });
  const sheet = page.getByRole("dialog");
  const grip = sheet.locator(".picker-grip");
  await edit.click();
  await expect(sheet).toBeVisible();
  await expect(sheet).toHaveCSS("transform", "none");
  const settled = await sheet.boundingBox();
  const handle = await grip.boundingBox();
  const x = handle.x + handle.width / 2;
  const y = handle.y + handle.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x, y + 16, { steps: 3 });
  await expect.poll(async () => (await sheet.boundingBox()).y - settled.y).toBeCloseTo(16, 0);
  await page.mouse.up();
  await expect(sheet).toHaveCSS("transform", "none");

  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x, y + 145, { steps: 6 });
  await page.mouse.up();
  await expect(sheet).toBeHidden();
  await expect(edit).toBeFocused();
});

test("dragging a placed sticker swaps the picks and keeps both teams", async ({
  page,
}) => {
  await page.goto("./?view=pickem");
  const slots = page.locator(".team-slot");
  await expect(slots.nth(0)).toHaveAccessibleName(/Vitality/);
  await expect(slots.nth(1)).toHaveAccessibleName(/FURIA/);
  const pass = page.locator(".pick-pass");
  const modelChance = await pass.innerText();
  await page.locator('.pool-grid [data-team="9565"]').dragTo(slots.nth(1));
  await expect(slots.nth(1)).toHaveAccessibleName(/Vitality/);
  await expect(slots.nth(0)).toHaveAccessibleName(/FURIA/);
  await expect(page.locator(".pick-count")).toHaveText("10 / 10 picks");
  await expect(page.locator(".board-mode")).toHaveText("Model recommendations");
  await expect(pass).toHaveText(modelChance);
  await slots.nth(1).dragTo(page.locator('.team-slot[data-slot="8"]'));
  await expect(page.locator('.team-slot[data-slot="8"]')).toHaveAccessibleName(
    /Vitality/,
  );
  await expect(page.locator(".board-mode")).toHaveText("Your local draft");
  await expect(pass).not.toHaveText(modelChance);
});

test("a shared board restores identical odds and preserves the recipient’s draft until accepted", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: () => Promise.reject(new Error("Clipboard unavailable")) },
    });
  });
  await page.goto("./pickem/");
  const first = page.locator('.team-slot[data-slot="0"]');
  const pass = page.locator(".pick-pass");
  await first.click();
  await page.getByRole("button", { name: "Clear slot" }).click();
  await expect(page.locator(".pick-count")).toHaveText("9 / 10 picks");
  const sharedChance = await pass.innerText();
  await page.getByRole("button", { name: "Share picks" }).click();
  const linkField = page.getByRole("textbox", { name: "Pick’Em share link" });
  await expect(linkField).toBeVisible();
  const share = await linkField.inputValue();
  expect(share).toMatch(/\/pickem\/[^/]+\/#picks=1\.0\./);

  await page.getByRole("button", { name: "Restore model picks" }).click();
  await page.goto(share);
  await expect(page.locator(".share-preview")).toBeVisible();
  await expect(first).toHaveAccessibleName(/empty/);
  await expect(pass).toHaveText(sharedChance);
  await page.getByRole("button", { name: "Back to my picks" }).click();
  await expect(page.locator(".pick-count")).toHaveText("10 / 10 picks");
  await page.reload();
  await expect(page.locator(".pick-count")).toHaveText("10 / 10 picks");

  await page.goto(share);
  page.once("dialog", async dialog => dialog.accept());
  await page.getByRole("button", { name: "Use these picks" }).click();
  await page.reload();
  await expect(page.locator(".share-preview")).toBeHidden();
  await expect(page.locator(".pick-count")).toHaveText("9 / 10 picks");
  await expect(pass).toHaveText(sharedChance);
});

test("home entry opens the board and lets a keyboard user compare teams by slot", async ({
  page,
}) => {
  await page.goto("./");
  await page.getByRole("link", { name: /Open Pick’Em board/ }).click();
  const edit = page.getByRole("button", { name: "Edit picks", exact: true });
  await edit.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await dialog
    .getByRole("combobox", { name: "Prediction slot" })
    .selectOption("9");
  const odds = await dialog.locator("[data-pick] b").allTextContents();
  expect(odds).toHaveLength(16);
  const values = odds.map(parseFloat);
  expect(values).toEqual([...values].sort((a, b) => b - a));
  await page.keyboard.press("Escape");
  await expect(edit).toBeFocused();
  await page.getByRole("link", { name: "Compare teams", exact: true }).click();
  await expect(page.locator("#field")).toBeInViewport();
});

test("an exported partial draft restores the same slots and odds on a new host", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("./?view=pickem");
  const slots = page.locator(".team-slot");
  await slots.nth(0).click();
  await page.getByRole("dialog").locator('[data-pick="5995"]').click();
  await slots.nth(1).click();
  await page.getByRole("button", { name: "Clear slot" }).click();
  const expectedSlots = await slots.allTextContents();
  const expectedChance = await page.locator(".pick-pass").innerText();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Export draft" }).click(),
  ]);
  expect(download.suggestedFilename()).toBe("csmpa-pickem-draft.json");
  const file = await download.path();
  const draft = JSON.parse(await readFile(file, "utf8"));
  expect(draft).toMatchObject({ format: "csmpa-pickem", version: 1, event: stage.event, stage: stage.stage });
  expect(draft.picks).toHaveLength(10);
  expect(draft.picks.slice(0, 2)).toEqual([5995, null]);

  const movedSite = new URL(page.url());
  movedSite.hostname = "localhost";
  await page.goto(movedSite.href);
  await expect(slots.nth(0)).toHaveAccessibleName(/Vitality/);
  await expect(page.locator(".pick-count")).toHaveText("10 / 10 picks");
  const [chooser] = await Promise.all([
    page.waitForEvent("filechooser"),
    page.getByRole("button", { name: "Import draft" }).click(),
  ]);
  await chooser.setFiles(file);
  await expect(page.locator(".draft-status")).toHaveText("Draft imported and saved on this browser.");
  await expect(page.locator(".pick-count")).toHaveText("9 / 10 picks");
  await expect(slots).toHaveText(expectedSlots);
  await expect(page.locator(".pick-pass")).toHaveText(expectedChance);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.reload();
  await expect(slots).toHaveText(expectedSlots);
  await expect(page.locator(".pick-pass")).toHaveText(expectedChance);
});

test("import validates the stage and teams and confirms overwriting a custom draft", async ({ page }) => {
  await page.goto("./?view=pickem&lang=zh-CN");
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "导出草稿" }).click(),
  ]);
  const draft = JSON.parse(await readFile(await download.path(), "utf8"));
  const slots = page.locator(".team-slot");
  await slots.nth(0).click();
  await page.getByRole("button", { name: "清空槽位" }).click();
  const input = page.locator(".draft-file");
  const upload = (value) => input.setInputFiles({
    name: "draft.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(value)),
  });
  const status = page.locator(".draft-status");
  await upload({ ...draft, version: 99 });
  await expect(status).toHaveText("请选择 CSMPA 竞猜草稿文件。");
  await upload({ ...draft, stage: "Stage 1" });
  await expect(status).toHaveText("这份草稿属于其他赛事或阶段。");
  await upload({ ...draft, picks: [draft.picks[1], ...draft.picks.slice(1)] });
  await expect(status).toHaveText("草稿中的队伍无效、重复或槽位数量有误。");
  await expect(page.locator(".pick-count")).toHaveText("已选 9 / 10");

  const dismissed = page.waitForEvent("dialog").then(async (dialog) => {
    expect(dialog.message()).toBe("用这份草稿替换当前竞猜吗？");
    await dialog.dismiss();
  });
  await Promise.all([dismissed, upload(draft)]);
  await expect(page.locator(".pick-count")).toHaveText("已选 9 / 10");
  await Promise.all([
    page.waitForEvent("dialog").then((dialog) => dialog.accept()),
    upload(draft),
  ]);
  await expect(page.locator(".pick-count")).toHaveText("已选 10 / 10");
  await expect(status).toHaveText("草稿已导入并保存到此浏览器。");
});

test("a full matchup table is required and used in every Swiss round", () => {
  expect(stage.matrix.probabilities).toHaveLength(120);
  const alwaysLowerId = {
    ...stage.matrix,
    probabilities: stage.matrix.probabilities.map(([a, b]) => [a, b, 1]),
  };
  const board = forecast({ ...stage, matrix: alwaysLowerId }, 1);
  const strongest = board.teams.reduce((a, b) => a.id < b.id ? a : b);
  const weakest = board.teams.reduce((a, b) => a.id > b.id ? a : b);
  expect(strongest.opener).toBe(1);
  expect(strongest.unbeaten).toBe(1);
  expect(weakest.winless).toBe(1);
  const incomplete = { ...stage.matrix, probabilities: stage.matrix.probabilities.slice(1) };
  expect(() => forecast({ ...stage, matrix: incomplete }, 1)).toThrow(/Incomplete matchup matrix/);
  const falselyFrozen = { ...stage.matrix, mode: "frozen", generatedAt: stage.firstMatch };
  expect(() => forecast({ ...stage, matrix: falselyFrozen }, 1)).toThrow(/Invalid matrix dates/);
});

test("Singapore full-model replay is labeled and can switch back to the published archive", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto("?view=pickem&lang=zh-CN");
  await page.getByRole("link", { name: "试用完整模型回放" }).click();
  await expect(page).toHaveURL(/odds=matrix/);
  await expect(page.locator(".matrix-replay-note")).toContainText("阶段开赛后重建");
  await expect(page.locator("#pick-method")).toContainText("120 组 BO3");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.getByRole("link", { name: "查看原始赛前预测" }).click();
  await expect(page.locator(".matrix-replay-note")).toHaveCount(0);
  await expect(page.locator(".pick-pass")).toBeVisible();
});
