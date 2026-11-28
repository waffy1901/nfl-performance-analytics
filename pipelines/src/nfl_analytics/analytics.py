"""Build the local DuckDB models from a published schedule manifest."""

import argparse
from fcntl import LOCK_EX, LOCK_NB, flock
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from .schedule_ingest import DEFAULT_OUTPUT_DIR as DEFAULT_SCHEDULE_DIR
from .schedule_ingest import read_schedule_manifest

DEFAULT_OUTPUT_DIR = Path("data/analytics/v1")


def _load_schedules(database: duckdb.DuckDBPyConnection, schedule_dir: Path) -> None:
    schedule_dir = schedule_dir.resolve()
    sources = read_schedule_manifest(schedule_dir / "manifest.json")["seasons"]
    if not sources:
        raise ValueError("The schedule manifest has no seasons")

    database.execute("""
        CREATE TABLE schedule_sources (
            season INTEGER PRIMARY KEY,
            source_url VARCHAR NOT NULL,
            input_sha256 VARCHAR NOT NULL,
            retrieved_at_utc TIMESTAMP NOT NULL,
            parquet_path VARCHAR NOT NULL,
            game_count BIGINT NOT NULL
        )
    """)
    paths = []
    for key, source in sorted(sources.items()):
        season = source["season"]
        relative_path = Path(source["parquet_path"])
        path = (schedule_dir / relative_path).resolve()
        if (
            str(season) != key
            or relative_path.is_absolute()
            or not path.is_relative_to(schedule_dir)
        ):
            raise ValueError(f"Invalid schedule manifest entry for season {key}")
        if not path.is_file():
            raise FileNotFoundError(f"Schedule partition is missing at {path}")

        count, unique_ids, wrong_season, missing_scores = database.execute(
            """
            SELECT count(*), count(DISTINCT game_id),
                   count(*) FILTER (WHERE season IS DISTINCT FROM ?),
                   count(*) FILTER (
                       WHERE status = 'final' AND (away_score IS NULL OR home_score IS NULL)
                   )
            FROM read_parquet(?, hive_partitioning = false)
            """,
            [season, str(path)],
        ).fetchone()
        if (
            count == 0
            or count != source["game_count"]
            or count != unique_ids
            or wrong_season
        ):
            raise ValueError(
                f"Schedule partition for {season} has invalid games or coverage"
            )
        if missing_scores:
            raise ValueError(
                f"Schedule partition for {season} has a final without both scores"
            )

        database.execute(
            """
            INSERT INTO schedule_sources
            VALUES (?, ?, ?, make_timestamp(epoch_us(?::TIMESTAMPTZ)), ?, ?)
            """,
            [
                season,
                source["source_url"],
                source["input_sha256"],
                source["retrieved_at"],
                source["parquet_path"],
                count,
            ],
        )
        paths.append(str(path))

    database.execute(
        """
        CREATE TEMP TABLE schedules AS
        SELECT * FROM read_parquet(?, hive_partitioning = false)
        """,
        [paths],
    )


def build_analytics(
    schedule_dir: Path = DEFAULT_SCHEDULE_DIR, output_dir: Path = DEFAULT_OUTPUT_DIR
) -> Path:
    """Build both models and publish them together after the database closes."""
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / "metrics.duckdb"
    sql = Path(__file__).with_name("team_metrics.sql").read_text(encoding="utf-8")

    with (output_dir / ".analytics.lock").open("a") as lock:
        try:
            flock(lock, LOCK_EX | LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(
                f"Analytics build is already running in {output_dir}"
            ) from error

        with TemporaryDirectory(dir=output_dir, prefix=".staging-") as staging:
            candidate = Path(staging) / output.name
            with duckdb.connect(str(candidate)) as database:
                _load_schedules(database, schedule_dir)
                database.execute(sql)
            candidate.replace(output)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build local DuckDB analytics from normalized NFL schedules."
    )
    parser.add_argument("--schedule-dir", type=Path, default=DEFAULT_SCHEDULE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    try:
        output = build_analytics(args.schedule_dir, args.output_dir)
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        duckdb.Error,
    ) as error:
        parser.exit(1, f"Analytics build failed. {error}\n")
    print(f"Analytics written to {output}")
