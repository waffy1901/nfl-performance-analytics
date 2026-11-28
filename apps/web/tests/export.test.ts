import assert from "node:assert/strict";
import { readFile, stat } from "node:fs/promises";
import { test } from "node:test";
import featuredTeams from "../app/featured-teams.json" with { type: "json" };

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
