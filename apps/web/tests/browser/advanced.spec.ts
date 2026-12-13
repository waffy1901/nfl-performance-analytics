import { expect, test } from "@playwright/test";
import type { HistorySeason } from "../../lib/history";

test.beforeEach(async ({ baseURL, context }) => {
  await context.route((url) => url.origin !== baseURL, (route) => route.abort());
});

test("carries the comparison into advanced stats and ranks both sides of the ball", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/data/v1/history")) requests.push(path);
  });
  await page.goto("/");
  await page.getByLabel("Season", { exact: true }).selectOption("2022");
  await page.getByLabel("Second team").selectOption("CHI");
  await page.getByRole("link", { name: "Compare ATL and CHI in advanced stats" }).click();
  const falcons = page.getByRole("article").filter({ hasText: "Atlanta Falcons" });
  await expect(falcons).toContainText("+0.032");
  await expect(falcons.getByRole("row", { name: /Offense/ })).toContainText("51.52%");
  await expect(falcons.getByRole("row", { name: /Defense/ })).toContainText("+0.544");
  await expect(page.getByLabel("Season", { exact: true })).toHaveValue("2022");
  await expect(page.getByLabel("Second team")).toHaveValue("CHI");
  const dots = page.locator(".scatter-dot");
  await expect(dots).toHaveCount(32);
  await expect(page.locator(".scatter-dot.series-second")).toHaveAttribute("aria-label", "Inspect Chicago Bears");
  await expect(page.locator(".plot-values")).toContainText("33 / 35");
  await page.getByLabel("Inspect team", { exact: true }).selectOption("CHI");
  await expect(page.locator(".plot-values")).toContainText("0.000");
  await page.getByRole("radio", { name: "Offense" }).press("ArrowRight");
  const defense = page.getByRole("table", { name: "2022 defense league rankings" });
  await expect(defense.getByRole("row")).toHaveCount(33);
  await expect(page.locator(".plot-values")).toContainText("+0.449");
  await defense.getByRole("button", { name: "Success allowed" }).click();
  await expect(defense.getByRole("columnheader", { name: "Success allowed" })).toHaveAttribute("aria-sort", "ascending");
  const rates = (await defense.locator("tbody tr td:nth-child(4)").allTextContents()).map(parseFloat);
  expect(rates).toEqual(rates.toSorted((a, b) => a - b));
  await page.getByLabel("First team").selectOption("NO");
  await expect(page.locator(".plot-values")).toContainText("32 / 34");
  expect(requests).toEqual(["/data/v1/history.json", expect.stringMatching(/\/history\/2022-/)]);
  await page.getByLabel("Season", { exact: true }).selectOption("2023");
  await expect(page.getByRole("heading", { name: "2023 league rankings" })).toBeVisible();
  await expect(page.getByLabel("First team")).toHaveValue("NO");
  expect(requests).toHaveLength(3);
});

test.describe("phone layout", () => {
  test.use({ hasTouch: true, viewport: { width: 375, height: 812 } });

  test("inspects teams on touch and searches all player categories without reranking", async ({ page }) => {
    await page.goto("/advanced/?season=2022");
    await page.getByRole("button", { name: "Inspect Chicago Bears" }).tap();
    await expect(page.getByLabel("Inspect team", { exact: true })).toHaveValue("CHI");
    await page.getByRole("link", { name: "Player efficiency" }).tap();
    const passing = page.getByRole("table", { name: "2022 passing efficiency" });
    await expect(passing.getByRole("row")).toHaveCount(32);
    const pit = passing.getByRole("row", { name: /PIT fixture player/ });
    const rank = await pit.getByRole("cell").first().innerText();
    const search = page.getByRole("searchbox");
    await search.fill("pit");
    await expect(passing.getByRole("row")).toHaveCount(2);
    await expect(pit.getByRole("cell").first()).toHaveText(rank);
    await expect(pit).toContainText("6.70");
    await expect(pit).toContainText("255");
    const table = page.getByRole("region", { name: "2022 passing efficiency" });
    expect(await table.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    await page.getByText("Rushing", { exact: true }).tap();
    const rushing = page.getByRole("table", { name: "2022 rushing efficiency" });
    await expect(rushing).toContainText("6.82");
    await page.getByText("Receiving", { exact: true }).tap();
    const receiving = page.getByRole("table", { name: "2022 receiving efficiency" });
    await expect(receiving).toContainText("7.14");
    await search.fill("nobody");
    await expect(page.getByRole("status")).toContainText("No matches");
    await search.clear();
    await receiving.getByRole("button", { name: "Yards above average" }).tap();
    await expect(receiving.getByRole("columnheader", { name: "Yards above average" })).toHaveAttribute("aria-sort", "descending");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
  });
});

test("explains an unavailable year and keeps the requested franchises", async ({ page }) => {
  await page.goto("/advanced/?season=2033&first=MIN&second=SF");
  await expect(page.getByText(/Showing the latest completed season, 2032/)).toBeVisible();
  await expect(page.getByLabel("First team")).toHaveValue("MIN");
  await expect(page.getByLabel("Second team")).toHaveValue("SF");
  await page.getByLabel("Season", { exact: true }).selectOption("2022");
  await expect(page.getByRole("heading", { name: "2022 league rankings" })).toBeVisible();
  await expect(page.getByText(/Showing the latest completed season/)).toHaveCount(0);
});

test("omits unrated teams from the plot and supports older seasons", async ({ page }) => {
  await page.route("**/data/v1/history/*.json", async (route) => {
    const response = await route.fetch();
    const season: HistorySeason = await response.json();
    if (season.season === 2022) {
      Object.assign(season.teams[0], { epa_per_play: null, success_rate: null, rated_plays: 0 });
    } else {
      delete season.player_efficiency;
      for (const team of season.teams) delete team.defense;
    }
    await route.fulfill({ response, json: season });
  });
  await page.goto("/advanced/?season=2022");
  await expect(page.locator(".scatter-dot")).toHaveCount(31);
  await expect(page.getByText("Unavailable for ARI.")).toBeVisible();
  await expect(page.getByRole("row", { name: /Arizona Cardinals/ })).toContainText("Unavailable");
  await page.getByLabel("Season", { exact: true }).selectOption("2023");
  await expect(page.getByText("Player efficiency is unavailable for this season.")).toBeVisible();
  await expect(page.locator(".scatter-dot")).toHaveCount(32);
  await expect(page.getByRole("radio", { name: "Defense" })).toHaveCount(0);
});
