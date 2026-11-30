---
name: nfl-data-contracts
description: Change or validate NFL Performance Analytics schedule ingestion, DuckDB metrics, dashboard snapshots, or historical archive payloads and the code that reads them.
---

# NFL data contracts

Use the affected v1 contract to identify the producer, fixtures, and validation rules. For changes to published fields or metrics, verify the Python publisher, shared JSON Schema, and TypeScript reader together. [Contract index](../../../contracts/v1/README.md)

- **Schedules and analytics.** Preserve upstream game IDs, stable franchise IDs, and NFL season membership for January games. Compute records from final regular-season scores. The 2022 fixture has 271 finals after the Buffalo–Cincinnati cancellation. [Schedule contract](../../../contracts/v1/schedules.md) · [Metric definitions](../../../contracts/v1/analytics.md)
- **Dashboard snapshot.** Reconcile team totals and reciprocal matchups. Check that equivalent data keeps its snapshot ID and that a candidate retains finals from overlapping seasons in the baseline. The validator allows score corrections. [Snapshot contract](../../../contracts/v1/snapshot.md)
- **Historical archive.** Preserve `null` for unavailable stats and weight season efficiency by rated plays. Check the archive index and the SHA-256 of each referenced season file. For a saved-source replay or checkpoint resume, follow the backfill runbook. [Historical backfill](../../../docs/historical-backfill.md)

## Verify with fixtures

Start with the relevant offline pytest cases in `tests/pipelines/`. For changes that affect published data, use the Web job's fixture sequence from the repository root after installing the pinned dependencies and Chromium. The two builders write to `apps/web/public/data/v1/`. Use a disposable checkout if that directory holds staged live data.

```sh
uv run --locked --offline python tests/pipelines/build_snapshot_fixture.py
uv run --locked --offline python tests/pipelines/build_history_fixture.py
npm run build
EXPECT_SNAPSHOT=1 EXPECT_HISTORY=1 npm test
uv run --locked --offline python .github/scripts/prepare_release.py check-export apps/web/out
npm run test:browser
```

The environment flags require both exports. `check-export` measures the gzip budgets for the frontend, snapshot, archive index, and per-season files. The Chromium suite serves the exported app and both datasets locally. [Web CI job](../../../.github/workflows/ci.yml)
