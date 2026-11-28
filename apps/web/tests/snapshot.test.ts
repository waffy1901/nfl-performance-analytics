import assert from "node:assert/strict";
import { test } from "node:test";
import { readSnapshot, seasonIsDelayed } from "../lib/snapshot.ts";

test("the reader rejects missing fields and unsupported versions", () => {
  for (const invalid of [null, { schema_version: 1 }, { schema_version: 2 }]) {
    assert.throws(() => readSnapshot(invalid), /Unsupported or invalid v1 snapshot/);
  }
});

test("the delayed state begins after the expected refresh window", () => {
  const stale_after = "2026-11-25T14:00:00Z";
  const deadline = Date.parse(stale_after);

  assert.equal(seasonIsDelayed({ stale_after }, deadline), false);
  assert.equal(seasonIsDelayed({ stale_after }, deadline + 1), true);
  assert.equal(seasonIsDelayed({ stale_after: null }, Number.MAX_SAFE_INTEGER), false);
});
