import { expect, test } from "@playwright/test";

const beforeRefreshDeadline = new Date("2023-11-01T12:00:00Z");

test.beforeEach(async ({ baseURL, context }) => {
  await context.route((url) => url.origin !== baseURL, (route) => route.abort());
});

test("defaults to ATL and PIT and changes the season and both teams by keyboard", async ({ page }) => {
  await page.clock.setFixedTime(beforeRefreshDeadline);
  await page.goto("/");

  const comparison = page.getByRole("region", { name: "Team comparison" });
  const season = comparison.getByRole("combobox", { name: "Season" });
  const firstTeam = comparison.getByRole("combobox", { name: "First team" });
  const secondTeam = comparison.getByRole("combobox", { name: "Second team" });
  await expect(season).toHaveValue("2023");
  await expect(firstTeam).toHaveValue("ATL");
  await expect(secondTeam).toHaveValue("PIT");
  await expect(comparison.getByRole("heading", { name: "Atlanta Falcons" })).toBeVisible();
  await expect(comparison.getByRole("heading", { name: "Pittsburgh Steelers" })).toBeVisible();
  await expect(comparison.getByRole("status")).toHaveText(/^Latest included final/);

  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to team comparison" })).toBeFocused();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await expect(season).toBeFocused();
  await page.keyboard.type("2022");
  await expect(season).toHaveValue("2022");
  await expect(comparison.getByRole("status")).toHaveText("Latest included final Jan 8, 2023.");

  await page.keyboard.press("Tab");
  await expect(firstTeam).toBeFocused();
  await page.keyboard.type("Arizona");
  await expect(firstTeam).toHaveValue("ARI");
  await expect(comparison.getByRole("heading", { name: "Arizona Cardinals" })).toBeVisible();

  await page.keyboard.press("Tab");
  await expect(secondTeam).toBeFocused();
  await page.keyboard.type("San Francisco");
  await expect(secondTeam).toHaveValue("SF");
  await expect(comparison.getByRole("heading", { name: "San Francisco 49ers" })).toBeVisible();
});

test("opens and scrolls scoring tables at a narrow viewport", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");

  const summary = page.getByText("Game-by-game scores", { exact: true });
  const falcons = page.getByRole("region", { name: "Atlanta Falcons" });
  const table = falcons.getByRole("table", { name: "Atlanta Falcons" });
  await expect(summary).toBeVisible();
  await expect(table).toBeHidden();
  await summary.focus();
  await page.keyboard.press("Enter");
  await expect(table.getByRole("row", { name: /vs\. NO/ })).toBeVisible();
  await expect(page.getByRole("table", { name: "Pittsburgh Steelers" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);

  await page.keyboard.press("Tab");
  await expect(falcons).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => falcons.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);
});

test("shows the delayed-results message after the replay's refresh deadline", async ({ page }) => {
  await page.clock.setFixedTime(new Date("2023-11-02T16:00:00Z"));
  await page.goto("/");

  await expect(page.getByRole("status")).toHaveText(/^Results may be delayed\. Latest included final/);
});

test("updates the delayed-results message as the deadline passes in an open tab", async ({ page }) => {
  await page.clock.install({ time: beforeRefreshDeadline });
  await page.goto("/");

  const status = page.getByRole("status");
  const season = page.getByRole("combobox", { name: "Season" });
  await expect(status).toHaveText(/^Latest included final/);

  await page.clock.pauseAt(new Date("2023-11-01T13:00:00Z"));
  await expect(status).toHaveText(/^Latest included final/);
  await page.clock.runFor(1);
  await expect(status).toHaveText(/^Results may be delayed\. Latest included final/);

  await season.selectOption("2022");
  await expect(status).toHaveText("Latest included final Jan 8, 2023.");
  await season.selectOption("2023");
  await expect(status).toHaveText(/^Results may be delayed\. Latest included final/);
});

test("rechecks the delay when the tab becomes visible", async ({ page }) => {
  await page.clock.setFixedTime(beforeRefreshDeadline);
  await page.goto("/");

  const status = page.getByRole("status");
  await expect(status).toHaveText(/^Latest included final/);

  await page.clock.setFixedTime(new Date("2023-11-02T16:00:00Z"));
  await expect(status).toHaveText(/^Latest included final/);
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(status).toHaveText(/^Results may be delayed\. Latest included final/);
});

test("shows unavailable results and retries the exported snapshot", async ({ page }) => {
  await page.clock.setFixedTime(beforeRefreshDeadline);
  await page.route("/data/v1/snapshot.json", (route) => route.fulfill({ status: 503 }), { times: 1 });
  await page.goto("/");

  const status = page.getByRole("status");
  const retry = page.getByRole("button", { name: "Try again" });
  await expect(status).toHaveText("Season results are unavailable.");
  await retry.click();
  await expect(status).toHaveText(/^Latest included final/);
  await expect(page.getByRole("combobox", { name: "First team" })).toHaveValue("ATL");
  await expect(page.getByRole("combobox", { name: "Second team" })).toHaveValue("PIT");
  await expect(retry).toBeHidden();
});
