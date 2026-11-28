# Dashboard snapshot

The static site and Python publisher share [snapshot.schema.json](snapshot.schema.json). The browser reads `/data/v1/snapshot.json` from the same deploy as the app. Each snapshot includes `schema_version` and `metric_definition_version`, both currently 1.

| Field | Meaning |
| --- | --- |
| `snapshot_id` | SHA-256 of the canonical snapshot content. |
| `generated_at` | UTC timestamp when the publisher built the JSON. |
| `source` | nflverse schedule asset URL, attribution to nflverse and Lee Sharpe's nfldata, and CC BY 4.0 license. The material is adapted through field selection, franchise mapping and regular-season aggregation. |
| `seasons` | Coverage and team analytics for each NFL season, newest first. |
| `source_revision` and `retrieved_at` | Projected schedule SHA-256 and the UTC retrieval time for that season. |
| `first_final_date` and `last_final_date` | Inclusive Eastern dates of included final games. Both are null before the first result. January games can belong to the preceding NFL season. |
| `stale_after` | If a scheduled or unresolved game remains, the Wednesday at 9 a.m. Eastern after the first Tuesday following its earliest game date. This allows 24 hours after the planned weekly refresh. Null once all listed regular-season games are final. |

Each season contains every franchise in stable ID order. The team metrics and game chronology match the [DuckDB definitions](analytics.md). Each team has a `games` array of completed regular-season scores in game number order. Scoring averages cover the latest three final games and are null for the first two games. A team awaiting its first final result has zero wins, losses and ties. Its points, differential, win percentage and rank remain null.

The publisher checks that the DuckDB models reconcile with the normalized partitions they read. Snapshot validation enforces the schema, complete league coverage, reciprocal matchups, aggregate metrics and the 128 KiB gzip budget (compression level 6). Against a published baseline, a candidate must retain final game IDs for overlapping seasons and preserve the size of the season window. Corrected scores are allowed.

The ID covers deterministic UTF-8 JSON with sorted object keys and no insignificant whitespace. The calculation excludes `snapshot_id` itself, `generated_at` and each season's `retrieved_at`. Re-fetching equivalent content retains the existing ID.

From the repository root, use these commands after building analytics. Both print the verified content ID.

```sh
uv run --locked --offline nfl-build-snapshot
uv run --locked --offline nfl-build-snapshot --check apps/web/public/data/v1/snapshot.json
```

Use `--database`, `--schedule-dir` and `--output` for isolated builds. Pass `--baseline path/to/published.json` to gate a candidate on the published dataset.
