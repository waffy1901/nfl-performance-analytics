import assert from "node:assert/strict";
import { readFile, stat } from "node:fs/promises";
import { test } from "node:test";
import featuredTeams from "../app/featured-teams.json" with { type: "json" };
import { readSnapshot, SNAPSHOT_PATH } from "../lib/snapshot.ts";

const exportDirectory = new URL("../out/", import.meta.url);

test("the exported homepage renders the default teams and ships its assets", async () => {
  const html = await readFile(new URL("index.html", exportDirectory), "utf8");

  assert.match(html, /<h1>NFL Performance Analytics<\/h1>/);
  assert.deepEqual(featuredTeams.map(({ id }) => id), ["ATL", "PIT"]);
  for (const { id, name } of featuredTeams) {
    assert.ok(html.includes(`data-team="${id}"`), `${id} missing from exported HTML`);
    assert.ok(html.includes(`<strong>${name}</strong>`), `${name} missing from exported HTML`);
  }

  const files = new Set(
    Array.from(html.matchAll(/(?:href|src)="\/(_next\/static\/[^"]+)"/g), (match) => match[1]),
  );
  assert.ok([...files].some((file) => file.endsWith(".css")), "Missing stylesheet");
  assert.ok([...files].some((file) => file.endsWith(".js")), "Missing JavaScript");
  for (const file of files) {
    assert.ok((await stat(new URL(file, exportDirectory))).isFile(), `Missing exported file ${file}`);
  }
});

test("the static export serves a v1 snapshot readable by the dashboard", async (context) => {
  const stagedPath = new URL(`../public${SNAPSHOT_PATH}`, exportDirectory);
  const staged = await stat(stagedPath, { throwIfNoEntry: false });
  if (!staged && process.env.EXPECT_SNAPSHOT !== "1") {
    context.skip("No snapshot staged for this build");
    return;
  }

  const path = new URL(SNAPSHOT_PATH.slice(1), exportDirectory);
  const content = await readFile(path, "utf8");
  if (staged) {
    assert.equal(content, await readFile(stagedPath, "utf8"), "Exported snapshot differs from the staged file");
  }
  const snapshot = readSnapshot(JSON.parse(content));
  assert.ok(snapshot.seasons.length >= (process.env.EXPECT_SNAPSHOT === "1" ? 2 : 1));
  for (const season of snapshot.seasons) {
    for (const { id } of featuredTeams) {
      assert.ok(season.teams.some(({ franchise_id }) => franchise_id === id), `${id} missing for ${season.season}`);
    }
  }
});
