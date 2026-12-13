"""Backfill completed NFL seasons and stage the static archive."""

import argparse
import json
import os
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import file_digest, sha256
from http.client import HTTPException
from pathlib import Path
from shutil import copyfile, copyfileobj
from tempfile import TemporaryDirectory
from time import monotonic, process_time, sleep
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import duckdb
import polars as pl

from .history_contract import (
    DEFAULT_OUTPUT,
    DEFAULT_SEASONS,
    MAX_ARCHIVE_SEASONS,
    SCHEMA_VERSION,
    check_archive,
    gzip_size,
    last_regular_week,
    passing_replay_path,
    read_history_season,
    season_assets,
    season_entry,
    season_path,
    source_urls,
    validate_replacement,
)
from .history_models import (
    add_efficiency,
    build_season_models,
    passing_replay_frames,
    season_payload,
)
from .snapshot_contract import encode_snapshot
from .teams import FIRST_SEASON

DEFAULT_OUTPUT_DIR = Path("data/history/v1")
SEASON_FILES = {
    "player_game.parquet",
    "player_season.parquet",
    "team_game.parquet",
    "team_season.parquet",
    "season.json",
}


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def _acquire_source(
    url: str, directory: Path, source_dir: Path | None
) -> tuple[Path, dict]:
    destination = directory / url.rsplit("/", 1)[1]
    if source_dir is not None:
        copyfile(source_dir / destination.name, destination)
    else:
        for attempt in range(3):
            try:
                with (
                    urlopen(url, timeout=20) as response,
                    destination.open("wb") as file,
                ):
                    copyfileobj(response, file)
                break
            except (URLError, TimeoutError, HTTPException) as error:
                if attempt == 2 or (
                    isinstance(error, HTTPError)
                    and error.code not in (429, 500, 502, 503, 504)
                ):
                    raise RuntimeError(f"Could not download {url}: {error}") from error
                sleep(attempt + 1)
    return destination, {
        "url": url,
        "sha256": _sha256(destination),
        "bytes": destination.stat().st_size,
        "read_at": datetime.now(UTC).isoformat(),
    }


def _read_checkpoint(root: Path, season: int) -> tuple[dict, dict] | None:
    try:
        checkpoint = json.loads((root / "manifest.json").read_bytes())
    except FileNotFoundError:
        return None
    revision = checkpoint["revision"]
    files = checkpoint["files"]
    if (
        checkpoint["schema_version"] != SCHEMA_VERSION
        or checkpoint["season"] != season
        or re.fullmatch("[0-9a-f]{64}", revision) is None
        or files.keys() != SEASON_FILES
    ):
        raise ValueError(f"Invalid checkpoint in {root}")
    for filename, info in files.items():
        if _sha256(root / revision / filename) != info["sha256"]:
            raise ValueError(f"Checkpoint checksum mismatch for {filename} in {root}")
    summary = json.loads((root / revision / "season.json").read_bytes())
    if summary["season"] != season:
        raise ValueError(f"Invalid archive season in {root}")
    if "player_efficiency" not in summary:
        # Older checkpoints already contain the raw totals. Keep them immutable.
        add_efficiency(
            summary,
            pl.read_parquet(root / revision / "team_game.parquet"),
            pl.read_parquet(root / revision / "player_season.parquet"),
        )
    return checkpoint, summary


def _write_season(
    season: int, paths: dict[str, Path], sources: dict, root: Path
) -> tuple[dict, dict]:
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root, prefix=".working-") as temporary:
        staging = Path(temporary)
        partition = staging / "partition"
        partition.mkdir()
        tables, unidentified, schedule_digest = build_season_models(
            season, paths, partition, datetime.now(UTC)
        )
        for table, frame in tables.items():
            frame.write_parquet(partition / f"{table}.parquet", statistics=True)
        summary = {
            "schema_version": SCHEMA_VERSION,
            "season": season,
            "sources": {
                key: {"url": source["url"], "sha256": source["sha256"]}
                for key, source in sources.items()
            },
            **season_payload(tables),
        }
        summary["sources"]["schedules"]["sha256"] = schedule_digest
        payload = encode_snapshot(summary)
        read_history_season(payload)
        (partition / "season.json").write_bytes(payload)
        files = {
            path.name: {"sha256": _sha256(path), "bytes": path.stat().st_size}
            for path in sorted(partition.iterdir())
        }
        revision = sha256(encode_snapshot(files)).hexdigest()
        checkpoint = {
            "schema_version": SCHEMA_VERSION,
            "season": season,
            "revision": revision,
            "sources": sources,
            "files": files,
            "rows": {table: frame.height for table, frame in tables.items()},
            "unidentified_player_rows": unidentified,
            "unrated_plays": sum(
                team["eligible_plays"] - team["rated_plays"]
                for team in summary["teams"]
            ),
        }
        manifest = staging / "manifest.json"
        manifest.write_bytes(encode_snapshot(checkpoint))
        destination = root / revision
        if destination.exists():
            # A process can stop after making a complete revision visible.
            if any(
                _sha256(destination / name) != info["sha256"]
                for name, info in files.items()
            ):
                raise ValueError(f"Existing partition failed its checksum in {root}")
        else:
            partition.replace(destination)
        manifest.replace(root / "manifest.json")
    return checkpoint, summary


def _report(lines: list[str]) -> None:
    message = "\n".join(lines)
    print(message, flush=True)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as file:
            print(message, file=file)


def _stage_archive(
    summaries: list[tuple[dict, bytes]],
    output: Path,
    baseline: Path | None,
    *,
    preserve_baseline: bool = False,
) -> list[str]:
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".history-") as staging:
        index = Path(staging) / output.name
        history = index.parent / "history"
        history.mkdir()
        entries = []
        sizes = []
        previous = check_archive(baseline) if baseline is not None else None
        if preserve_baseline and baseline is not None and previous is not None:
            for entry in previous["seasons"]:
                for path in season_assets(baseline, entry):
                    copyfile(path, history / path.name)
                entries.append(entry)
                sizes.append(gzip_size(season_path(index, entry).read_bytes()))
        for summary, replay in summaries:
            payload = encode_snapshot(summary)
            entry = season_entry(summary, payload)
            entry["passing_replay_sha256"] = sha256(replay).hexdigest()
            entries.append(entry)
            season_path(index, entry).write_bytes(payload)
            passing_replay_path(index, entry).write_bytes(replay)
            sizes.append(gzip_size(payload))
        entries.sort(key=lambda entry: entry["season"], reverse=True)
        payload = encode_snapshot(
            {"schema_version": SCHEMA_VERSION, "seasons": entries}
        )
        index.write_bytes(payload)
        candidate = check_archive(index)
        if previous is not None:
            validate_replacement(previous, candidate)
        destination = output.parent / "history"
        destination.mkdir(exist_ok=True)
        for entry in entries:
            for source, checksum in season_assets(index, entry).items():
                path = destination / source.name
                if not path.is_file() or _sha256(path) != checksum:
                    source.replace(path)
        index.replace(output)
    return [
        "",
        f"Staged {len(entries)} seasons. Index {len(payload):,} bytes · gzip {gzip_size(payload):,} bytes.",
        f"Season payloads {min(sizes):,}–{max(sizes):,} gzip bytes · {sum(sizes):,} gzip bytes total.",
        f"Index SHA-256 `{sha256(payload).hexdigest()}`.",
    ]


def backfill(
    seasons: Iterable[int],
    output_dir: Path,
    output: Path,
    *,
    source_dir: Path | None = None,
    refresh: bool = False,
    baseline: Path | None = None,
    preserve_baseline: bool = False,
) -> None:
    """Commit each season independently and stage JSON after the whole selection passes."""
    requested = sorted(set(seasons))
    if not 1 <= len(requested) <= MAX_ARCHIVE_SEASONS or not all(
        FIRST_SEASON <= year < 9999 for year in requested
    ):
        raise ValueError(
            f"Select 1 to {MAX_ARCHIVE_SEASONS} completed NFL seasons from {FIRST_SEASON} onward"
        )
    if preserve_baseline:
        if baseline is None:
            raise ValueError("Appending a season requires a verified archive baseline")
        published = check_archive(baseline)["seasons"]
        if requested[0] <= published[0]["season"]:
            raise ValueError(
                "Appended seasons must be newer than the published archive"
            )
        if len(published) + len(requested) > MAX_ARCHIVE_SEASONS:
            raise ValueError(
                f"The archive supports up to {MAX_ARCHIVE_SEASONS} seasons"
            )
    output_dir.mkdir(parents=True, exist_ok=True)
    started, cpu_started = monotonic(), process_time()
    lines = [
        "### Historical backfill",
        "",
        "| Season | Result | Input bytes read | Partition bytes | Player games | Player seasons | Team games | Unidentified rows | Unrated plays | Seconds |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    summaries = []
    shared_schedule = None
    season = None
    try:
        with (
            (output_dir / ".history.lock").open("a") as lock,
            TemporaryDirectory(dir=output_dir, prefix=".sources-") as temporary,
        ):
            try:
                flock(lock, LOCK_EX | LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError(
                    f"A historical backfill is already running in {output_dir}"
                ) from error
            for season in requested:
                season_start = monotonic()
                root = output_dir / f"season={season}"
                previous = _read_checkpoint(root, season)
                input_bytes, result = 0, "Resumed"
                if previous is not None and not refresh:
                    checkpoint, summary = previous
                else:
                    paths, sources = {}, {}
                    with TemporaryDirectory(
                        dir=temporary, prefix=f"{season}-"
                    ) as season_temp:
                        for key, url in source_urls(season).items():
                            if key == "schedules":
                                if shared_schedule is None:
                                    shared_schedule = _acquire_source(
                                        url, Path(temporary), source_dir
                                    )
                                    input_bytes += shared_schedule[1]["bytes"]
                                paths[key], sources[key] = shared_schedule
                            else:
                                paths[key], sources[key] = _acquire_source(
                                    url, Path(season_temp), source_dir
                                )
                                input_bytes += sources[key]["bytes"]
                        if previous is not None and all(
                            info["sha256"] == previous[0]["sources"][key]["sha256"]
                            for key, info in sources.items()
                        ):
                            checkpoint, summary = previous
                            result = "Unchanged"
                        else:
                            checkpoint, summary = _write_season(
                                season, paths, sources, root
                            )
                            result = "Built"
                player_games = root / checkpoint["revision"] / "player_game.parquet"
                replay = encode_snapshot(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "season": season,
                        "weeks": passing_replay_frames(
                            player_games, last_regular_week(summary)
                        ),
                    }
                )
                summaries.append((summary, replay))
                counts = checkpoint["rows"]
                lines.append(
                    f"| {season} | {result} | {input_bytes:,} | "
                    f"{sum(file['bytes'] for file in checkpoint['files'].values()):,} | "
                    f"{counts['player_game']:,} | {counts['player_season']:,} | {counts['team_game']:,} | "
                    f"{checkpoint['unidentified_player_rows']:,} | {checkpoint['unrated_plays']:,} | "
                    f"{monotonic() - season_start:.2f} |"
                )
                season = None

            lines.extend(
                _stage_archive(
                    summaries, output, baseline, preserve_baseline=preserve_baseline
                )
            )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RuntimeError,
        duckdb.Error,
        pl.exceptions.PolarsError,
    ):
        location = f"season {season}" if season is not None else "archive staging"
        lines.extend(["", f"Failed during {location}. See the error in the run log."])
        raise
    finally:
        lines.append(
            f"Wall {monotonic() - started:.2f} s · CPU {process_time() - cpu_started:.2f} s."
        )
        _report(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--season", type=int, action="append", help="Repeat to select completed seasons"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Checkpoint directory",
    )
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT, help="Static JSON destination"
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        help="Read local copies of the upstream Parquet files",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Recheck source assets for selected seasons",
    )
    parser.add_argument(
        "--baseline", type=Path, help="Previously published history JSON"
    )
    parser.add_argument(
        "--append",
        action="store_true",
        help="Build only the selected newer seasons and retain the baseline files",
    )
    parser.add_argument(
        "--check", type=Path, metavar="PATH", help="Validate an existing archive"
    )
    args = parser.parse_args()
    if args.append and (
        not args.season or args.baseline is None or args.check is not None
    ):
        parser.error(
            "--append requires --season and --baseline, and cannot use --check"
        )
    try:
        if args.check is not None:
            candidate = check_archive(args.check)
            if args.baseline is not None:
                validate_replacement(check_archive(args.baseline), candidate)
        else:
            backfill(
                args.season or DEFAULT_SEASONS,
                args.output_dir,
                args.output,
                source_dir=args.source_dir,
                refresh=args.refresh,
                baseline=args.baseline,
                preserve_baseline=args.append,
            )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RuntimeError,
        duckdb.Error,
        pl.exceptions.PolarsError,
    ) as error:
        parser.exit(1, f"Historical backfill failed. {error}\n")


if __name__ == "__main__":
    main()
