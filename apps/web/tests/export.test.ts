import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile, stat } from "node:fs/promises";
import { test } from "node:test";
import featuredTeams from "../app/featured-teams.json" with { type: "json" };
import {
  HISTORY_PATH, historySeasonPath, passingReplayPath, readHistoryIndex, readHistorySeason, readPassingReplay,
} from "../lib/history.ts";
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

test("the historical page exports the index and every referenced season and replay", async (context) => {
  const page = await readFile(new URL("history/index.html", exportDirectory), "utf8");
  assert.match(page, /<h1>Historical NFL stats<\/h1>/);
  const advanced = await readFile(new URL("advanced/index.html", exportDirectory), "utf8");
  assert.match(advanced, /<h1>Advanced NFL stats<\/h1>/);
  const staged = new URL(`../public${HISTORY_PATH}`, exportDirectory);
  if (!(await stat(staged, { throwIfNoEntry: false })) && process.env.EXPECT_HISTORY !== "1") {
    context.skip("No archive staged for this build");
    return;
  }
  const content = await readFile(new URL(HISTORY_PATH.slice(1), exportDirectory), "utf8");
  assert.equal(content, await readFile(staged, "utf8"));
  for (const entry of readHistoryIndex(JSON.parse(content)).seasons) {
    const payload = await readFile(new URL(historySeasonPath(entry).slice(1), exportDirectory));
    assert.equal(createHash("sha256").update(payload).digest("hex"), entry.sha256);
    const season = readHistorySeason(JSON.parse(payload.toString("utf8")), entry.season);
    assert.equal(season.teams.length, entry.teams.length);
    assert.throws(() => readHistorySeason(season, entry.season + 1), /Unsupported historical season/);
    if (season.player_efficiency) {
      const invalid = structuredClone(season);
      delete invalid.teams[0].defense;
      assert.throws(() => readHistorySeason(invalid, entry.season), /Invalid team efficiency/);
      const passing = invalid.player_efficiency!.passing_yards;
      if (passing.players.length) {
        invalid.teams[0] = season.teams[0];
        passing.players[0].opportunities = passing.minimum - 1;
        assert.throws(() => readHistorySeason(invalid, entry.season), /Invalid player efficiency/);
      }
    }
    if (entry.passing_replay_sha256) {
      const path = passingReplayPath(entry.season, entry.passing_replay_sha256);
      const payload = await readFile(new URL(path.slice(1), exportDirectory));
      assert.equal(createHash("sha256").update(payload).digest("hex"), entry.passing_replay_sha256);
      const replay = readPassingReplay(JSON.parse(payload.toString("utf8")), season);
      assert.deepEqual(replay.weeks.at(-1)?.leaders, season.leaderboards.passing_yards);
    }
  }
});
