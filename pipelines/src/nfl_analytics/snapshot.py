"""Publish the league dashboard dataset from a built DuckDB analytics database."""

import argparse
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import polars as pl

from .analytics import DEFAULT_OUTPUT_DIR as DEFAULT_ANALYTICS_DIR
from .schedule_ingest import DEFAULT_OUTPUT_DIR as DEFAULT_SCHEDULE_DIR
from .schedule_ingest import SOURCE_URL
from .schedules import EASTERN, validate_season_coverage
from .snapshot_contract import (
    content_id,
    encode_snapshot,
    read_snapshot,
    validate_replacement,
    validate_snapshot,
)

DEFAULT_DATABASE = DEFAULT_ANALYTICS_DIR / "metrics.duckdb"
DEFAULT_OUTPUT = Path("apps/web/public/data/v1/snapshot.json")


def _rows(database: duckdb.DuckDBPyConnection, query: str) -> list[dict]:
    result = database.execute(query)
    names = [column[0] for column in result.description]
    return [dict(zip(names, row, strict=True)) for row in result.fetchall()]


def _timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _freshness_deadline(earliest_game: date) -> str:
    days_to_tuesday = (1 - earliest_game.weekday()) % 7 or 7
    refresh = datetime.combine(
        earliest_game + timedelta(days=days_to_tuesday), time(9), EASTERN
    )
    return _timestamp(refresh + timedelta(hours=24))


def _coverage(
    source: dict, teams: list[dict], schedule_dir: Path, retrieved_at: datetime
) -> dict:
    season = source["season"]
    relative_path = Path(source["parquet_path"])
    path = (schedule_dir / relative_path).resolve()
    if relative_path.is_absolute() or not path.is_relative_to(schedule_dir):
        raise ValueError(
            f"Schedule partition for season {season} is outside {schedule_dir}"
        )

    games = pl.read_parquet(path, hive_partitioning=False)
    if (
        games.height != source["game_count"]
        or games["game_id"].n_unique() != games.height
        or set(games["season"]) != {season}
    ):
        raise ValueError(
            f"Schedule partition for season {season} disagrees with analytics provenance"
        )
    validate_season_coverage(games, season, as_of=retrieved_at)

    scheduled = Counter()
    unresolved = Counter()
    finals = {}
    pending_dates = []
    final_dates = []
    for game in games.filter(pl.col("game_type") == "REG").iter_rows(named=True):
        away = game["away_franchise_id"]
        home = game["home_franchise_id"]
        game_date = game["game_date"]
        match game["status"]:
            case "final":
                day = game_date.isoformat()
                final_dates.append(day)
                finals[game["game_id"]] = (
                    away,
                    home,
                    day,
                    game["week"],
                    game["away_score"],
                    game["home_score"],
                )
                continue
            case "scheduled":
                scheduled.update((away, home))
            case "unresolved":
                unresolved.update((away, home))
            case status:
                raise ValueError(f"Unknown status {status!r} for {game['game_id']}")
        pending_dates.append(game_date)

    modeled_finals = {
        game["game_id"]: (
            game["opponent_franchise_id"],
            team["franchise_id"],
            game["game_date"],
            game["week"],
            game["points_against"],
            game["points_for"],
        )
        for team in teams
        for game in team["games"]
        if game["is_home"]
    }
    if modeled_finals != finals or any(
        team["games_scheduled"] != scheduled[team["franchise_id"]]
        or team["games_unresolved"] != unresolved[team["franchise_id"]]
        for team in teams
    ):
        raise ValueError(f"Analytics and schedule results disagree for season {season}")

    return {
        "first_final_date": min(final_dates, default=None),
        "last_final_date": max(final_dates, default=None),
        "stale_after": _freshness_deadline(min(pending_dates))
        if pending_dates
        else None,
    }


def _seasons(database_path: Path, schedule_dir: Path) -> list[dict]:
    games_by_team = defaultdict(list)
    teams_by_season = defaultdict(list)
    with duckdb.connect(str(database_path), read_only=True) as database:
        games = _rows(
            database,
            """
            SELECT season, franchise_id, game_id, game_number, week,
                   game_date::VARCHAR AS game_date, opponent_franchise_id, is_home,
                   points_for, points_against, trailing_3_points_for, trailing_3_points_against
            FROM team_game
            ORDER BY season, franchise_id, game_number
        """,
        )
        teams = _rows(
            database,
            """
            SELECT season, franchise_id, team_name, games_listed, games_played,
                   games_scheduled, games_unresolved, wins, losses, ties,
                   win_percentage, points_for, points_against, point_differential, league_rank
            FROM team_season
            ORDER BY season, franchise_id
        """,
        )
        sources = _rows(
            database,
            """
            SELECT season, source_url, input_sha256, retrieved_at_utc, parquet_path, game_count
            FROM schedule_sources
            ORDER BY season DESC
        """,
        )

    for game in games:
        key = game.pop("season"), game.pop("franchise_id")
        games_by_team[key].append(game)
    for team in teams:
        season = team.pop("season")
        team["games"] = games_by_team.pop((season, team["franchise_id"]), [])
        teams_by_season[season].append(team)
    if games_by_team:
        raise ValueError(
            "Analytics found game results without a matching team and season"
        )

    seasons = []
    for source in sources:
        season = source["season"]
        if source["source_url"] != SOURCE_URL:
            raise ValueError(f"Unrecognized schedule source for season {season}")
        retrieved_at = source["retrieved_at_utc"].replace(tzinfo=UTC)
        season_teams = teams_by_season.pop(season, [])
        seasons.append(
            {
                "season": season,
                "source_revision": source["input_sha256"],
                "retrieved_at": _timestamp(retrieved_at),
                **_coverage(source, season_teams, schedule_dir, retrieved_at),
                "teams": season_teams,
            }
        )
    if teams_by_season:
        raise ValueError("Analytics found teams without a matching schedule partition")
    return seasons


def assemble_snapshot(
    database_path: Path,
    schedule_dir: Path,
    *,
    generated_at: datetime | None = None,
) -> dict:
    """Assemble a candidate from reconciled analytics and schedule data."""
    generation_time = generated_at if generated_at is not None else datetime.now(UTC)
    if generation_time.utcoffset() is None:
        raise ValueError("Snapshot generation time requires a timezone")
    snapshot = {
        "schema_version": 1,
        "metric_definition_version": 1,
        "generated_at": _timestamp(generation_time),
        "source": {
            "url": SOURCE_URL,
            "attribution": "nflverse and Lee Sharpe's nfldata (adapted for team analytics)",
            "license": "CC BY 4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
        },
        "seasons": _seasons(database_path, schedule_dir.resolve()),
    }
    snapshot["snapshot_id"] = content_id(snapshot)
    return snapshot


def build_snapshot(
    database_path: Path = DEFAULT_DATABASE,
    schedule_dir: Path = DEFAULT_SCHEDULE_DIR,
    output: Path = DEFAULT_OUTPUT,
    *,
    baseline: Path | None = None,
    generated_at: datetime | None = None,
) -> str:
    """Validate and atomically replace the staged snapshot, returning its content ID."""
    snapshot = assemble_snapshot(database_path, schedule_dir, generated_at=generated_at)
    payload = encode_snapshot(snapshot)
    validate_snapshot(snapshot, payload)
    if baseline is not None:
        validate_replacement(read_snapshot(baseline), snapshot)

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".snapshot-") as staging:
        candidate = Path(staging) / output.name
        candidate.write_bytes(payload)
        candidate.replace(output)
    return snapshot["snapshot_id"]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build or check the static NFL snapshot."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--schedule-dir", type=Path, default=DEFAULT_SCHEDULE_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--baseline", type=Path, help="Validated snapshot from the published deploy"
    )
    parser.add_argument(
        "--check", type=Path, metavar="PATH", help="Verify an existing snapshot"
    )
    args = parser.parse_args()
    try:
        if args.check is None:
            identifier = build_snapshot(
                args.database, args.schedule_dir, args.output, baseline=args.baseline
            )
        else:
            snapshot = read_snapshot(args.check)
            if args.baseline is not None:
                validate_replacement(read_snapshot(args.baseline), snapshot)
            identifier = snapshot["snapshot_id"]
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        duckdb.Error,
        pl.exceptions.PolarsError,
    ) as error:
        parser.exit(1, f"Snapshot validation failed. {error}\n")
    print(identifier)


if __name__ == "__main__":
    main()
