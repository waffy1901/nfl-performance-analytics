# Historical NFL backfill

The first archive covers the 2016–2025 regular seasons. It compares records and scoring totals across seasons, shows weekly team offense, and ranks players by passing, rushing, and receiving yards.

## Build and resume

From the repository root, with the pinned Python dependencies installed:

```sh
uv run --locked --offline nfl-backfill-history
uv run --locked --offline nfl-backfill-history --check apps/web/public/data/v1/history.json
```

Run the same command after a failure. Each successful season commits a manifest under `data/history/v1/season=<year>/`. The manifest points to immutable, checksummed artifacts and records each upstream URL, SHA-256, byte count, and read time. A resume verifies those files and skips fetching completed seasons. If a checkpoint fails its checksum, rebuild it in a fresh `--output-dir`.

Use `--refresh` to recheck upstream corrections. For a single season, pass `--season 2025 --refresh --output data/history/refresh/history.json`, then run the default command to stage all ten seasons from their checkpoints. An unchanged source digest reuses the completed revision. A failed season leaves its last committed revision readable and prevents the public index from advancing.

Use `--source-dir` to replay a saved `games.parquet`, `stats_player_week_<year>.parquet`, `stats_team_week_<year>.parquet`, and `play_by_play_<year>.parquet` without upstream access. Compare the source hashes with the saved manifests to reproduce a particular revision.

## Admit a newly completed season

Do not append during the regular season. Wait until nflverse has all final regular-season schedules, weekly player and team stats, and play-by-play for the new season. A season with missing assets, unplayed games, or incomplete coverage fails validation; a failed stage does not promote a release.

From the repository root, use the production origin for a read-only preflight. This copies the published archive into a temporary directory and stages only the new season against that baseline. Use a fresh directory for each preflight.

```sh
stage=$(mktemp -d)
export NETLIFY_PRODUCTION_URL=https://nfl-performance-analytics.netlify.app
python3 .github/scripts/netlify_release.py history-baseline "$stage/live/history.json"
uv run --locked --offline nfl-backfill-history --append --season 2026 \
  --baseline "$stage/live/history.json" --output-dir "$stage/checkpoints" \
  --output "$stage/candidate/history.json"
uv run --locked --offline nfl-backfill-history --check "$stage/candidate/history.json" \
  --baseline "$stage/live/history.json"
```

After the preflight passes and publication is intended, open **Actions → Publish dashboard → Run workflow** on `main`, select `history`, and set `history_season` to the completed year. The release reads the current production baseline again, adds the new season, and retains the earlier season files byte for byte, preserving their URLs and SHA-256 checksums. Check the run summary and compare the promoted archive to the baseline and the candidate. The v1 index supports up to eleven seasons; the index and per-season gzip limits have not changed. Leave `history_season` blank for a rebuild of the currently published seasons.

## Models and metrics

| Table | Key | Definition |
|---|---|---|
| `player_game.parquet` | `game_id`, `player_id` | Passing, rushing, and receiving yards plus attempts, carries, and receptions. |
| `player_season.parquet` | `season`, `player_id` | Totals and distinct franchise IDs across all of a player's games with a stat row. Any missing game stat makes its season total unavailable. |
| `team_game.parquet` | `game_id`, `franchise_id` | Schedule results, gross passing yards, rushing yards, and offensive efficiency. |
| `team_season.parquet` | `season`, `franchise_id` | The dashboard's standings and weighted offensive totals. |

Player IDs use nflverse's GSIS IDs. The pipeline drops unidentified rows with no production in the tracked fields and rejects unidentified rows with recorded production. Franchise IDs stay stable across relocation. The source team-game keys must match the final regular-season schedule. The 2022 slate has 271 finals following the Buffalo–Cincinnati cancellation. Leaderboards take the top ten complete totals with a positive attempt, carry, or reception count, with equal yardage ordered by GSIS ID.

The passing replay applies the same leaderboard rules to `player_game.parquet` through the end of each regular-season week. Totals follow the player across teams and carry forward through weeks without an appearance. A missing yardage or attempt count makes a player ineligible from that week onward. Archive validation checks that the final frame matches the season passing leaderboard.

| Metric | Coverage and definition |
|---|---|
| Weekly passing and rushing yards | Use nflverse's weekly team stats. Every final game has both team rows across 2016–2025. An unavailable statistic is `null`. |
| EPA per play | Average nflfastR expected points added for plays labeled pass or run on downs 1–4 with finite EPA. Passes include sacks and runs include scrambles. |
| Success rate | Share of those rated plays with EPA above zero. Season values weight each rated play equally. Both metrics are unavailable when no play has finite EPA. The archive shows rated and eligible play counts. |

The reviewed nflverse schedules, weekly player and team stats, and play-by-play releases use CC BY 4.0. Credit Lee Sharpe’s nfldata and nflverse for schedules, and nflverse and nflfastR for stats and play-by-play. The archive contains normalized and aggregated data. [nflverse license](https://github.com/nflverse/nflverse-data/blob/main/LICENSE.md) · [Player stats](https://github.com/nflverse/nflverse-data/releases/tag/stats_player) · [Team stats](https://github.com/nflverse/nflverse-data/releases/tag/stats_team) · [Play-by-play](https://github.com/nflverse/nflverse-data/releases/tag/pbp) · [nflfastR fields](https://nflfastr.com/reference/fast_scraper.html)

## Advanced stats

`/advanced/` uses the same completed-season index and selected season file as `/history/`. The results snapshot has scores only. When a comparison links to a season outside the archive, the page names the fallback season and keeps the selected franchises where available.

**Teams.** Each team's `defense` reports what opposing offenses gained against it. The publisher groups team games by opponent franchise ID, sums the unrounded EPA totals, successful plays and play counts, and divides by rated plays. A defense with no rated plays has no EPA or success rate. Zero is a valid value. The chart's median lines include only teams with both metrics on the selected side of the ball.

Higher offensive EPA per play and success rate rank first. Lower EPA allowed per play and success rate allowed rank first on defense. Net EPA per play subtracts the published defensive value from the offensive value. Team rankings use the published values, which have three decimal places for EPA and four for success rate. Equal values share a rank with gaps after ties, as in `1, 1, 3`. Unavailable values receive no rank.

**Players.** Each `player_efficiency` group stores the dashboard's minimum workload and all qualifying player totals. The thresholds keep small samples out of these comparisons.

| Group | Rate | Minimum for a completed season |
| --- | --- | --- |
| Passing | Passing yards / attempts | 200 attempts |
| Rushing | Rushing yards / carries | 100 carries |
| Receiving | Receiving yards / receptions | 40 receptions |

Players need complete yardage and workload totals for the category. Totals follow the player ID through trades. The group average divides all qualifying yards by all qualifying opportunities. Yards above average equals a player's yards minus that average times the player's opportunities. A passer with 2,400 yards on 300 attempts when the group averages 7.5 yards per attempt earns +150 yards above average. Ranking uses unrounded rates or yards above average. Searching by player name or team code retains the full group's ranks and average.

Older v1 seasons without `defense` and `player_efficiency` still support offensive comparisons. A full backfill can derive both fields from verified `team_game.parquet` and `player_season.parquet` checkpoints without downloading those seasons again. A full `history` release with `history_season` blank updates previously published seasons. Appending a new season preserves earlier files byte for byte.

## Publication and performance

`/data/v1/history.json` contains season summaries and SHA-256 references to `/data/v1/history/<year>-<sha256>.json`. The referenced file contains the season's weekly stats, leaderboards, and source hashes. The schedule hash covers the selected season's projected rows. The checkpoint also retains the full asset hash. The main dashboard keeps its current snapshot endpoint. The history page fetches the index and one season at a time. [Index schema](../contracts/v1/history-index.schema.json) · [Season schema](../contracts/v1/history.schema.json) · [Release modes](releases.md)

The `passing_replay_sha256` field points to `/data/v1/history/<year>-passing-replay-<sha256>.json`. Opening the replay fetches only the selected season's file. Static export checks validate each referenced replay and report its gzip size against an 8 KiB limit. A full `history` release with `history_season` blank builds replay files for every published season, including seasons from older indexes. An append carries forward the replay files already referenced by the baseline and builds the new season's replay. [Passing replay schema](../contracts/v1/history-passing-replay.schema.json)

On November 28, 2026, the GitHub-hosted Ubuntu run processed 174,201 player-game rows, 19,521 player-season rows, and 5,278 team-game rows. The cold run read 225,918,262 source bytes and took 10.48 s wall time and 2.35 s CPU time. The resume took 0.39 s, read zero upstream bytes, and produced byte-identical JSON. A local run produced 1,832,361 bytes of Parquet. The sources contained 175 unidentified player rows without tracked production and one unrated play in 2019. [Hosted benchmark](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46221908865)

The index used 5,135 gzip bytes against a 16 KiB budget. Season files used 12,807–13,535 gzip bytes each against a 24 KiB budget. The Actions benchmark records cold and resumed wall time, CPU time, peak memory, coverage, and payload sizes on standard public Ubuntu runners. Standard runner compute for public repositories is free. [Benchmark workflow](https://github.com/waffy1901/nfl-performance-analytics/actions/workflows/benchmark-history.yml) · [GitHub Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage)
