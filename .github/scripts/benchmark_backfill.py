"""Benchmark the 2016–2025 team-results backfill without staging a release."""

from pathlib import Path
from platform import platform, python_version
from tempfile import TemporaryDirectory
from time import perf_counter

import duckdb
from nfl_analytics.analytics import build_analytics
from nfl_analytics.schedule_ingest import ScheduleManifest, ingest_schedules
from nfl_analytics.snapshot import assemble_snapshot
from nfl_analytics.snapshot_contract import (
    GZIP_BUDGET,
    compressed_snapshot_size,
    content_id,
    encode_snapshot,
    validate_snapshot,
)

SEASONS = tuple(range(2016, 2026))


def analytics_keys(database: Path) -> tuple[list[tuple], list[tuple]]:
    with duckdb.connect(str(database), read_only=True) as connection:
        game_keys = connection.execute("""
            SELECT season, franchise_id, game_id
            FROM team_game ORDER BY season, franchise_id, game_id
        """).fetchall()
        team_keys = connection.execute("""
            SELECT season, franchise_id
            FROM team_season ORDER BY season, franchise_id
        """).fetchall()
    if len(game_keys) != len(set(game_keys)) or len(team_keys) != len(set(team_keys)):
        raise ValueError("Analytics keys contain duplicate records")
    return game_keys, team_keys


def verify_rerun(
    season: int, manifest: ScheduleManifest, schedule_dir: Path, database: Path
) -> float:
    key = str(season)
    entries = manifest["seasons"]
    path = schedule_dir / entries[key]["parquet_path"]
    original_file = path.stat()
    original_keys = analytics_keys(database)

    started = perf_counter()
    refreshed = ingest_schedules([season], schedule_dir)["seasons"]
    expected = entries | {
        key: entries[key] | {"retrieved_at": refreshed[key]["retrieved_at"]}
    }
    if refreshed != expected:
        raise ValueError("Rerun changed a schedule revision or partition reference")
    reused_file = path.stat()
    if (original_file.st_ino, original_file.st_mtime_ns) != (
        reused_file.st_ino,
        reused_file.st_mtime_ns,
    ):
        raise ValueError(f"Rerun rewrote the existing {season} Parquet partition")

    refreshed_database = build_analytics(schedule_dir, database.parent)
    if analytics_keys(refreshed_database) != original_keys:
        raise ValueError("Rerun changed the team_game or team_season keys")
    return perf_counter() - started


def run_benchmark(directory: Path, seasons: tuple[int, ...] = SEASONS) -> str:
    schedule_dir = directory / "schedules"
    analytics_dir = directory / "analytics"
    started = perf_counter()
    manifest = ingest_schedules(seasons, schedule_dir)
    ingestion_seconds = perf_counter() - started
    started = perf_counter()
    database = build_analytics(schedule_dir, analytics_dir)
    analytics_seconds = perf_counter() - started

    snapshot = assemble_snapshot(database, schedule_dir)
    combined_payload = encode_snapshot(snapshot)
    combined_size = compressed_snapshot_size(combined_payload)
    if combined_size <= GZIP_BUDGET:
        validate_snapshot(snapshot, combined_payload)
        headroom = GZIP_BUDGET - combined_size
        combined_result = f"The combined trial passed v1 validation with {headroom:,} bytes of headroom."
    else:
        overage = combined_size - GZIP_BUDGET
        combined_result = (
            f"The combined trial exceeds the gzip limit by {overage:,} bytes."
        )
    entries = manifest["seasons"]
    latest = max(seasons)
    replay_seconds = verify_rerun(latest, manifest, schedule_dir, database)
    replay = entries[str(latest)]

    report = [
        "### Team-results backfill benchmark",
        "",
        f"- Runner `{platform()}` with Python `{python_version()}`",
        f"- Source [nflverse schedule asset]({replay['source_url']})",
        f"- Source retrieved `{replay['retrieved_at']}`",
        f"- Initial schedule ingestion `{ingestion_seconds:.3f} s`",
        f"- Initial DuckDB transform `{analytics_seconds:.3f} s`",
        f"- {latest} rerun with DuckDB rebuild and key checks `{replay_seconds:.3f} s`",
        f"- Rerun reused `{replay['parquet_path']}` with unchanged revisions and stable, unique model keys.",
        "",
        "| Season | Schedule rows | Final regular games | Team-game rows | Team-season rows | Projected source SHA-256 | Gzip bytes |",
        "| ---: | ---: | ---: | ---: | ---: | --- | ---: |",
    ]
    totals = [0, 0, 0, 0]
    for coverage in reversed(snapshot["seasons"]):
        season = coverage["season"]
        teams = coverage["teams"]
        if any(team["games_scheduled"] or team["games_unresolved"] for team in teams):
            raise ValueError(
                f"Benchmark season {season} has outstanding regular-season games"
            )

        single_season = {**snapshot, "seasons": [coverage]}
        single_season["snapshot_id"] = content_id(single_season)
        payload = encode_snapshot(single_season)
        validate_snapshot(single_season, payload)
        gzip_size = compressed_snapshot_size(payload)

        game_rows = sum(len(team["games"]) for team in teams)
        counts = [
            entries[str(season)]["game_count"],
            game_rows // 2,
            game_rows,
            len(teams),
        ]
        count_cells = " | ".join(f"{count:,}" for count in counts)
        totals = [total + count for total, count in zip(totals, counts, strict=True)]
        report.append(
            f"| {season} | {count_cells} | `{coverage['source_revision']}` | {gzip_size:,} |"
        )
    total_cells = " | ".join(f"{count:,}" for count in totals)
    report.extend(
        [
            f"| **Combined trial** | {total_cells} | | **{combined_size:,}** |",
            "",
            f"Each single-season payload passed v1 validation, including the {GZIP_BUDGET:,}-byte gzip limit.",
            combined_result,
        ]
    )
    return "\n".join(report)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="nfl-backfill-benchmark-") as directory:
        print(run_benchmark(Path(directory)))
