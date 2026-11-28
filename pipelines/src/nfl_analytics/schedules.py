"""Validate and normalize the nflverse schedule fields used by the pipeline."""

from collections import Counter
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import polars as pl

from .teams import teams_for_season

EASTERN = ZoneInfo("America/New_York")
GAME_TYPES = {"REG", "WC", "DIV", "CON", "SB"}

SOURCE_SCHEMA = {
    "game_id": pl.String,
    "season": pl.Int32,
    "game_type": pl.String,
    "week": pl.Int32,
    "gameday": pl.String,
    "gametime": pl.String,
    "away_team": pl.String,
    "home_team": pl.String,
    "away_score": pl.Int32,
    "home_score": pl.Int32,
    "result": pl.Int32,
    "total": pl.Int32,
}
_NULLABLE_SOURCE_FIELDS = {"gametime", "away_score", "home_score", "result", "total"}

GAME_SCHEMA = {
    "game_id": pl.String,
    "season": pl.Int32,
    "game_type": pl.String,
    "week": pl.Int32,
    "game_date": pl.Date,
    "kickoff_at": pl.Datetime("us", "UTC"),
    "away_team_code": pl.String,
    "home_team_code": pl.String,
    "away_franchise_id": pl.String,
    "home_franchise_id": pl.String,
    "away_team_name": pl.String,
    "home_team_name": pl.String,
    "status": pl.String,
    "away_score": pl.Int32,
    "home_score": pl.Int32,
}


def project_schedule_fields(source: pl.DataFrame) -> pl.DataFrame:
    """Check the source schema and order the fields used for replay and hashing."""
    schema = source.schema
    for field, expected in SOURCE_SCHEMA.items():
        actual = schema.get(field)
        if actual == pl.Null and field in _NULLABLE_SOURCE_FIELDS:
            continue
        if actual == expected or (
            actual is not None and expected == pl.Int32 and actual.is_integer()
        ):
            continue
        raise ValueError(f"Source field {field} must be {expected}, received {actual}")

    rows = source.select(*SOURCE_SCHEMA)
    for field in SOURCE_SCHEMA.keys() - _NULLABLE_SOURCE_FIELDS:
        if rows[field].null_count():
            raise ValueError(f"Source field {field} contains nulls")
    if rows["game_id"].n_unique() != rows.height:
        raise ValueError("Source contains duplicate game IDs")
    return rows.sort("game_id")


def normalize_games(
    rows: pl.DataFrame, season: int, *, as_of: datetime
) -> pl.DataFrame:
    """Normalize sorted source rows for one season as of a timezone-aware time."""
    if as_of.utcoffset() is None:
        raise ValueError("The schedule observation time requires a timezone")
    as_of = as_of.astimezone(UTC)
    observed_date = as_of.astimezone(EASTERN).date()
    teams = teams_for_season(season)
    games = []
    for game in rows.iter_rows(named=True):
        game_id = game["game_id"]
        week = game["week"]
        away_code, home_code = game["away_team"], game["home_team"]
        if away_code == home_code or away_code not in teams or home_code not in teams:
            raise ValueError(f"Game {game_id} has invalid teams for season {season}")
        if (
            week < 1
            or game["season"] != season
            or game_id != f"{season}_{week:02d}_{away_code}_{home_code}"
        ):
            raise ValueError(
                f"Game {game_id} disagrees with its season, week, or teams"
            )
        if game["game_type"] not in GAME_TYPES:
            raise ValueError(
                f"Game {game_id} has unknown game type {game['game_type']!r}"
            )

        try:
            game_date = date.fromisoformat(game["gameday"])
            kickoff = (
                time.fromisoformat(game["gametime"])
                if game["gametime"] is not None
                else None
            )
        except ValueError as error:
            raise ValueError(
                f"Game {game_id} has an invalid date or kickoff time"
            ) from error
        if game_date.year not in (season, season + 1) or (
            kickoff and kickoff.tzinfo is not None
        ):
            raise ValueError(
                f"Game {game_id} has an invalid date or Eastern kickoff time"
            )

        kickoff_at = None
        if kickoff is not None:
            kickoff_at = datetime.combine(game_date, kickoff, EASTERN).astimezone(UTC)
        future = (
            kickoff_at > as_of if kickoff_at is not None else game_date > observed_date
        )
        status = _game_status(game, future=future)
        away, home = teams[away_code], teams[home_code]
        games.append(
            (
                game_id,
                season,
                game["game_type"],
                week,
                game_date,
                kickoff_at,
                away_code,
                home_code,
                away.franchise_id,
                home.franchise_id,
                away.name,
                home.name,
                status,
                game["away_score"] if status == "final" else None,
                game["home_score"] if status == "final" else None,
            )
        )
    return pl.DataFrame(games, schema=GAME_SCHEMA, orient="row")


def _game_status(game: dict, *, future: bool) -> str:
    away, home, result, total = (
        game[field] for field in ("away_score", "home_score", "result", "total")
    )
    game_id = game["game_id"]
    if any(value is not None and value < 0 for value in (away, home, total)):
        raise ValueError(f"Game {game_id} has a negative score or point total")
    if away is not None and home is not None:
        if (result is not None and result != home - away) or (
            total is not None and total != home + away
        ):
            raise ValueError(
                f"Game {game_id} has inconsistent scores, result, or total"
            )
        if result is not None and total is not None:
            if future:
                raise ValueError(f"Game {game_id} has a final score before kickoff")
            return "final"
    if future and (away, home, result, total) == (None, None, None, None):
        return "scheduled"
    return "unresolved"


def expected_regular_games(season: int) -> dict[str, int]:
    """Return the expected regular-season slate size for each franchise."""
    games_per_team = 17 if season >= 2021 else 16
    expected = {
        team.franchise_id: games_per_team for team in teams_for_season(season).values()
    }
    if season == 2022:
        # nflverse omits the canceled Week 17 Bills at Bengals game.
        expected.update(BUF=16, CIN=16)
    return expected


def validate_season_coverage(
    games: pl.DataFrame, season: int, *, as_of: datetime
) -> None:
    """Reject incomplete regular-season slates and incomplete historical brackets."""
    regular = games.filter(pl.col("game_type") == "REG")
    appearances = Counter(regular["away_franchise_id"])
    appearances.update(regular["home_franchise_id"])
    for team, count in expected_regular_games(season).items():
        if appearances[team] != count:
            raise ValueError(
                f"Season {season} has {appearances[team]} regular-season games for {team}, expected {count}"
            )

    historical = as_of.astimezone(EASTERN).date() >= date(season + 1, 3, 1)
    rounds = Counter(games["game_type"])
    for game_type, count in {
        "WC": 6 if season >= 2020 else 4,
        "DIV": 4,
        "CON": 2,
        "SB": 1,
    }.items():
        if rounds[game_type] > count or (historical and rounds[game_type] != count):
            raise ValueError(
                f"Season {season} has {rounds[game_type]} {game_type} games, expected {count}"
            )
