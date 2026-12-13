"""Stage an eleven-season archive with synthetic player and offensive stats."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import polars as pl
from nfl_analytics.history import backfill
from nfl_analytics.history_contract import (
    DEFAULT_OUTPUT,
    check_archive,
    read_history_season,
    season_entry,
    season_path,
    source_urls,
)
from nfl_analytics.schedules import SOURCE_SCHEMA, project_schedule_fields
from nfl_analytics.snapshot_contract import encode_snapshot
from nfl_analytics.teams import teams_for_season

SCHEDULE = Path(__file__).parents[1] / "fixtures" / "nflverse-schedule-2022.csv"
REPLAY_SEASONS = (2022, 2023)
APPENDED_SEASON = 2032
ARCHIVE_REPLAY_TIME = datetime(2033, 3, 2, tzinfo=UTC)


def write_sources(directory: Path, *, append_fixture: bool = False) -> None:
    directory.mkdir()
    historical = project_schedule_fields(pl.read_csv(SCHEDULE, schema=SOURCE_SCHEMA))
    redated = historical.with_columns(
        pl.lit(2023, dtype=pl.Int32).alias("season"),
        pl.col("game_id").str.replace("^2022", "2023"),
        (pl.col("gameday").str.to_date() + timedelta(weeks=52)).cast(pl.String),
    )
    # The 2022 schedule omits a canceled game. The redated slate needs it.
    redated = pl.concat(
        [
            redated,
            pl.DataFrame(
                [
                    (
                        "2023_17_BUF_CIN",
                        2023,
                        "REG",
                        17,
                        date(2024, 1, 1).isoformat(),
                        "20:15",
                        "BUF",
                        "CIN",
                        14,
                        21,
                        7,
                        35,
                    )
                ],
                schema=SOURCE_SCHEMA,
                orient="row",
            ),
        ]
    )
    schedules = pl.concat([historical, redated])
    if append_fixture:
        extra = redated.with_columns(
            pl.lit(APPENDED_SEASON, dtype=pl.Int32).alias("season"),
            pl.col("game_id").str.replace("^2023", str(APPENDED_SEASON)),
            (
                pl.col("gameday").str.to_date()
                + timedelta(weeks=52 * (APPENDED_SEASON - 2023))
            ).cast(pl.String),
        )
        schedules = pl.concat([schedules, extra])
    schedules.write_parquet(directory / "games.parquet")

    for season in (
        (*REPLAY_SEASONS, APPENDED_SEASON) if append_fixture else REPLAY_SEASONS
    ):
        players, team_stats, plays = [], [], []
        player_ids = {
            team: f"00-{i:07d}" for i, team in enumerate(teams_for_season(season), 1)
        }
        regular = schedules.filter(
            (pl.col("season") == season) & (pl.col("game_type") == "REG")
        )
        for game in regular.iter_rows(named=True):
            for side, team in enumerate((game["away_team"], game["home_team"])):
                identity = {
                    "season": season,
                    "week": game["week"],
                    "game_id": game["game_id"],
                    "season_type": "REG",
                }
                missing = team == "ATL" and game["week"] == 1
                yards = None if missing else 100 + side
                team_number = int(player_ids[team].split("-")[1])
                team_stats.append(
                    dict(**identity, team=team, passing_yards=yards, rushing_yards=75)
                )
                players.append(
                    dict(
                        **identity,
                        team=team,
                        player_id=player_ids[team],
                        player_display_name=f"{team} fixture player",
                        passing_yards=yards,
                        rushing_yards=75,
                        receiving_yards=50,
                        attempts=13 + team_number % 5,
                        carries=8 + team_number % 6,
                        receptions=4 + team_number % 4,
                    )
                )
                for index, (kind, value) in enumerate(
                    (("pass", 2.0), ("run", -1.0), ("qb_kneel", 100.0))
                ):
                    # Vary efficiency across the league while keeping Atlanta's
                    # uneven play counts and Chicago's zero EPA as test cases.
                    if team == "CHI" and kind == "pass":
                        value = 1.0
                    elif team not in {"ATL", "CHI"} and kind == "run":
                        value = (team_number + game["week"]) % 23 / 4 - 4
                    plays.append(
                        dict(
                            **identity,
                            posteam=team,
                            play_id=side * 100 + index,
                            down=1,
                            play_type=kind,
                            epa=None if missing else value,
                        )
                    )
                if team == "ATL" and game["week"] == 2:
                    plays.append(
                        dict(
                            **identity,
                            posteam=team,
                            play_id=side * 100 + 4,
                            down=2,
                            play_type="run",
                            epa=3.0,
                        )
                    )
        pl.DataFrame(players).write_parquet(
            directory / f"stats_player_week_{season}.parquet"
        )
        pl.DataFrame(team_stats).write_parquet(
            directory / f"stats_team_week_{season}.parquet"
        )
        pl.DataFrame(plays).write_parquet(directory / f"play_by_play_{season}.parquet")


def build_archive_baseline(root: Path) -> Path:
    """Build the first two replay seasons, then synthesize eight more baseline files."""
    baseline = root / "baseline" / "history.json"
    write_sources(root / "sources", append_fixture=True)
    backfill(
        REPLAY_SEASONS, root / "checkpoints", baseline, source_dir=root / "sources"
    )
    index = check_archive(baseline)
    original = season_path(baseline, index["seasons"][0]).read_bytes()
    for year in range(2024, APPENDED_SEASON):
        season = read_history_season(original)
        season["season"] = year
        for key, url in source_urls(year).items():
            season["sources"][key]["url"] = url
        payload = encode_snapshot(season)
        entry = season_entry(season, payload)
        season_path(baseline, entry).write_bytes(payload)
        index["seasons"].insert(0, entry)
    baseline.write_bytes(encode_snapshot(index))
    check_archive(baseline)
    return baseline


if __name__ == "__main__":
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        baseline = build_archive_baseline(root)
        with patch("nfl_analytics.history.datetime", wraps=datetime) as clock:
            clock.now.return_value = ARCHIVE_REPLAY_TIME
            backfill(
                (APPENDED_SEASON,),
                root / "checkpoints",
                DEFAULT_OUTPUT,
                source_dir=root / "sources",
                baseline=baseline,
                preserve_baseline=True,
            )
