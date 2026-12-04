import { expect, test } from "@playwright/test";

test("the sitemap points to bilingual match, event and Pick’Em pages with HTML content", async ({ page, request }) => {
  const sitemap = await request.get("./sitemap.xml");
  expect(sitemap.ok()).toBe(true);
  const xml = await sitemap.text();
  expect(xml).toContain("<loc>https://csmpa.cn/pickem/</loc>");
  expect(xml).toContain("<loc>https://csmpa.cn/zh/pickem/</loc>");
  const match = /<loc>https:\/\/csmpa\.cn\/(matches\/\d+\/)\s*<\/loc>/.exec(xml)[1];
  const event = /<loc>https:\/\/csmpa\.cn\/(events\/\d+\/)\s*<\/loc>/.exec(xml)[1];
  const english = await request.get(`./${match}`);
  const chinese = await request.get(`./zh/${match}`);
  expect(english.ok() && chinese.ok()).toBe(true);
  expect(await english.text()).toContain(`<link rel="alternate" hreflang="zh-CN" href="https://csmpa.cn/zh/${match}">`);
  expect(await chinese.text()).toMatch(/<h1>[^<]+ 对阵 [^<]+<\/h1>/);

  await page.goto(`./${event}`);
  await expect(page.getByRole("heading", { name: "Matches", exact: true })).toBeVisible();
  await page.goto(`./${match}`);
  await expect(page.locator("#main")).toHaveAttribute("data-view", "match");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/ vs /);
});
