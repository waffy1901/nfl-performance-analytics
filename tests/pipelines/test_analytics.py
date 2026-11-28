import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import polars as pl
import pytest
from nfl_analytics import schedule_ingest
from nfl_analytics.analytics import build_analytics
from nfl_analytics.schedules import SOURCE_SCHEMA, normalize_games

FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.fixture
def schedules(monkeypatch, tmp_path) -> Path:
    rows = pl.read_csv(FIXTURES / "nflverse-schedule-2022.csv", schema=SOURCE_SCHEMA)
    monkeypatch.setattr(
        schedule_ingest.nflreadpy, "load_schedules", lambda *, seasons: rows
    )
    directory = tmp_path / "schedules"
    schedule_ingest.ingest_schedules([2022], directory)
    return directory


def test_reconciles_completed_season(schedules, tmp_path) -> None:
    output = build_analytics(schedules, tmp_path / "analytics")
    with duckdb.connect(str(output), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM team_game").fetchone() == (542,)
        assert db.execute("""
            SELECT count(*), sum(games_listed), sum(games_played),
                   sum(wins), sum(losses), sum(ties),
                   sum(points_for), sum(points_against), sum(point_differential)
            FROM team_season
        """).fetchone() == (32, 542, 542, 269, 269, 4, 11860, 11860, 0)
        assert db.execute("""
            SELECT franchise_id, games_played, wins, losses, ties,
                   points_for, points_against, point_differential, league_rank
            FROM team_season
            WHERE franchise_id IN ('ATL', 'BUF', 'CIN', 'IND', 'PIT')
            ORDER BY franchise_id
        """).fetchall() == [
            ("ATL", 17, 7, 10, 0, 365, 386, -21, 20),
            ("BUF", 16, 13, 3, 0, 455, 286, 169, 3),
            ("CIN", 16, 12, 4, 0, 418, 322, 96, 6),
            ("IND", 17, 4, 12, 1, 289, 427, -138, 29),
            ("PIT", 17, 9, 8, 0, 308, 346, -38, 11),
        ]
        assert db.execute("""
            SELECT win_percentage FROM team_season WHERE franchise_id = 'IND'
        """).fetchone()[0] == pytest.approx(4.5 / 17)
        assert db.execute("""
            SELECT franchise_id, league_rank
            FROM team_season WHERE league_rank <= 3
            ORDER BY league_rank, franchise_id
        """).fetchall() == [("KC", 1), ("PHI", 1), ("BUF", 3)]
        assert db.execute("""
            SELECT game_id, franchise_id, opponent_franchise_id, is_home,
                   points_for, points_against, outcome
            FROM team_game
            WHERE game_id IN ('2022_01_PIT_CIN', '2022_02_IND_JAX')
            ORDER BY game_id, franchise_id
        """).fetchall() == [
            ("2022_01_PIT_CIN", "CIN", "PIT", True, 20, 23, "L"),
            ("2022_01_PIT_CIN", "PIT", "CIN", False, 23, 20, "W"),
            ("2022_02_IND_JAX", "IND", "JAX", False, 0, 24, "L"),
            ("2022_02_IND_JAX", "JAX", "IND", True, 24, 0, "W"),
        ]
        assert db.execute("""
            SELECT date_part('year', last_final_date)
            FROM team_season WHERE franchise_id = 'ATL'
        """).fetchone() == (2023,)


def test_trends_and_ranks_are_independent_across_seasons(schedules, tmp_path) -> None:
    rows = pl.read_csv(FIXTURES / "synthetic-analytics-2026.csv", schema=SOURCE_SCHEMA)
    games = normalize_games(rows, 2026, as_of=datetime(2026, 10, 22, tzinfo=UTC))
    (schedules / "season=2026").mkdir()
    parquet = "season=2026/fixture.parquet"
    games.write_parquet(schedules / parquet)
    manifest_path = schedules / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["seasons"]["2026"] = {
        "season": 2026,
        "source_url": "https://example.com/schedules",
        "input_sha256": "0" * 64,
        "retrieved_at": "2026-10-22T00:00:00+00:00",
        "parquet_path": parquet,
        "game_count": games.height,
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    # An older partition may still be on disk after a manifest update.
    games.write_parquet(schedules / "season=2026" / "unreferenced.parquet")

    output = build_analytics(schedules, tmp_path / "analytics")
    with duckdb.connect(str(output), read_only=True) as db:
        assert db.execute("""
            SELECT season, franchise_id, games_listed, games_played,
                   games_scheduled, games_unresolved, wins, losses, ties,
                   win_percentage, points_for, points_against, point_differential,
                   first_final_date, last_final_date, league_rank
            FROM team_season
            WHERE franchise_id IN ('ATL', 'HOU', 'NYG') AND season = 2026
            ORDER BY franchise_id
        """).fetchall() == [
            (
                2026,
                "ATL",
                6,
                4,
                1,
                1,
                2,
                1,
                1,
                0.625,
                58,
                55,
                3,
                date(2026, 9, 13),
                date(2026, 10, 11),
                2,
            ),
            (
                2026,
                "HOU",
                1,
                0,
                0,
                1,
                0,
                0,
                0,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
            ),
            (
                2026,
                "NYG",
                1,
                0,
                1,
                0,
                0,
                0,
                0,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
            ),
        ]
        assert db.execute("""
            SELECT franchise_id, games_played, league_rank
            FROM team_season WHERE season = 2026 AND league_rank >= 3
            ORDER BY league_rank, franchise_id
        """).fetchall() == [("BUF", 1, 3), ("PIT", 2, 3), ("CHI", 1, 5), ("NO", 1, 5)]

        atlanta = db.execute("""
            SELECT season, week, kickoff_at_utc, outcome, game_number,
                   trailing_3_points_for, trailing_3_points_against
            FROM team_game WHERE season = 2026 AND franchise_id = 'ATL'
            ORDER BY game_number
        """).fetchall()
        assert atlanta == [
            (2026, 1, datetime(2026, 9, 13, 17), "L", 1, None, None),
            (2026, 3, None, "W", 2, None, None),
            (
                2026,
                2,
                datetime(2026, 10, 4, 17),
                "W",
                3,
                pytest.approx(37 / 3),
                pytest.approx(34 / 3),
            ),
            (
                2026,
                5,
                datetime(2026, 10, 11, 17),
                "T",
                4,
                pytest.approx(58 / 3),
                pytest.approx(41 / 3),
            ),
        ]
        assert db.execute("""
            SELECT season, game_number, trailing_3_points_for
            FROM team_game WHERE franchise_id = 'ATL' AND game_number = 1
            ORDER BY season
        """).fetchall() == [(2022, 1, None), (2026, 1, None)]
        assert db.execute("""
            SELECT season, parquet_path, game_count, retrieved_at_utc
            FROM schedule_sources ORDER BY season
        """).fetchall() == [
            (
                2022,
                manifest["seasons"]["2022"]["parquet_path"],
                284,
                datetime.fromisoformat(
                    manifest["seasons"]["2022"]["retrieved_at"]
                ).replace(tzinfo=None),
            ),
            (2026, parquet, 7, datetime(2026, 10, 22)),
        ]


def test_failed_build_keeps_previous_database(schedules, tmp_path) -> None:
    directory = tmp_path / "analytics"
    output = build_analytics(schedules, directory)
    previous = output.read_bytes()

    manifest = schedule_ingest.read_schedule_manifest(schedules / "manifest.json")
    partition = schedules / manifest["seasons"]["2022"]["parquet_path"]
    games = pl.read_parquet(partition, hive_partitioning=False)
    games.with_columns(
        pl.when(pl.col("game_id") == "2022_01_IND_HOU")
        .then(None)
        .otherwise(pl.col("home_score"))
        .alias("home_score")
    ).write_parquet(partition)

    with pytest.raises(ValueError, match="final without both scores"):
        build_analytics(schedules, directory)
    assert output.read_bytes() == previous
