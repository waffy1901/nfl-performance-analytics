import { expect, test } from "@playwright/test";

test.beforeEach(async ({ baseURL, context }) => {
  await context.route((url) => url.origin !== baseURL, (route) => route.abort());
});

test("loads only the selected archive season and compares teams at a narrow viewport", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/data/v1/history")) requests.push(path);
  });
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");
  await expect(page.getByRole("combobox", { name: "Season" })).toBeVisible();
  expect(requests).toEqual([]);
  await page.getByRole("link", { name: "Historical stats" }).click();
  await expect(page.getByRole("heading", { name: "2032 player leaders" })).toBeVisible();
  expect(requests).toEqual(["/data/v1/history.json", expect.stringMatching(/\/history\/2032-/)]);

  const season = page.getByRole("combobox", { name: "Detail season" });
  await season.focus();
  await page.keyboard.type("2022");
  await expect(season).toHaveValue("2022");
  await expect(page.getByRole("heading", { name: "2022 offense" })).toBeVisible();
  expect(requests).toHaveLength(3);
  expect(requests[2]).toMatch(/\/history\/2022-/);
  await expect(page.getByRole("table", { name: "Franchise records by season" }).getByRole("row")).toHaveCount(12);

  const falcons = page.getByRole("article").filter({ has: page.getByRole("heading", { name: "Atlanta Falcons" }) });
  await falcons.getByText("Week-by-week offense").click();
  const first = falcons.getByRole("row", { name: /^1 NO/ });
  await expect(first).toContainText("Unavailable");
  await expect(first).toContainText("0 of 2");
  await page.getByRole("combobox", { name: "Second team" }).selectOption("CHI");
  await expect(page.getByRole("heading", { name: "Chicago Bears" })).toBeVisible();
  await page.getByRole("combobox", { name: "Leaderboard" }).selectOption("rushing_yards");
  await expect(page.getByRole("table", { name: "2022 Rushing yards leaders" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
});

test("keeps franchise records available when season details fail and retries the file", async ({ page }) => {
  await page.route("**/data/v1/history/2032-*.json", (route) => route.fulfill({ status: 503 }), { times: 1 });
  await page.goto("/history/");
  await expect(page.getByRole("status")).toHaveText("Could not load 2032 statistics.");
  await expect(page.getByRole("table", { name: "Franchise records by season" })).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { name: "2032 player leaders" })).toBeVisible();
});
