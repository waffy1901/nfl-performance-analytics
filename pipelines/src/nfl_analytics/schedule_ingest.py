"""Fetch schedule data and publish the validated season partitions locally."""

import argparse
import json
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import sleep
from typing import TypedDict

import nflreadpy
import polars as pl
from nflreadpy.config import get_config, update_config

from .schedules import (
    normalize_games,
    project_schedule_fields,
    validate_season_coverage,
)
from .teams import FIRST_SEASON

SOURCE_URL = "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.parquet"
SCHEMA_VERSION = 1
DEFAULT_OUTPUT_DIR = Path("data/schedules/v1")
_SOURCE_LOCK = Lock()


class SeasonEntry(TypedDict):
    season: int
    source_url: str
    input_sha256: str
    retrieved_at: str
    parquet_path: str
    game_count: int


class ScheduleManifest(TypedDict):
    schema_version: int
    seasons: dict[str, SeasonEntry]


def _fetch_schedules(seasons: list[int]) -> pl.DataFrame:
    # nflreadpy shares its config and HTTP session within the process.
    with _SOURCE_LOCK:
        config = get_config()
        previous = {"cache_mode": config.cache_mode, "timeout": config.timeout}
        update_config(cache_mode="off", timeout=20)
        try:
            for delay in (1, 2):
                try:
                    return nflreadpy.load_schedules(seasons=seasons)
                except ConnectionError:
                    sleep(delay)
            return nflreadpy.load_schedules(seasons=seasons)
        except ConnectionError as error:
            raise RuntimeError(
                f"Could not download {SOURCE_URL} after 3 attempts"
            ) from error
        finally:
            update_config(**previous)


def _digest(frame: pl.DataFrame) -> str:
    return sha256(frame.write_json().encode("utf-8")).hexdigest()


def read_schedule_manifest(path: Path) -> ScheduleManifest:
    """Read a published schedule manifest and check its version."""
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != SCHEMA_VERSION
        or not isinstance(manifest.get("seasons"), dict)
    ):
        raise ValueError(f"Unsupported schedule manifest at {path}")
    return manifest


def _validate_replacement(
    previous: pl.DataFrame, candidate: pl.DataFrame, season: int
) -> None:
    previous_finals = set(previous.filter(pl.col("status") == "final")["game_id"])
    candidate_finals = set(candidate.filter(pl.col("status") == "final")["game_id"])
    lost_finals = sorted(previous_finals - candidate_finals)
    if lost_finals:
        raise ValueError(
            f"Season {season} lost a previously final result for {lost_finals[0]}"
        )

    candidate_counts = Counter(candidate["game_type"])
    for game_type, count in Counter(previous["game_type"]).items():
        if candidate_counts[game_type] < count:
            raise ValueError(
                f"Season {season} lost {game_type} games from the previous snapshot"
            )


def _ingest_locked(seasons: list[int], output_dir: Path) -> ScheduleManifest:
    manifest_path = output_dir / "manifest.json"
    try:
        manifest = read_schedule_manifest(manifest_path)
    except FileNotFoundError:
        manifest = {"schema_version": SCHEMA_VERSION, "seasons": {}}
    source = _fetch_schedules(seasons)
    retrieved_at = datetime.now(UTC)
    rows = project_schedule_fields(source)
    observed = sorted(set(rows["season"]))
    if observed != seasons:
        raise ValueError(f"Requested seasons {seasons}, received {observed}")

    with TemporaryDirectory(dir=output_dir, prefix=".staging-") as staging:
        staged_files = []
        for season in seasons:
            season_rows = rows.filter(pl.col("season") == season)
            games = normalize_games(season_rows, season, as_of=retrieved_at)
            validate_season_coverage(games, season, as_of=retrieved_at)

            previous = manifest["seasons"].get(str(season))
            if previous is not None:
                previous_path = output_dir / previous["parquet_path"]
                previous_games = pl.read_parquet(previous_path, hive_partitioning=False)
                _validate_replacement(previous_games, games, season)

            relative_path = Path(f"season={season}") / f"{_digest(games)}.parquet"
            destination = output_dir / relative_path
            if not destination.is_file():
                staged_path = Path(staging) / f"{season}.parquet"
                games.write_parquet(staged_path)
                staged_files.append((staged_path, destination))

            manifest["seasons"][str(season)] = {
                "season": season,
                "source_url": SOURCE_URL,
                "input_sha256": _digest(season_rows),
                "retrieved_at": retrieved_at.isoformat(),
                "parquet_path": relative_path.as_posix(),
                "game_count": games.height,
            }

        staged_manifest = Path(staging) / manifest_path.name
        staged_manifest.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        for staged_path, destination in staged_files:
            destination.parent.mkdir(exist_ok=True)
            staged_path.replace(destination)
        # Readers see the whole batch only after every referenced file is ready.
        staged_manifest.replace(manifest_path)
    return manifest


def ingest_schedules(
    seasons: Iterable[int], output_dir: Path = DEFAULT_OUTPUT_DIR
) -> ScheduleManifest:
    """Refresh selected seasons without exposing partial batches to readers."""
    requested = sorted(set(seasons))
    if not requested or any(not FIRST_SEASON <= season < 9999 for season in requested):
        raise ValueError(f"Specify one or more NFL seasons from {FIRST_SEASON} onward")
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / ".ingest.lock").open("a") as lock:
        try:
            flock(lock, LOCK_EX | LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(
                f"Schedule ingestion is already running in {output_dir}"
            ) from error
        return _ingest_locked(requested, output_dir)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest nflverse schedules as local season Parquet files."
    )
    parser.add_argument(
        "--season",
        type=int,
        action="append",
        required=True,
        help="NFL season, repeat to select more",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for the schedule manifest",
    )
    args = parser.parse_args()
    try:
        manifest = ingest_schedules(args.season, args.output_dir)
    except (OSError, RuntimeError, ValueError, pl.exceptions.PolarsError) as error:
        parser.exit(1, f"Schedule ingestion failed. {error}\n")
    for season in sorted(set(args.season)):
        entry = manifest["seasons"][str(season)]
        print(f"{season}  {entry['game_count']} games  {entry['parquet_path']}")
    print(f"Manifest written to {args.output_dir / 'manifest.json'}")
