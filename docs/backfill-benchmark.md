# Team-results backfill benchmark

The benchmark covers the ten completed NFL seasons from 2016 through 2025. It downloads the nflverse schedule asset, validates the season partitions and builds the DuckDB team models in a temporary directory. It then fetches 2025 again, verifies reuse of the existing Parquet file and rebuilds the models. Both builds must have identical, unique `team_game` and `team_season` keys.

The workflow runs on a hosted Ubuntu runner for pull requests that change the benchmark. It also supports manual runs. Its summary records source revisions, row counts, elapsed time and gzip sizes. [Benchmark workflow](https://github.com/waffy1901/nfl-performance-analytics/actions/workflows/benchmark-backfill.yml)

Run these commands from the repository root with access to nflverse.

```sh
uv sync --locked
uv run --locked --offline python .github/scripts/benchmark_backfill.py
```

## Hosted results

The November 28, 2026 run on GitHub-hosted Ubuntu 26.04 processed 2,639 final regular-season games across 320 team-season records. Ingestion took 0.194 s and the DuckDB transform took 0.100 s. The 2025 rerun reused its partition and completed the rebuild and key checks in 0.121 s. [Run summary with per-season revisions and counts](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46219807037)

The combined payload passed v1 validation at 122,526 of 131,072 gzip bytes, leaving 8,546 bytes of headroom. Single-season snapshots ranged from 12,687 to 13,628 gzip bytes and each passed validation. Sizes may vary with source corrections, retrieval timestamps and the runtime's gzip implementation. [v1 snapshot contract](../contracts/v1/snapshot.md)

## Publication layout

Keep `/data/v1/snapshot.json` as the two-season dashboard entry point. For historical coverage, publish complete v1 snapshots at `/data/v1/seasons/<year>.json` and a versioned index listing seasons, relative paths and snapshot IDs. Fetch each historical season when selected to limit the initial download. The index needs its own schema and validation for unique seasons and file identity. Validate each season with the existing v1 contract and ship the index and snapshots in the same static deploy.
