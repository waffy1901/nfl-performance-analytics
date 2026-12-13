# NFL Performance Analytics

The dashboard compares NFL teams using regular-season results, scoring trends, and league rankings. It features the Atlanta Falcons and Pittsburgh Steelers by default. The project targets $0/month in infrastructure costs.

The historical archive compares ten completed seasons and shows weekly offense and player yardage leaders. Open **Advanced stats** at `/advanced/` to compare NFL offenses and defenses by EPA per play and success rate, or rank qualifying passers, rushers, and receivers by efficiency. [Metric definitions and qualifying thresholds](docs/historical-backfill.md#advanced-stats)

The repository includes schedule ingestion, DuckDB analytics, a versioned JSON snapshot, and a static Next.js dashboard. See the [architecture](docs/architecture.md) and [GitHub roadmap](https://github.com/waffy1901/nfl-performance-analytics/issues/1).

## Project phases

1. Establish the monorepo, reproducible setup, and static export. [#2](https://github.com/waffy1901/nfl-performance-analytics/issues/2)
2. Ingest nflverse results and reconcile regular-season metrics. [#3](https://github.com/waffy1901/nfl-performance-analytics/issues/3) · [#4](https://github.com/waffy1901/nfl-performance-analytics/issues/4)
3. Publish the versioned snapshot and build the team comparison dashboard. [#5](https://github.com/waffy1901/nfl-performance-analytics/issues/5) · [#6](https://github.com/waffy1901/nfl-performance-analytics/issues/6)
4. Verify freshness and rollback before enabling scheduled refreshes, then expand coverage. [#8](https://github.com/waffy1901/nfl-performance-analytics/issues/8) · [#7](https://github.com/waffy1901/nfl-performance-analytics/issues/7)

## Local development

Run commands from the repository root. Use the Node.js version in `.nvmrc` (run `nvm install` if you use nvm). Install uv 0.13.10 to provision the Python version in `.python-version`. [uv installation](https://docs.astral.sh/uv/getting-started/installation/)

```sh
npm ci
npm run dev
```

Open [localhost:3000](http://localhost:3000) for the web app. These are the web checks run by pull request CI.

```sh
npm run lint
npm run typecheck
npm run build
npm test
```

Run the Python checks from the same directory.

```sh
uv sync --locked
uv run --locked --offline ruff check .
uv run --locked --offline pytest
```

Dependency setup uses public package registries. Pull request tests use checked-in fixtures and require no credentials or live NFL feed.

## Ingest schedules and results

After `uv sync --locked`, run the ingestion command on macOS or Linux. Repeat `--season` to select multiple seasons.

```sh
uv run --locked nfl-ingest-schedules --season 2025
```

The command fetches the nflverse schedule asset and writes validated Parquet files under `data/schedules/v1/`. Read `manifest.json` in that directory for the current partition paths and provenance. Use `--output-dir` for an isolated run. Failed refreshes leave the previous manifest and its partitions readable. [Schedule contract and data attribution](contracts/v1/schedules.md)

Replay the checked-in schedules without a network connection.

```sh
uv run --locked --offline pytest tests/pipelines/test_schedules.py
```

## Build analytics

After ingesting one or more seasons, run the transformation offline.

```sh
uv run --locked --offline nfl-build-analytics
```

The command builds `data/analytics/v1/metrics.duckdb` from every season in the current schedule manifest. Use `--schedule-dir` and `--output-dir` to build from another manifest or write to a separate directory. Open the database read-only to query `team_game`, `team_season`, and `schedule_sources`. [Analytics schemas and metric definitions](contracts/v1/analytics.md)

## Stage dashboard data

Build a snapshot from the local analytics database and the schedule partitions it used. The default output is `apps/web/public/data/v1/snapshot.json`, which Next.js serves in development and copies into the static export.

```sh
uv run --locked --offline nfl-build-snapshot
npm run build
EXPECT_SNAPSHOT=1 npm test
```

Pull request CI stages a two-season snapshot and an archive with synthetic efficiency stats. Run the same checks from the repository root after installing dependencies. Both fixture builders write to `apps/web/public/data/v1/`. Use a disposable checkout to keep an existing local dataset intact.

```sh
uv run --locked --offline python tests/pipelines/build_snapshot_fixture.py
uv run --locked --offline python tests/pipelines/build_history_fixture.py
npm run build
EXPECT_SNAPSHOT=1 EXPECT_HISTORY=1 npm test
uv run --locked --offline python .github/scripts/prepare_release.py check-export apps/web/out
npm exec --workspace apps/web -- playwright install chromium
npm run test:browser
```

The browser tests start a local server for `apps/web/out` and use both fixtures.

## Static export and Netlify

Stage the historical archive locally with `uv run --locked --offline nfl-backfill-history`. Its ten-season build can resume from local checkpoints. [Historical backfill and metric definitions](docs/historical-backfill.md)

`npm run build` writes `apps/web/out`. Preview it at [localhost:4173](http://localhost:4173).

```sh
uv run --locked python -m http.server 4173 --bind 127.0.0.1 --directory apps/web/out
```

The **Publish dashboard** workflow uploads the verified export as one Netlify deploy. [Release setup and operation](docs/releases.md)
