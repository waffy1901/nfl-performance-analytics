"""Validate the compact static archive shared with the web app."""

import gzip
import json
from functools import cache
from hashlib import sha256
from math import fsum, isfinite
from pathlib import Path

from jsonschema import Draft7Validator
from jsonschema.exceptions import ValidationError

from .schedule_ingest import SOURCE_URL
from .schedules import expected_regular_games
from .teams import teams_for_season

SCHEMA_VERSION = 1
SCHEMA_DIR = Path("contracts/v1")
INDEX_GZIP_BUDGET = 16 * 1024
SEASON_GZIP_BUDGET = 24 * 1024
REPLAY_GZIP_BUDGET = 8 * 1024
MAX_ARCHIVE_SEASONS = 11
DEFAULT_SEASONS = tuple(range(2016, 2026))
DEFAULT_OUTPUT = Path("apps/web/public/data/v1/history.json")
PLAYER_MINIMUMS = {"passing_yards": 200, "rushing_yards": 100, "receiving_yards": 40}
RECORD_FIELDS = (
    "franchise_id",
    "team_name",
    "wins",
    "losses",
    "ties",
    "points_for",
    "points_against",
)


def source_urls(season: int) -> dict[str, str]:
    base = "https://github.com/nflverse/nflverse-data/releases/download"
    return {
        "schedules": SOURCE_URL,
        "players": f"{base}/stats_player/stats_player_week_{season}.parquet",
        "team_stats": f"{base}/stats_team/stats_team_week_{season}.parquet",
        "play_by_play": f"{base}/pbp/play_by_play_{season}.parquet",
    }


def gzip_size(payload: bytes) -> int:
    return len(gzip.compress(payload, compresslevel=6, mtime=0))


@cache
def _validator(name: str) -> Draft7Validator:
    schema = json.loads(
        (SCHEMA_DIR / f"{name}.schema.json").read_text(encoding="utf-8")
    )
    Draft7Validator.check_schema(schema)
    return Draft7Validator(schema)


def _validate_coverage(row: dict) -> None:
    rated = row["rated_plays"]
    epa = row["epa_per_play"]
    if (
        rated > row["eligible_plays"]
        or (epa is not None and not isfinite(epa))
        or any(
            (row[metric] is None) != (rated == 0)
            for metric in ("epa_per_play", "success_rate")
        )
    ):
        raise ValueError("Invalid EPA and success rate coverage")


def _validate_records(item: dict) -> dict[str, int]:
    season = item["season"]
    expected = expected_regular_games(season)
    names = {team.franchise_id: team.name for team in teams_for_season(season).values()}
    if [team["franchise_id"] for team in item["teams"]] != sorted(expected):
        raise ValueError(f"Invalid franchise coverage in {season}")
    for team in item["teams"]:
        franchise = team["franchise_id"]
        if (
            team["team_name"] != names[franchise]
            or team["wins"] + team["losses"] + team["ties"] != expected[franchise]
        ):
            raise ValueError(f"Invalid results coverage for {franchise} in {season}")
    return expected


def _validate_leaderboard(board: list[dict], franchises: set[str], label: str) -> None:
    order = [(-player["yards"], player["player_id"]) for player in board]
    if order != sorted(order) or len({player_id for _, player_id in order}) != len(
        order
    ):
        raise ValueError(f"Invalid leaderboard ordering or IDs in {label}")
    if any(set(player["franchise_ids"]) - franchises for player in board):
        raise ValueError(f"Invalid leaderboard franchise in {label}")


def _validate_defense(defense: dict, opponents: list[dict]) -> None:
    _validate_coverage(defense)
    for count in ("eligible_plays", "rated_plays"):
        if defense[count] != sum(week[count] for week in opponents):
            raise ValueError("Inconsistent defensive play counts")
    if defense["rated_plays"]:
        # Weekly means and the season mean are independently rounded. Their
        # difference can be at most one unit in the last published place.
        for metric, unit in (("epa_per_play", 0.001), ("success_rate", 0.0001)):
            total = fsum(
                week[metric] * week["rated_plays"]
                for week in opponents
                if week["rated_plays"]
            )
            if abs(total / defense["rated_plays"] - defense[metric]) > unit + 1e-12:
                raise ValueError(f"Inconsistent defensive {metric}")


def _validate_player_efficiency(boards: dict, franchises: set[str]) -> None:
    for metric, board in boards.items():
        ids = [player["player_id"] for player in board["players"]]
        if (
            board["minimum"] != PLAYER_MINIMUMS[metric]
            or ids != sorted(set(ids))
            or any(
                player["opportunities"] < board["minimum"]
                or set(player["franchise_ids"]) - franchises
                for player in board["players"]
            )
        ):
            raise ValueError(f"Invalid player efficiency for {metric}")


def _validate_season(item: dict) -> None:
    season = item["season"]
    expected = _validate_records(item)
    if {key: source["url"] for key, source in item["sources"].items()} != source_urls(
        season
    ):
        raise ValueError(f"Unrecognized archive source in {season}")
    opponents = set()
    faced = {franchise: [] for franchise in expected}
    for team in item["teams"]:
        franchise = team["franchise_id"]
        weeks = team["weeks"]
        if (
            len({week["week"] for week in weeks}) != expected[franchise]
            or len(weeks) != expected[franchise]
        ):
            raise ValueError(f"Invalid results coverage for {franchise} in {season}")
        _validate_coverage(team)
        for count in ("eligible_plays", "rated_plays"):
            if team[count] != sum(week[count] for week in weeks):
                raise ValueError(
                    f"Inconsistent play counts for {franchise} in {season}"
                )
        for week in weeks:
            _validate_coverage(week)
            opponent = week["opponent_franchise_id"]
            if opponent == franchise or opponent not in expected:
                raise ValueError(f"Invalid opponent for {franchise} in {season}")
            opponents.add((week["week"], franchise, opponent))
            faced[opponent].append(week)
    if any((week, away, home) not in opponents for week, home, away in opponents):
        raise ValueError(f"Unmatched opponent in {season}")

    franchises = set(expected)
    for team in item["teams"]:
        if ("defense" in team) != ("player_efficiency" in item):
            raise ValueError(f"Incomplete advanced stats in {season}")
        if "defense" in team:
            _validate_defense(team["defense"], faced[team["franchise_id"]])
    if "player_efficiency" in item:
        _validate_player_efficiency(item["player_efficiency"], franchises)
    for board in item["leaderboards"].values():
        _validate_leaderboard(board, franchises, str(season))


def _read_json(payload: bytes, schema: str, budget: int) -> dict:
    def invalid_number(value: str) -> None:
        raise ValueError(f"Invalid JSON number {value}")

    data = json.loads(payload, parse_constant=invalid_number)
    try:
        _validator(schema).validate(data)
    except ValidationError as error:
        raise ValueError(
            f"Invalid archive at {error.json_path}: {error.message[:180]}"
        ) from error
    compressed = gzip_size(payload)
    if compressed > budget:
        raise ValueError(f"{schema} uses {compressed:,} gzip bytes, limit {budget:,}")
    return data


def read_history_index(payload: bytes) -> dict:
    index = _read_json(payload, "history-index", INDEX_GZIP_BUDGET)
    seasons = [item["season"] for item in index["seasons"]]
    if seasons != sorted(set(seasons), reverse=True):
        raise ValueError("Archive seasons must be unique and newest first")
    for item in index["seasons"]:
        _validate_records(item)
    return index


def read_history_season(payload: bytes) -> dict:
    season = _read_json(payload, "history", SEASON_GZIP_BUDGET)
    _validate_season(season)
    return season


def last_regular_week(season: dict) -> int:
    return max(week["week"] for team in season["teams"] for week in team["weeks"])


def read_passing_replay(payload: bytes, season: dict) -> dict:
    replay = _read_json(payload, "history-passing-replay", REPLAY_GZIP_BUDGET)
    year = season["season"]
    frames = replay["weeks"]
    if replay["season"] != year or [frame["week"] for frame in frames] != list(
        range(1, last_regular_week(season) + 1)
    ):
        raise ValueError(f"Invalid passing replay weeks or season for {year}")
    franchises = {team["franchise_id"] for team in season["teams"]}
    for frame in frames:
        _validate_leaderboard(
            frame["leaders"], franchises, f"{year} passing replay week {frame['week']}"
        )
    if frames[-1]["leaders"] != season["leaderboards"]["passing_yards"]:
        raise ValueError(
            f"Final passing replay frame disagrees with the {year} leaderboard"
        )
    return replay


def season_path(index: Path, entry: dict) -> Path:
    return index.parent / "history" / f"{entry['season']}-{entry['sha256']}.json"


def passing_replay_path(index: Path, entry: dict) -> Path:
    return (
        index.parent
        / "history"
        / f"{entry['season']}-passing-replay-{entry['passing_replay_sha256']}.json"
    )


def season_assets(index: Path, entry: dict) -> dict[Path, str]:
    files = {season_path(index, entry): entry["sha256"]}
    if checksum := entry.get("passing_replay_sha256"):
        files[passing_replay_path(index, entry)] = checksum
    return files


def season_entry(season: dict, payload: bytes) -> dict:
    return {
        "season": season["season"],
        "sha256": sha256(payload).hexdigest(),
        "teams": [
            {field: team[field] for field in RECORD_FIELDS} for team in season["teams"]
        ],
    }


def check_archive(path: Path) -> dict:
    """Check the index and every immutable payload it references."""
    index = read_history_index(path.read_bytes())
    for entry in index["seasons"]:
        payload = season_path(path, entry).read_bytes()
        if sha256(payload).hexdigest() != entry["sha256"]:
            raise ValueError(f"Archive checksum mismatch for season {entry['season']}")
        season = read_history_season(payload)
        if any(
            entry[key] != value for key, value in season_entry(season, payload).items()
        ):
            raise ValueError(f"Archive index disagrees with season {entry['season']}")
        if checksum := entry.get("passing_replay_sha256"):
            replay = passing_replay_path(path, entry).read_bytes()
            if sha256(replay).hexdigest() != checksum:
                raise ValueError(
                    f"Passing replay checksum mismatch for season {entry['season']}"
                )
            read_passing_replay(replay, season)
    return index


def validate_replacement(previous: dict, candidate: dict) -> None:
    """Require a replacement archive to retain previously published seasons."""
    retained = {item["season"] for item in candidate["seasons"]}
    if lost := {item["season"] for item in previous["seasons"]} - retained:
        raise ValueError(f"The archive dropped published seasons {sorted(lost)}")
