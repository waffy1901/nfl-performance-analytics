"""Stage validated NFL data and measure the static export before publication."""

import argparse
import os
from datetime import UTC, datetime
from pathlib import Path
from shutil import copyfile, copytree
from time import monotonic

from netlify_release import (
    HISTORY_PATH,
    SNAPSHOT_PATH,
    digest,
    homepage_fingerprint,
    release_seasons,
    report_stage,
    write_github_file,
)
from nfl_analytics.analytics import build_analytics
from nfl_analytics.history import DEFAULT_OUTPUT_DIR as HISTORY_CHECKPOINTS
from nfl_analytics.history import backfill
from nfl_analytics.history_contract import (
    DEFAULT_SEASONS,
    INDEX_GZIP_BUDGET,
    REPLAY_GZIP_BUDGET,
    SEASON_GZIP_BUDGET,
    check_archive,
    gzip_size,
    passing_replay_path,
    season_path,
)
from nfl_analytics.schedule_ingest import ScheduleManifest, ingest_schedules
from nfl_analytics.snapshot import build_snapshot
from nfl_analytics.snapshot_contract import GZIP_BUDGET, read_snapshot

PUBLIC = Path("apps/web/public")
FRONTEND_GZIP_BUDGET = 256 * 1024


def summary(line: str) -> None:
    write_github_file("GITHUB_STEP_SUMMARY", line)


def report_coverage(snapshot: dict, manifest: ScheduleManifest | None) -> None:
    summary("\n### Regular-season coverage\n")
    summary(f"Source [nflverse schedules]({snapshot['source']['url']}).\n")
    summary(
        "| Season | Input rows¹ | Team-season rows | Team-game rows | Final | "
        "Scheduled | Unresolved | Latest final (ET) | Delay warning (UTC) |"
    )
    summary("|---|---:|---:|---:|---:|---:|---:|---|---|")
    for season in snapshot["seasons"]:
        teams = season["teams"]
        rows = sum(len(team["games"]) for team in teams)
        scheduled = sum(team["games_scheduled"] for team in teams) // 2
        unresolved = sum(team["games_unresolved"] for team in teams) // 2
        inputs = (
            manifest["seasons"][str(season["season"])]["game_count"]
            if manifest
            else "—"
        )
        warning = season["stale_after"]
        if warning and datetime.now(UTC) > datetime.fromisoformat(warning):
            warning = f"**Delayed** since {warning}"
        summary(
            f"| {season['season']} | {inputs} | {len(teams)} | {rows} | {rows // 2} | "
            f"{scheduled} | {unresolved} | {season['last_final_date'] or '—'} | {warning or '—'} |"
        )
    summary(
        "\n¹ Input rows include postseason games when present. Reused snapshots have no new input rows.\n"
    )
    for season in snapshot["seasons"]:
        summary(
            f"- {season['season']} source revision `{season['source_revision']}`, "
            f"retrieved `{season['retrieved_at']}`"
        )
    summary("")


def stage_release(
    mode: str,
    baseline: Path | None,
    history_baseline: Path | None,
    *,
    history_season: int | None = None,
) -> None:
    if mode not in {"bootstrap", "refresh", "app-only", "history"}:
        raise ValueError(f"Unknown release mode {mode!r}")
    if history_season is not None and mode != "history":
        raise ValueError("A history season requires history release mode")
    snapshot_file = PUBLIC / SNAPSHOT_PATH
    history_file = PUBLIC / HISTORY_PATH
    live_snapshot = None
    if baseline is not None:
        with report_stage("Validate the live snapshot"):
            live_snapshot = read_snapshot(baseline)
    baseline_id = live_snapshot["snapshot_id"] if live_snapshot else ""
    summary(f"- Previous snapshot `{baseline_id or 'none'}`")

    manifest = None
    if mode in {"app-only", "history"}:
        with report_stage("Carry forward the live snapshot"):
            if baseline is None or live_snapshot is None:
                raise ValueError(f"{mode} requires a verified live snapshot")
            snapshot_file.parent.mkdir(parents=True, exist_ok=True)
            copyfile(baseline, snapshot_file)
        snapshot = live_snapshot
    else:
        with report_stage("Ingest and validate schedule partitions"):
            manifest = ingest_schedules(release_seasons(datetime.now(UTC)))
        with report_stage("Build analytics"):
            database = build_analytics()
        with report_stage("Validate the candidate snapshot"):
            build_snapshot(database, output=snapshot_file, baseline=baseline)
            snapshot = read_snapshot(snapshot_file)
    snapshot_id = snapshot["snapshot_id"]
    summary(f"- Candidate snapshot `{snapshot_id}`")
    report_coverage(snapshot, manifest)

    history_digest = ""
    unchanged = None
    if mode == "history":
        with report_stage("Build and validate the candidate archive"):
            if history_season is not None:
                seasons = (history_season,)
            elif history_baseline is not None:
                seasons = tuple(
                    entry["season"]
                    for entry in check_archive(history_baseline)["seasons"]
                )
            else:
                seasons = DEFAULT_SEASONS
            backfill(
                seasons,
                HISTORY_CHECKPOINTS,
                history_file,
                baseline=history_baseline,
                preserve_baseline=history_season is not None,
            )
            history_digest = digest(history_file.read_bytes())
        if history_baseline is not None and history_digest == digest(
            history_baseline.read_bytes()
        ):
            unchanged = "the archive index"
    elif history_baseline is not None:
        with report_stage("Validate and carry forward the live archive"):
            check_archive(history_baseline)
            copytree(history_baseline.parent, history_file.parent, dirs_exist_ok=True)
            history_digest = digest(history_file.read_bytes())
    if mode == "refresh" and snapshot_id == baseline_id:
        unchanged = "the snapshot ID"

    summary(f"\n- Candidate history index SHA-256 `{history_digest or 'none'}`")
    if unchanged:
        summary(f"- **Decision** Skip publish because {unchanged} is unchanged.")
    else:
        summary("- **Decision** Publish after the static export checks pass.")
    for name, value in {
        "publish": "false" if unchanged else "true",
        "snapshot_id": snapshot_id,
        "snapshot_digest": digest(snapshot_file.read_bytes()),
        "history_digest": history_digest,
    }.items():
        write_github_file("GITHUB_OUTPUT", f"{name}={value}")


def check_export(root: Path) -> None:
    assets = [
        file
        for file in (root / "_next/static").rglob("*")
        if file.is_file() and file.suffix in {".js", ".css"}
    ]
    if not any(file.suffix == ".js" for file in assets):
        raise ValueError("The static export contains no frontend JavaScript")
    snapshot = (root / SNAPSHOT_PATH).read_bytes()
    measurements = [
        (
            f"Frontend JS and CSS ({len(assets)} files)",
            sum(gzip_size(f.read_bytes()) for f in assets),
            FRONTEND_GZIP_BUDGET,
        ),
        ("Dashboard snapshot", gzip_size(snapshot), GZIP_BUDGET),
    ]
    history = root / HISTORY_PATH
    if history.is_file():
        index = check_archive(history)
        measurements.append(
            ("Archive index", gzip_size(history.read_bytes()), INDEX_GZIP_BUDGET)
        )
        for entry in index["seasons"]:
            size = gzip_size(season_path(history, entry).read_bytes())
            measurements.append(
                (f"Archive season {entry['season']}", size, SEASON_GZIP_BUDGET)
            )
            if "passing_replay_sha256" in entry:
                size = gzip_size(passing_replay_path(history, entry).read_bytes())
                measurements.append(
                    (f"Passing replay {entry['season']}", size, REPLAY_GZIP_BUDGET)
                )

    lines = [
        "\n### Static export budgets\n",
        "| Asset | Gzip bytes | Limit (bytes) |",
        "|---|---:|---:|",
    ]
    lines.extend(
        f"| {name} | {total:,} | {limit:,} |" for name, total, limit in measurements
    )
    report = "\n".join(lines) + "\n"
    summary(report)
    print(report)
    exceeded = [name for name, total, limit in measurements if total > limit]
    if exceeded:
        raise ValueError(f"Gzip budget exceeded for {', '.join(exceeded)}")
    fingerprint = homepage_fingerprint((root / "index.html").read_bytes())
    if not fingerprint:
        raise ValueError("The exported homepage references no versioned app assets")
    write_github_file("GITHUB_OUTPUT", f"app_fingerprint={fingerprint}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    stage = commands.add_parser("stage")
    stage.add_argument("baseline", type=Path)
    stage.add_argument("history_baseline", type=Path)
    stage.add_argument("--history-season", type=int)
    commands.add_parser("check-export").add_argument("root", type=Path)
    args = parser.parse_args()
    if args.command == "check-export":
        with report_stage("Check the static export budgets"):
            check_export(args.root)
    else:
        started = monotonic()
        try:
            stage_release(
                os.environ["RELEASE_MODE"],
                args.baseline if os.environ["BASELINE_DIGEST"] else None,
                args.history_baseline
                if os.environ["HISTORY_BASELINE_DIGEST"]
                else None,
                history_season=args.history_season,
            )
        finally:
            summary(f"- Stage runtime {monotonic() - started:.2f} s.")


if __name__ == "__main__":
    main()
