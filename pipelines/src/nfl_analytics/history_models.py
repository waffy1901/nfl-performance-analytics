"""Build one season of player stats, team results, and efficiency metrics."""

from collections.abc import Iterable
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import duckdb
import polars as pl

from .history_contract import PLAYER_MINIMUMS
from .schedules import (
    normalize_games,
    project_schedule_fields,
    validate_season_coverage,
)
from .teams import franchise_ids_by_code

GAME_KEYS = ["season", "week", "game_id", "franchise_id"]
LEADERBOARD_METRICS = {
    "passing_yards": "attempts",
    "rushing_yards": "carries",
    "receiving_yards": "receptions",
}
PLAYER_STATS = [*LEADERBOARD_METRICS, *LEADERBOARD_METRICS.values()]
TEAM_STATS = ["passing_yards", "rushing_yards"]
PLAY_COUNTS = ["eligible_plays", "rated_plays", "successful_plays"]


def _season_results(
    source: Path, season: int, staging: Path, as_of: datetime
) -> tuple[pl.DataFrame, pl.DataFrame, str]:
    source_rows = pl.read_parquet(source).filter(pl.col("season") == season)
    rows = project_schedule_fields(source_rows)
    games = normalize_games(rows, season, as_of=as_of)
    validate_season_coverage(games, season, as_of=as_of)
    regular = games.filter(pl.col("game_type") == "REG")
    if not regular.height or set(regular["status"]) != {"final"}:
        raise ValueError(
            f"Season {season} does not have a complete set of final results"
        )

    # Use the same standings and game ordering as the main dashboard.
    games.write_parquet(staging / "schedules.parquet")
    with duckdb.connect() as model:
        model.read_parquet(str(staging / "schedules.parquet")).create_view("schedules")
        model.execute(
            Path(__file__).with_name("team_metrics.sql").read_text(encoding="utf-8")
        )
        for table in ("team_game", "team_season"):
            model.table(table).write_parquet(str(staging / f"{table}.parquet"))
    (staging / "schedules.parquet").unlink()
    return (
        pl.read_parquet(staging / "team_game.parquet"),
        pl.read_parquet(staging / "team_season.parquet"),
        sha256(rows.write_json().encode("utf-8")).hexdigest(),
    )


def _attach_teams(
    rows: pl.DataFrame, games: pl.DataFrame, team_column: str, label: str
) -> pl.DataFrame:
    if any(not rows.schema[field].is_integer() for field in ("season", "week")):
        raise ValueError(f"{label} season and week must be integers")
    rows = rows.with_columns(
        pl.col("season", "week").cast(pl.Int32),
        pl.col(team_column)
        .replace_strict(franchise_ids_by_code(), default=None, return_dtype=pl.String)
        .alias("franchise_id"),
    ).drop(team_column)
    if not rows.height or rows.join(games, on=GAME_KEYS, how="anti").height:
        raise ValueError(
            f"{label} has no rows or contains teams, weeks, or games outside the final schedule"
        )
    return rows


def _require_team_coverage(games: pl.DataFrame, rows: pl.DataFrame, label: str) -> None:
    missing = games.join(rows, on=GAME_KEYS, how="anti")
    if missing.height:
        row = missing.row(0, named=True)
        raise ValueError(
            f"{label} is missing {missing.height} team games, including "
            f"{row['franchise_id']} in {row['game_id']}"
        )


def _complete_sums(columns: Iterable[str]) -> list[pl.Expr]:
    return [
        pl.when(pl.col(column).null_count() == 0)
        .then(pl.col(column).sum())
        .alias(column)
        for column in columns
    ]


def _player_totals(rows: pl.DataFrame, stats: Iterable[str]) -> pl.DataFrame:
    return (
        rows.group_by("season", "player_id")
        .agg(
            pl.col("player_name")
            .drop_nulls()
            .last()
            .fill_null(pl.col("player_id").first()),
            pl.col("franchise_id").unique().sort().alias("franchise_ids"),
            pl.len().alias("games_recorded"),
            *_complete_sums(stats),
        )
        .sort("player_id")
    )


def _integer_stats(
    rows: pl.DataFrame, fields: list[str], counts: Iterable[str] = ()
) -> pl.DataFrame:
    for field in fields:
        if rows.schema[field] != pl.Null and not rows.schema[field].is_integer():
            raise ValueError(f"{field} must be an integer or null")
    rows = rows.with_columns(pl.col(fields).cast(pl.Int32))
    for field in counts:
        if (rows[field] < 0).any():
            raise ValueError(f"{field} cannot be negative")
    return rows


def _regular_rows(source: Path, columns: list[str]) -> pl.LazyFrame:
    return (
        pl.scan_parquet(source).filter(pl.col("season_type") == "REG").select(columns)
    )


def _player_stats(
    source: Path, games: pl.DataFrame
) -> tuple[pl.DataFrame, pl.DataFrame, int]:
    raw = _regular_rows(
        source,
        [
            "season",
            "week",
            "game_id",
            "team",
            "player_id",
            "player_display_name",
            *PLAYER_STATS,
        ],
    ).collect()
    rows = _integer_stats(raw, PLAYER_STATS, LEADERBOARD_METRICS.values())
    unidentified = rows.filter(pl.col("player_id").is_null())
    if unidentified.filter(
        pl.any_horizontal(pl.col(PLAYER_STATS).fill_null(0) != 0)
    ).height:
        raise ValueError("Player stats contain recorded production without a player ID")

    rows = _attach_teams(rows.drop_nulls("player_id"), games, "team", "Player stats")
    if (
        not rows["player_id"].str.contains(r"^00-[0-9]{7}$").all()
        or rows.n_unique(["game_id", "player_id"]) != rows.height
    ):
        raise ValueError(
            "Player stats contain invalid GSIS IDs or duplicate player games"
        )
    _require_team_coverage(games, rows, "Player stats")
    rows = (
        rows.with_columns(
            pl.col("player_display_name")
            .str.strip_chars()
            .replace("", None)
            .alias("player_name")
        )
        .drop("player_display_name")
        .sort("week", "game_id", "player_id")
    )
    return rows, _player_totals(rows, PLAYER_STATS), unidentified.height


def _with_efficiency(rows: pl.DataFrame) -> pl.DataFrame:
    return rows.with_columns(
        pl.when(pl.col("rated_plays") > 0)
        .then((pl.col("epa_total") / pl.col("rated_plays")).round(3) + 0.0)
        .alias("epa_per_play"),
        pl.when(pl.col("rated_plays") > 0)
        .then((pl.col("successful_plays") / pl.col("rated_plays")).round(4))
        .alias("success_rate"),
    )


def _weekly_stats(source: Path, play_source: Path, games: pl.DataFrame) -> pl.DataFrame:
    raw = _regular_rows(
        source, ["season", "week", "game_id", "team", *TEAM_STATS]
    ).collect()
    rows = _attach_teams(
        _integer_stats(raw, TEAM_STATS), games, "team", "Weekly team stats"
    )
    _require_team_coverage(games, rows, "Weekly team stats")
    plays = (
        _regular_rows(
            play_source,
            [
                "season",
                "week",
                "game_id",
                "posteam",
                "play_id",
                "play_type",
                "down",
                "epa",
            ],
        )
        .filter(
            pl.col("play_type").is_in(["pass", "run"]) & pl.col("down").is_between(1, 4)
        )
        .drop("play_type", "down")
        .collect()
    )
    plays = _attach_teams(plays, games, "posteam", "Play-by-play")
    if plays.schema["epa"] != pl.Null and not plays.schema["epa"].is_numeric():
        raise ValueError("Play-by-play EPA must be numeric or null")
    plays = plays.with_columns(pl.col("epa").cast(pl.Float64))
    if (
        not plays["play_id"].is_finite().fill_null(False).all()
        or plays.n_unique(["game_id", "play_id"]) != plays.height
    ):
        raise ValueError("Play-by-play contains missing or duplicate play IDs")
    _require_team_coverage(games, plays, "Play-by-play")
    efficiency = (
        plays.with_columns(
            pl.when(pl.col("epa").is_finite()).then(pl.col("epa")).alias("epa")
        )
        .sort("play_id")
        .group_by(GAME_KEYS)
        .agg(
            pl.len().alias("eligible_plays"),
            pl.col("epa").count().alias("rated_plays"),
            (pl.col("epa") > 0).sum().alias("successful_plays"),
            pl.col("epa").sum().alias("epa_total"),
        )
    )
    return _with_efficiency(
        games.join(rows, on=GAME_KEYS, validate="1:1")
        .join(efficiency, on=GAME_KEYS, validate="1:1")
        .sort("franchise_id", "game_number")
    )


def build_season_models(
    season: int, paths: dict[str, Path], staging: Path, as_of: datetime
) -> tuple[dict[str, pl.DataFrame], int, str]:
    """Create keyed, reconciled tables from the exact inputs for one season."""
    games, standings, schedule_digest = _season_results(
        paths["schedules"], season, staging, as_of
    )
    player_game, player_season, unidentified = _player_stats(paths["players"], games)
    weekly = _weekly_stats(paths["team_stats"], paths["play_by_play"], games)
    efficiency = weekly.group_by("season", "franchise_id").agg(
        *_complete_sums(TEAM_STATS),
        pl.col(*PLAY_COUNTS, "epa_total").sum(),
    )
    teams = _with_efficiency(
        standings.join(efficiency, on=["season", "franchise_id"], validate="1:1")
    ).sort("franchise_id")
    return (
        {
            "player_game": player_game,
            "player_season": player_season,
            "team_game": weekly,
            "team_season": teams,
        },
        unidentified,
        schedule_digest,
    )


def _yardage_leaders(players: pl.DataFrame, metric: str) -> list[dict]:
    count = LEADERBOARD_METRICS[metric]
    return (
        players.filter((pl.col(count) > 0) & pl.col(metric).is_not_null())
        .sort(metric, "player_id", descending=[True, False])
        .head(10)
        .select(
            "player_id", "player_name", "franchise_ids", pl.col(metric).alias("yards")
        )
        .to_dicts()
    )


def passing_replay_frames(player_games: Path, last_week: int) -> list[dict]:
    """Rank complete passing totals through each regular-season week."""
    metric = "passing_yards"
    stats = [metric, LEADERBOARD_METRICS[metric]]
    games = pl.read_parquet(
        player_games,
        columns=[
            "season",
            "week",
            "game_id",
            "player_id",
            "player_name",
            "franchise_id",
            *stats,
        ],
    ).sort("week", "game_id", "player_id")
    return [
        {
            "week": week,
            "leaders": _yardage_leaders(
                _player_totals(games.filter(pl.col("week") <= week), stats), metric
            ),
        }
        for week in range(1, last_week + 1)
    ]


def add_efficiency(
    summary: dict, team_games: pl.DataFrame, player_seasons: pl.DataFrame
) -> None:
    """Project advanced stats from the same totals for new and resumed seasons."""
    # Each offense's opponent defended these plays. Aggregate before rounding.
    allowed = team_games.group_by("opponent_franchise_id").agg(
        pl.col(*PLAY_COUNTS, "epa_total").sum()
    )
    defense = {
        row.pop("opponent_franchise_id"): row
        for row in _with_efficiency(allowed)
        .select(
            "opponent_franchise_id",
            "eligible_plays",
            "rated_plays",
            "epa_per_play",
            "success_rate",
        )
        .to_dicts()
    }
    for team in summary["teams"]:
        team["defense"] = defense[team["franchise_id"]]

    # Keep the whole qualifying field, including players outside the yardage top ten.
    summary["player_efficiency"] = {
        metric: {
            "minimum": PLAYER_MINIMUMS[metric],
            "players": (
                player_seasons.filter(
                    (pl.col(count) >= PLAYER_MINIMUMS[metric])
                    & pl.col(metric).is_not_null()
                )
                .sort("player_id")
                .select(
                    "player_id",
                    "player_name",
                    "franchise_ids",
                    pl.col(metric).alias("yards"),
                    pl.col(count).alias("opportunities"),
                )
                .to_dicts()
            ),
        }
        for metric, count in LEADERBOARD_METRICS.items()
    }


def season_payload(tables: dict[str, pl.DataFrame]) -> dict:
    """Project team histories, weekly stats, and the top ten in three yardage groups."""
    metrics = [
        *TEAM_STATS,
        "epa_per_play",
        "success_rate",
        "eligible_plays",
        "rated_plays",
    ]
    weekly = (
        tables["team_game"]
        .select("franchise_id", "week", "opponent_franchise_id", *metrics)
        .partition_by("franchise_id", as_dict=True)
    )
    teams = (
        tables["team_season"]
        .select(
            "franchise_id",
            "team_name",
            "wins",
            "losses",
            "ties",
            "points_for",
            "points_against",
            *metrics,
        )
        .to_dicts()
    )
    for team in teams:
        team["weeks"] = weekly[(team["franchise_id"],)].drop("franchise_id").to_dicts()

    leaderboards = {
        metric: _yardage_leaders(tables["player_season"], metric)
        for metric in LEADERBOARD_METRICS
    }
    summary = {"teams": teams, "leaderboards": leaderboards}
    add_efficiency(summary, tables["team_game"], tables["player_season"])
    return summary
