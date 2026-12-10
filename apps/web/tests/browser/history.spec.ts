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
  await season.selectOption("2022");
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

test.describe("passing replay on touch screens", () => {
  test.use({ hasTouch: true, viewport: { width: 375, height: 812 } });

  test("loads a replay on demand and supports keyboard and touch week selection", async ({ page }) => {
    const requests: string[] = [];
    page.on("request", (request) => {
      const path = new URL(request.url()).pathname;
      if (path.includes("-passing-replay-")) requests.push(path);
    });
    await page.goto("/history/");
    await expect(page.getByRole("heading", { name: "2032 player leaders" })).toBeVisible();
    const season = page.getByRole("combobox", { name: "Detail season" });
    await season.selectOption("2022");
    const final = page.getByRole("table", { name: "2022 Passing yards leaders" });
    await expect(final).toBeVisible();
    expect(requests).toEqual([]);

    await page.getByText("Passing yards replay", { exact: true }).tap();
    const slider = page.getByRole("slider", { name: "Replay week" });
    await expect(slider).toHaveAttribute("aria-valuetext", "Week 1 of 18");
    expect(requests).toEqual([expect.stringMatching(/\/2022-passing-replay-[0-9a-f]{64}\.json$/)]);
    await expect(page.getByRole("table", { name: "2022 passing yards through Week 1" }).getByRole("row")).toHaveCount(11);
    await slider.press("ArrowRight");
    await expect(slider).toHaveValue("2");
    await expect(page.getByRole("table", { name: "2022 passing yards through Week 2" })).toBeVisible();

    const bounds = await slider.boundingBox();
    expect(bounds).not.toBeNull();
    await slider.tap({ position: { x: bounds!.width - 4, y: bounds!.height / 2 } });
    await expect(slider).toHaveValue("18");
    const replay = page.getByRole("table", { name: "2022 passing yards through Week 18" });
    expect(await replay.getByRole("row").allTextContents()).toEqual(await final.getByRole("row").allTextContents());
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);

    await season.selectOption("2023");
    await expect(page.getByRole("heading", { name: "2023 player leaders" })).toBeVisible();
    await expect(slider).toHaveCount(0);
    expect(requests).toHaveLength(1);
  });
});

test("plays, pauses, and stops at the final week with reduced motion", async ({ page }) => {
  const start = new Date("2026-11-28T12:00:00Z");
  await page.clock.install({ time: start });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/history/");
  await page.getByText("Passing yards replay", { exact: true }).click();
  const play = page.getByRole("button", { name: "Play", exact: true });
  const pause = page.getByRole("button", { name: "Pause", exact: true });
  const slider = page.getByRole("slider", { name: "Replay week" });
  await expect(slider).toHaveValue("1");
  await expect(page.locator(".replay-yardage > span").first()).toHaveCSS("transition-duration", "0s");
  await page.clock.pauseAt(new Date(start.getTime() + 60_000));

  await play.click();
  await expect(pause).toBeVisible();
  await page.clock.runFor(1000);
  await expect(slider).toHaveValue("2");
  await pause.click();
  await page.clock.runFor(2000);
  await expect(slider).toHaveValue("2");

  await slider.press("End");
  await slider.press("ArrowLeft");
  await expect(slider).toHaveValue("17");
  await play.click();
  await page.clock.runFor(1000);
  await expect(slider).toHaveValue("18");
  await expect(play).toBeVisible();
  await play.click();
  await expect(slider).toHaveValue("1");
});

test("keeps the season leaderboard usable when the replay fails and retries the replay", async ({ page }) => {
  await page.route("**/data/v1/history/2032-passing-replay-*.json", (route) => route.fulfill({ status: 503 }), { times: 1 });
  await page.goto("/history/");
  await page.getByText("Passing yards replay", { exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Could not load 2032 passing replay.");
  await expect(page.getByRole("table", { name: "2032 Passing yards leaders" }).getByRole("row")).toHaveCount(11);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("table", { name: "2032 passing yards through Week 1" })).toBeVisible();
});
