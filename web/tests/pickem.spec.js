import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import { chanceOfFive, collectOutcomes } from "../pickem/score.js";
import { forecast, allocate } from "../pickem/swiss.js";
const stage = JSON.parse(
  readFileSync(new URL("../pickem/singapore-stage3.json", import.meta.url)),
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
