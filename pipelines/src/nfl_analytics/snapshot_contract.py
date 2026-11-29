"""Encode and verify the versioned dashboard snapshot."""

import gzip
import json
from collections import defaultdict
from datetime import date, datetime
from functools import cache
from hashlib import sha256
from pathlib import Path

from jsonschema import Draft7Validator
from jsonschema.exceptions import ValidationError

from .schedules import EASTERN, expected_regular_games
from .teams import teams_for_season

SCHEMA_PATH = Path("contracts/v1/snapshot.schema.json")
GZIP_BUDGET = 128 * 1024


def encode_snapshot(snapshot: dict) -> bytes:
    return json.dumps(
        snapshot,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def compressed_snapshot_size(payload: bytes) -> int:
    return len(gzip.compress(payload, compresslevel=6, mtime=0))


def content_id(snapshot: dict) -> str:
    content = {
        key: value
        for key, value in snapshot.items()
        if key not in {"snapshot_id", "generated_at"}
    }
    content["seasons"] = [
        {key: value for key, value in season.items() if key != "retrieved_at"}
        for season in snapshot["seasons"]
    ]
    return sha256(encode_snapshot(content)).hexdigest()


@cache
def _validator() -> Draft7Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft7Validator.check_schema(schema)
    return Draft7Validator(schema)


def _validate_team(team: dict, expected_games: int) -> None:
    franchise_id = team["franchise_id"]
    games = team["games"]
    played = len(games)
    if (
        team["games_listed"] != expected_games
        or team["games_played"] != played
        or played + team["games_scheduled"] + team["games_unresolved"] != expected_games
    ):
        raise ValueError(f"Schedule and results counts disagree for {franchise_id}")

    wins = sum(game["points_for"] > game["points_against"] for game in games)
    losses = sum(game["points_for"] < game["points_against"] for game in games)
    ties = played - wins - losses
    points_for = sum(game["points_for"] for game in games)
    points_against = sum(game["points_against"] for game in games)
    expected = {
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "win_percentage": (2 * wins + ties) / (2 * played) if played else None,
        "points_for": points_for if played else None,
        "points_against": points_against if played else None,
        "point_differential": points_for - points_against if played else None,
    }
    for field, value in expected.items():
        if team[field] != value:
            raise ValueError(f"{field} does not match the results for {franchise_id}")

    if [game["game_number"] for game in games] != list(range(1, played + 1)) or [
        game["game_date"] for game in games
    ] != sorted(game["game_date"] for game in games):
        raise ValueError(f"Games are out of order for {franchise_id}")

    for index, game in enumerate(games):
        for field in ("points_for", "points_against"):
            average = (
                sum(previous[field] for previous in games[index - 2 : index + 1]) / 3
                if index >= 2
                else None
            )
            if game[f"trailing_3_{field}"] != average:
                raise ValueError(
                    f"Scoring trend does not match {franchise_id} {game['game_id']}"
                )


def _validate_season(coverage: dict, generated_at: datetime) -> None:
    season = coverage["season"]
    teams = coverage["teams"]
    expected_games = expected_regular_games(season)
    if [team["franchise_id"] for team in teams] != sorted(expected_games):
        raise ValueError(
            f"Season {season} does not contain every franchise exactly once"
        )

    retrieved_at = datetime.fromisoformat(coverage["retrieved_at"])
    if retrieved_at > generated_at:
        raise ValueError(f"Season {season} was retrieved after snapshot generation")
    observed_date = retrieved_at.astimezone(EASTERN).date()

    registry = {
        team.franchise_id: (code, team.name)
        for code, team in teams_for_season(season).items()
    }
    matchups = defaultdict(list)
    percentages = [
        team["win_percentage"] for team in teams if team["win_percentage"] is not None
    ]
    for team in teams:
        franchise_id = team["franchise_id"]
        code, name = registry[franchise_id]
        if team["team_name"] != name:
            raise ValueError(f"Unexpected name for {season} franchise {franchise_id}")
        _validate_team(team, expected_games[franchise_id])

        percentage = team["win_percentage"]
        rank = (
            1 + sum(other > percentage for other in percentages)
            if percentage is not None
            else None
        )
        if team["league_rank"] != rank:
            raise ValueError(
                f"League rank does not match the record for {franchise_id}"
            )

        for game in team["games"]:
            opponent = game["opponent_franchise_id"]
            if opponent == franchise_id or opponent not in registry:
                raise ValueError(
                    f"Invalid opponent for {season} game {game['game_id']}"
                )
            opponent_code = registry[opponent][0]
            away, home = (
                (opponent_code, code) if game["is_home"] else (code, opponent_code)
            )
            if game["game_id"] != f"{season}_{game['week']:02d}_{away}_{home}":
                raise ValueError(f"Invalid matchup for {season} game {game['game_id']}")
            game_date = date.fromisoformat(game["game_date"])
            if game_date.year not in (season, season + 1) or game_date > observed_date:
                raise ValueError(f"Invalid final date for {game['game_id']}")
            matchups[game["game_id"]].append(game)

    for game_id, sides in matchups.items():
        if len(sides) != 2:
            raise ValueError(f"Expected two team results for {game_id}")
        first, second = sides
        if (
            first["is_home"] == second["is_home"]
            or first["game_date"] != second["game_date"]
            or first["points_for"] != second["points_against"]
            or first["points_against"] != second["points_for"]
        ):
            raise ValueError(f"Team results disagree for {game_id}")

    dates = [sides[0]["game_date"] for sides in matchups.values()]
    if coverage["first_final_date"] != min(dates, default=None) or coverage[
        "last_final_date"
    ] != max(dates, default=None):
        raise ValueError(f"Final dates do not match the results for season {season}")

    pending = sum(team["games_scheduled"] + team["games_unresolved"] for team in teams)
    stale_after = coverage["stale_after"]
    if (
        pending % 2
        or bool(stale_after) != bool(pending)
        or (pending and observed_date >= date(season + 1, 3, 1))
    ):
        raise ValueError(f"Invalid outstanding game coverage for season {season}")
    if stale_after is not None:
        datetime.fromisoformat(stale_after)


def validate_snapshot(snapshot: dict, payload: bytes) -> None:
    """Check the shared schema, publication budget, hash and NFL coverage."""
    try:
        _validator().validate(snapshot)
    except ValidationError as error:
        raise ValueError(
            f"Invalid snapshot at {error.json_path}: {error.message[:240]}"
        ) from error

    if snapshot["snapshot_id"] != content_id(snapshot):
        raise ValueError("Snapshot ID does not match its content")
    compressed_size = compressed_snapshot_size(payload)
    if compressed_size > GZIP_BUDGET:
        raise ValueError(
            f"Snapshot uses {compressed_size:,} gzip bytes, limit {GZIP_BUDGET:,}"
        )

    seasons = [coverage["season"] for coverage in snapshot["seasons"]]
    if seasons != sorted(set(seasons), reverse=True):
        raise ValueError("Snapshot seasons must be unique and newest first")
    generated_at = datetime.fromisoformat(snapshot["generated_at"])
    for coverage in snapshot["seasons"]:
        _validate_season(coverage, generated_at)


def read_snapshot(path: Path) -> dict:
    """Read and validate a snapshot before using it as a publication baseline."""
    payload = path.read_bytes()
    snapshot = json.loads(payload.decode("utf-8"))
    validate_snapshot(snapshot, payload)
    return snapshot


def validate_replacement(previous: dict, candidate: dict) -> None:
    """Allow a growing or rolling season window and retain overlapping final results."""
    by_season = {coverage["season"]: coverage for coverage in candidate["seasons"]}
    oldest, newest = min(by_season), max(by_season)
    old_seasons = previous["seasons"]
    if len(by_season) < len(old_seasons) or newest < old_seasons[0]["season"]:
        raise ValueError("Candidate shrinks the published season window")
    for coverage in old_seasons:
        season = coverage["season"]
        if season < oldest:
            continue
        if season not in by_season:
            raise ValueError(f"Candidate lost published season {season}")
        current = {
            game["game_id"]
            for team in by_season[season]["teams"]
            for game in team["games"]
        }
        published = {
            game["game_id"] for team in coverage["teams"] for game in team["games"]
        }
        lost = published - current
        if lost:
            raise ValueError(
                f"Season {season} lost a previously final result for {min(lost)}"
            )
