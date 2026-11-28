# Schedule partitions

`nflreadpy.load_schedules(seasons=[...])` downloads the shared `games.parquet` asset and selects the requested NFL seasons. The source begins in 1999. The ingestion adapter uses `game_id`, `season`, `game_type`, `week`, `gameday`, `gametime`, `away_team`, `home_team`, `away_score`, `home_score`, `result`, and `total`. Dates and times arrive as strings, and seasons, weeks, and scoring fields arrive as integers. Kickoff time and scoring fields can be null. [Schedule asset](https://github.com/nflverse/nflverse-data/releases/download/schedules/games.parquet) · [nflreadpy loader](https://github.com/nflverse/nflreadpy/blob/main/src/nflreadpy/load_schedules.py) · [Source field definitions](https://github.com/nflverse/nflreadr/blob/main/data-raw/dictionary_schedules.csv)

## Results and scheduling

The schedule asset describes unplayed games with null scoring fields and has no explicit status column. The pipeline uses the following rules at the recorded retrieval time.

| Status | Rule |
| --- | --- |
| `final` | Both scores are present, `result` equals home points minus away points, and `total` equals their sum. Kickoff has arrived or the game is on or before the observation date if the kickoff time is missing. Scores include overtime. A zero score or a tie is valid. |
| `scheduled` | All four scoring fields are null and kickoff is in the future. When kickoff time is missing, the Eastern game date must be in the future. |
| `unresolved` | A result is incomplete, kickoff has arrived without a score, or today's or an earlier game's kickoff is unknown and the scoring fields are empty. Both output scores are null. |

Use the date and time supplied by the latest asset for rescheduled games. A cancellation may be absent, as observed for `2022_17_BUF_CIN`. The NFL canceled that game and nflverse contains 271 regular-season rows for 2022. An elapsed game with no result stays unresolved when the asset retains its row. [Source field definitions](https://github.com/nflverse/nflreadr/blob/main/data-raw/dictionary_schedules.csv) · [NFL cancellation record](https://www.nfl.com/schedules/2022/by-team/cincinnati-bengals)

## Parquet schema

Each file holds one season in ascending `game_id` order. Dates in January and February can belong to the previous NFL season. Use the date and kickoff timestamp for chronological ordering.

| Field | Polars type | Meaning |
| --- | --- | --- |
| `game_id` | String | Unique upstream key in `SEASON_WEEK_AWAY_HOME` format, with a zero-padded week. |
| `season`, `week` | Int32 | NFL season and week supplied by nflverse. |
| `game_type` | String | `REG`, `WC`, `DIV`, `CON`, or `SB`. |
| `game_date` | Date | Kickoff date in America/New_York. |
| `kickoff_at` | Datetime(us, UTC) | Scheduled or actual kickoff timestamp. Null when the source supplies no time. |
| `away_team_code`, `home_team_code` | String | Upstream abbreviations for this season. |
| `away_franchise_id`, `home_franchise_id` | String | Stable IDs across relocations, such as `STL` mapping to `LA`. |
| `away_team_name`, `home_team_name` | String | Display names for this season. |
| `status` | String | `final`, `scheduled`, or `unresolved`. |
| `away_score`, `home_score` | Int32 | Nonnegative scores on final rows and null scores otherwise. |

The adapter validates unique keys, season membership, franchise codes, and scoring consistency. Regular-season coverage is 16 scheduled games per team through 2020 and 17 from 2021, with 16 for Buffalo and Cincinnati in 2022. Houston enters the registry in 2002. Postseason coverage can grow during the season. From March 1 after a season, the complete bracket is required. A refresh that drops a previously final result or shrinks a game-type count fails validation. [NFL schedule expansion](https://www.nfl.com/news/what-you-need-to-know-nfl-schedule-17-regular-season-games) · [NFL postseason expansion](https://www.nfl.com/news/owners-approve-expanding-postseason-to-14-teams-0ap3000001107961) · [NFL franchise histories](https://www.profootballhof.com/football-history/national-football-league-franchise-histories)

## Manifest and reruns

Read `data/schedules/v1/manifest.json` once and open the paths listed there. Each entry in `seasons`, keyed by NFL season, includes the following fields. The top-level `schema_version` is `1`.

| Field | Type | Meaning |
| --- | --- | --- |
| `season` | Integer | NFL season stored in the partition. |
| `source_url` | String | URL of the downloaded release asset. |
| `input_sha256` | String | SHA-256 of the UTF-8 Polars row JSON for the projected source fields above, ordered by `game_id`. |
| `retrieved_at` | String | UTC ISO 8601 timestamp after the successful download. |
| `parquet_path` | String | Relative path under `season=YYYY/` named by the SHA-256 of the normalized rows. |
| `game_count` | Integer | Number of rows in the file. |

Equivalent rows and the same kickoff classifications reuse the same Parquet file. The retrieval timestamp advances on a successful refresh. A scoreless row may become unresolved as the clock passes kickoff. A writer stages every requested season before replacing the manifest. Unselected seasons keep their current entries, and older Parquet files remain readable by readers that already opened the previous manifest. Download failures get up to three attempts with a 20-second HTTP timeout and delays of one and two seconds. Validation failures surface immediately.

## Attribution and refresh

Credit nflverse and Lee Sharpe's `nfldata` for the schedule and results. The schedules release falls under nflverse's CC BY 4.0 terms. Redistribution can include adaptations when it preserves attribution, links to the license, and identifies changes such as field selection, franchise mapping, and status derivation. [Schedules release](https://github.com/nflverse/nflverse-data/releases/tag/schedules) · [Lee Sharpe's nfldata](https://github.com/nflverse/nfldata) · [nflverse licensing](https://github.com/nflverse#licensing) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

nflverse documents schedule updates about every five minutes during the NFL season. The release asset updates automatically when the source changes. The local command bypasses the nflreadpy cache and records when the asset was fetched. [nflverse update schedule](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html#nflverse-gameschedule-data) · [Schedules release](https://github.com/nflverse/nflverse-data/releases/tag/schedules)

The CSV replay fixtures in `tests/fixtures/` project the source fields listed above from the asset retrieved at `2026-11-28T21:34:07Z`. They contain the 2022 season and selected rows covering old franchise codes, a postponed 2020 game, a missing historical kickoff time, and an upcoming game. Tests simulate incomplete scores and download failures using these rows.
