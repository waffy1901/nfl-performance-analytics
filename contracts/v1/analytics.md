# Local analytics models

`nfl-build-analytics` reads one [schedule manifest](schedules.md) and its referenced Parquet partitions. It stages `metrics.duckdb` and replaces the previous database after a successful build. Each build uses the results and statuses recorded at ingestion. Connect read-only and specify `ORDER BY` when querying for display.

## `team_game`

Each final regular-season game produces one row per team, keyed by `(season, franchise_id, game_id)`. Points include overtime and zero is a valid score. A partition with a final missing either score fails the build.

| Fields | DuckDB type | Definition |
| --- | --- | --- |
| `season`, `week` | `INTEGER` | NFL season and schedule week. A January game can belong to the previous NFL season. |
| `franchise_id`, `opponent_franchise_id`, `game_id` | `VARCHAR` | Stable franchise IDs and upstream game key. |
| `game_date` | `DATE` | Eastern game date. |
| `kickoff_at_utc` | `TIMESTAMP` | UTC kickoff, nullable when the source lacks a time. |
| `is_home` | `BOOLEAN` | Whether the schedule lists this franchise as the home team. |
| `game_number` | `BIGINT` | 1-based index of completed regular-season games for this franchise and season. Order by game date, kickoff time with missing times last on the same date, then game ID. |
| `points_for`, `points_against`, `point_differential` | `INTEGER` | Final team and opponent scores. Differential is points for minus points against. |
| `outcome` | `VARCHAR` | `W`, `L`, or `T`, based on the final scores. |
| `trailing_3_points_for`, `trailing_3_points_against` | `DOUBLE` | Mean over the current game and two preceding final games for that franchise and season. Null for games one and two. |

Byes and cancellations omitted by the source produce no rows. A listed postponed game enters the results once it has final scores. The updated kickoff determines where it falls in the trend.

## `team_season`

Each franchise on the regular-season schedule has a row keyed by `(season, franchise_id)`, including teams without a final result. For those teams, the record counts start at zero and points, win percentage, league rank, and final dates are null.

| Fields | DuckDB type | Definition |
| --- | --- | --- |
| `season` | `INTEGER` | NFL season. |
| `franchise_id`, `team_name` | `VARCHAR` | Stable franchise ID and name for this season. |
| `games_listed` | `BIGINT` | All regular-season games for the team in the normalized schedule. |
| `games_played`, `games_scheduled`, `games_unresolved` | `BIGINT` | Regular-season game counts by final, scheduled, and unresolved status. |
| `wins`, `losses`, `ties` | `BIGINT` | Counts of final results by outcome. |
| `win_percentage` | `DOUBLE` | `(wins + 0.5 × ties) / games_played` as a fraction from 0 to 1. |
| `points_for`, `points_against`, `point_differential` | `BIGINT` | Sum of final points for and against, and the difference between those totals. |
| `first_final_date`, `last_final_date` | `DATE` | Earliest and latest Eastern game dates with a final result. |
| `league_rank` | `BIGINT` | Descending rank by unrounded win percentage within the season. Equal percentages share a rank, with gaps after ties, as in `1, 1, 3`. |

## `schedule_sources`

One row per input `season` (`INTEGER`) records `source_url`, `input_sha256`, and `parquet_path` (`VARCHAR`), `retrieved_at_utc` (`TIMESTAMP`), and `game_count` (`BIGINT`). The count covers the whole input partition, including postseason rows. The schedule contract documents nflverse attribution and licensing.
