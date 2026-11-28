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
| `contracts/v1/` | Shared JSON Schema for the published snapshot. |
| `apps/web/` | Next.js App Router static export and dashboard. Stage the snapshot in `public/data/v1/` before building and deploy `apps/web/out`. |
| `tests/fixtures/` | Small offline fixtures for source parsing, metrics, and the web reader. |
| `.github/workflows/` | Pull request checks and a separate production release workflow. |

The repository pins Node.js in `.nvmrc` and Python in `.python-version` and tracks the npm and uv lockfiles. Pull request CI runs offline data tests and verifies the static export with the featured-team fixture. Keep raw downloads, Parquet, and generated site files in ignored output directories. Production builds will use the staged, validated snapshot.

## Sources and metrics

Use `nflreadpy.load_schedules()` for schedules and game results. Normalize by `season` and upstream `game_id`, using a season-aware team registry for franchise IDs and display names. Replace whole season partitions on reruns so source corrections can be applied consistently. Record the asset URL, retrieval time, and a digest of the canonical normalized input rows for each batch. Use a source update time when the adapter can tie it to the retrieved revision. Verify redistribution terms for the exact assets and credit nflverse and Lee Sharpe before public release. [nflreadpy loader](https://github.com/nflverse/nflreadpy/blob/main/src/nflreadpy/load_schedules.py) · [Schedules release](https://github.com/nflverse/nflverse-data/releases/tag/schedules) · [nflverse licensing](https://github.com/nflverse#licensing)

Build two team-game rows from each completed regular-season game. Confirm how the source represents final, unresolved, and canceled games. Future games and unresolved results stay out of aggregates. Use final scores including overtime, count ties separately, and leave missing values explicit.

| Metric | Definition |
| --- | --- |
| Record | Wins, losses, and ties based on the final score. |
| Win percentage | `(wins + 0.5 × ties) / games played`. Null before the first final. |
| League rank | Rank by win percentage with shared ranks for ties. Teams with zero games played are unranked. |
| Points and differential | Sum final points for and against. Differential is points for minus points against. |
| Scoring trend | Trailing mean of points scored and allowed over three completed games in kickoff order. The first two games have null trend values. |

Weekly team stats, EPA per play, success rate, and player data follow once the initial results pipeline works and the relevant sources have been reviewed.

## Snapshot contract

Serve `/data/v1/snapshot.json` as one revalidated HTTP resource so the app reads results and their provenance together. Start with a 128 KiB gzip ceiling for the two-season payload. Include `schema_version`, `snapshot_id`, `generated_at`, a metric-definition version, source URL and revision, attribution and license, and per-season results coverage and metrics. Keep the v1 endpoint compatible across app deploys. Revisit season-level files when historical coverage approaches the payload ceiling.

The same schema governs the Python publisher and the TypeScript reader. Validate it alongside unique keys, expected team and season coverage, and aggregate reconciliation. Compare overlapping seasons with production to catch dropped games and lost final scores. Review any upstream correction that removes a previously published result before promoting it. The web reader shows an unavailable state for failed or unsupported payloads.

## Production release and recovery

1. Run scheduled and manual releases through one serialized GitHub Actions workflow. Read the currently published snapshot as the last-known-good baseline after the run acquires the release lock. Make the first release an explicit bootstrap and require the current `main` revision before each publish, including retries.
2. Fetch with bounded retries and validate the full candidate in staging. Derive the snapshot ID from canonical, sorted dashboard content and versioned definitions. Record fetch and generation timestamps in metadata and exclude them from the change check. An identical snapshot ends the scheduled run before deployment.
3. Stage the candidate in the app, build the export, and smoke-test it before sending the prebuilt folder to Netlify. Give deployment credentials only to the protected deploy job. A manual app-only release can rebuild against the verified published snapshot when the web code changes.
4. Verify the published deploy ID and live snapshot ID before reporting success. Failed checks before upload leave the active deployment in place. If the upload outcome is ambiguous, check Netlify before retrying. For rollback, pause the publisher and restore a retained successful deploy. Record the code revision, dataset ID, and deploy ID in the workflow summary. [Netlify manual deploys](https://docs.netlify.com/deploy/create-deploys/) · [Netlify deploy retention and rollback](https://docs.netlify.com/deploy/manage-deploys/manage-deploys-overview/)

## Freshness and operating cost

Start with a weekly Tuesday morning refresh in Eastern time, with manual runs for late results or corrections. Show the latest included final game date for each season. For the active season, flag unresolved games once the next expected refresh plus 24 hours has passed. Treat authoritative postponements or cancellations separately when the source supplies that status. Completed historical seasons retain their coverage dates. Put check times, row counts, skips, and failures in GitHub Actions summaries. The recovery runbook covers re-enabling schedules after GitHub's 60-day public-repository inactivity cutoff. [nflverse update cadence](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html) · [GitHub scheduled workflow behavior](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)

On Netlify's credit-based Free plan, five production publishes in a billing cycle use 75 of 300 credits before traffic or other team usage. Check the actual plan, deployment count, traffic, and bill before claiming the $0/month target. Batch app changes and investigate credit use before the site's availability is at risk. [Netlify credit-based pricing](https://docs.netlify.com/manage/accounts-and-billing/billing/billing-for-credit-based-plans/credit-based-pricing-plans/) · [Netlify project pauses](https://docs.netlify.com/manage/accounts-and-billing/billing/resume-paused-projects/)

## Delivery order

1. Scaffold the monorepo and prove fixture-based CI and the static build. [#2](https://github.com/waffy1901/nfl-performance-analytics/issues/2)
2. Ingest and replay one completed season, then reconcile metrics from its results. [#3](https://github.com/waffy1901/nfl-performance-analytics/issues/3) · [#4](https://github.com/waffy1901/nfl-performance-analytics/issues/4)
3. Validate the snapshot contract and ship a two-season comparison. Verify failure handling, freshness and rollback before enabling scheduled publishing. [#5](https://github.com/waffy1901/nfl-performance-analytics/issues/5) · [#6](https://github.com/waffy1901/nfl-performance-analytics/issues/6) · [#8](https://github.com/waffy1901/nfl-performance-analytics/issues/8)
4. Measure actual usage and expand season and player coverage within tested payload and operating budgets. [#8](https://github.com/waffy1901/nfl-performance-analytics/issues/8) · [#7](https://github.com/waffy1901/nfl-performance-analytics/issues/7)
