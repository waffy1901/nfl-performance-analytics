# NFL Performance Analytics architecture

The first release compares Atlanta and Pittsburgh by default and lets readers select any two teams. It covers two regular seasons at launch, including the active season when its coverage passes validation. The dashboard shows records, points for and against, point differential, and scoring trends. The [project roadmap](https://github.com/waffy1901/nfl-performance-analytics/issues/1) sets the $0/month operating target.

## Batch analytics and static delivery

GitHub Actions runs Python, Polars, and DuckDB on a standard public-repository runner. Netlify serves a prebuilt Next.js static export. The app reads a validated JSON snapshot from its own origin. Each production deploy contains both the app and its dataset, so a rollback restores a compatible pair. [GitHub Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage) · [Next.js static exports](https://nextjs.org/docs/app/guides/static-exports) · [Netlify deploys and rollbacks](https://docs.netlify.com/deploy/manage-deploys/manage-deploys-overview/)

```mermaid
flowchart LR
    source["nflverse schedules and results"] --> ingest["Python and Polars normalize season Parquet"]
    ingest --> model["DuckDB computes game and season metrics"]
    model --> validate["Validate snapshot and static build"]
    web["Next.js and TypeScript"] --> validate
    validate --> netlify["Netlify publishes app and data together"]
    netlify --> browser["Dashboard"]
```

| Path | Responsibility |
| --- | --- |
| `pipelines/` | Source adapter, season partitions, metric SQL, and snapshot generation. |
| `contracts/v1/` | Local schedule and analytics contracts and the shared JSON Schema for the published snapshot. |
| `apps/web/` | Next.js App Router static export and dashboard. Stage the snapshot in `public/data/v1/` before building and deploy `apps/web/out`. |
| `tests/fixtures/` | Small offline fixtures for source parsing, metrics, and the web reader. |
| `.github/workflows/` | Pull request checks and a separate production release workflow. |

The repository pins Node.js in `.nvmrc` and Python in `.python-version` and tracks the npm and uv lockfiles. Pull request CI replays schedule fixtures, reconciles the analytics models, and verifies the exported dashboard and snapshot. Keep raw downloads, Parquet, DuckDB databases, and generated site files in ignored output directories. Production builds use the staged, validated snapshot.

## Sources and metrics

The ingestion command calls `nflreadpy.load_schedules()` with explicit seasons. It keeps the upstream `game_id` and resolves franchise IDs and display names for the season. Each refresh stages all selected partitions and publishes them with one atomic manifest update. The manifest records the asset URL, retrieval time, and digest of the projected input for each season. [Schedule schema, replay fixtures, and attribution](../contracts/v1/schedules.md)

DuckDB reads the manifest's Parquet partitions and writes team-game results, season records, and source provenance to a local database. Final regular-season scores drive records, rankings, and scoring trends. Season rows also show how many games are still scheduled or unresolved. [Analytics schemas and metric definitions](../contracts/v1/analytics.md)

The historical backfill joins weekly player and team stats and play-by-play data to final regular-season games. Each completed season commits a checksummed checkpoint with source lineage and player and team Parquet tables. Historical stats and advanced stats share a compact team-history index and load one season of team efficiency and player totals at a time. [Historical backfill](historical-backfill.md)

## Snapshot contract

Serve `/data/v1/snapshot.json` as one revalidated HTTP resource so the app reads results and their provenance together. The two-season payload has a 128 KiB gzip ceiling. The archive at `/history/` uses a 16 KiB gzip index and one content-addressed season file at a time, with a 24 KiB gzip ceiling per file.

The same schema governs the Python publisher and the TypeScript reader. The publisher checks unique keys, expected team and season coverage, and aggregate reconciliation. It compares overlapping seasons with production to catch dropped games and lost final scores. The web reader shows an unavailable state for failed or unsupported payloads. [Snapshot JSON Schema](../contracts/v1/snapshot.schema.json)

## Production release and recovery

1. Run manual releases and the gated weekly refresh through one serialized GitHub Actions workflow. Read the currently published snapshot as the last-known-good baseline after the run acquires the release lock. Make the first release an explicit bootstrap and require the current `main` revision before each publish, including retries.
2. Fetch with bounded retries and validate the full candidate in staging. Derive the snapshot ID from canonical, sorted dashboard content and versioned definitions. Record fetch and generation timestamps in metadata and exclude them from the change check. An identical snapshot ends the scheduled run before deployment.
3. Stage the candidate in the app, build the export, and check its smoke tests and gzip budgets before sending the prebuilt folder to Netlify. Give deployment credentials only to the protected deploy job. A manual app-only release can rebuild against the verified published snapshot when the web code changes.
4. Verify the published deploy ID, homepage asset fingerprint, and live data before reporting success. Failed checks before upload leave the active deployment in place. If the upload outcome is ambiguous, check Netlify before retrying. For rollback, pause the publisher and restore a retained successful deploy. Record the code revision, dataset ID, and deploy ID in the workflow summary. [Netlify manual deploys](https://docs.netlify.com/deploy/create-deploys/) · [Netlify deploy retention and rollback](https://docs.netlify.com/deploy/manage-deploys/manage-deploys-overview/)

[Release setup and operation](releases.md)

## Freshness and operating cost

Refresh Tuesday at 9 a.m. Eastern after the rollback drill, with manual runs for late results or corrections. Show the latest included final game date for each season. For the active season, flag unresolved games once the next expected refresh plus 24 hours has passed. Treat authoritative postponements or cancellations separately when the source supplies that status. Completed historical seasons retain their coverage dates. GitHub Actions summaries report runtime, coverage, row counts, and release decisions. [Release runbook](releases.md) · [nflverse update cadence](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html)

The project uses Netlify Free Legacy and standard GitHub-hosted runners in a public repository. Track the account's applicable allowances, production deploy frequency, and actual charges each billing period. [Budget and cost checks](releases.md#budgets-and-recurring-cost-checks)

## Delivery order

1. Scaffold the monorepo and prove fixture-based CI and the static build. [#2](https://github.com/waffy1901/nfl-performance-analytics/issues/2)
2. Ingest and replay one completed season, then reconcile metrics from its results. [#3](https://github.com/waffy1901/nfl-performance-analytics/issues/3) · [#4](https://github.com/waffy1901/nfl-performance-analytics/issues/4)
3. Validate the snapshot contract and ship a two-season comparison. Verify failure handling, freshness and rollback before enabling scheduled publishing. [#5](https://github.com/waffy1901/nfl-performance-analytics/issues/5) · [#6](https://github.com/waffy1901/nfl-performance-analytics/issues/6) · [#8](https://github.com/waffy1901/nfl-performance-analytics/issues/8)
4. Measure actual usage and expand season and player coverage within tested payload and operating budgets. [#8](https://github.com/waffy1901/nfl-performance-analytics/issues/8) · [#7](https://github.com/waffy1901/nfl-performance-analytics/issues/7)
