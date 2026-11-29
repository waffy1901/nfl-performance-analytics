# Team-results backfill benchmark

The benchmark covers the ten completed NFL seasons from 2016 through 2025. It downloads the nflverse schedule asset, validates the season partitions and builds the DuckDB team models in a temporary directory. It then fetches 2025 again, checks that the existing Parquet file was reused and runs the transforms again. Both builds must have identical, unique `team_game` and `team_season` keys.

The [Benchmark team-results backfill workflow](https://github.com/waffy1901/nfl-performance-analytics/actions/workflows/benchmark-backfill.yml) runs on a hosted Ubuntu runner for pull requests that change the benchmark. Its summary records source revisions, row counts, elapsed time and gzip sizes. The workflow also supports manual runs. To repeat it locally from the repository root with access to nflverse, run:

```sh
uv sync --locked
uv run --locked --offline python .github/scripts/benchmark_backfill.py
```

## Payload and publication layout

The benchmark uses the [v1 snapshot encoding](../contracts/v1/snapshot.md) and the publisher's compression settings. A 2026-11-28 local run processed 2,639 final regular-season games across 320 team-season records. The combined payload passed validation at 122,559 of 131,072 gzip bytes, leaving 8,513 bytes of headroom. Single-season v1 snapshots ranged from 12,686 to 13,628 gzip bytes and each passed validation. Sizes may vary with source corrections, retrieval timestamps and the runtime's gzip implementation.

Keep `/data/v1/snapshot.json` as the two-season dashboard entry point. For historical coverage, publish complete v1 snapshots at `/data/v1/seasons/<year>.json` and a versioned index listing seasons, relative paths and snapshot IDs. Fetch each historical season when selected. This bounds the initial download and allows the archive to grow independently of the single-file budget. The index needs its own schema and validation for unique seasons and file identity. Validate each season with the existing v1 contract and ship the index and snapshots in the same static deploy.
