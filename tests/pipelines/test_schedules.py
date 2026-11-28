import json
from datetime import UTC, date, datetime, timedelta
from fcntl import LOCK_EX, flock
from pathlib import Path

import polars as pl
import pytest
from nfl_analytics import schedule_ingest
from nfl_analytics.schedules import (
    GAME_SCHEMA,
    SOURCE_SCHEMA,
    normalize_games,
    project_schedule_fields,
)
from nfl_analytics.teams import Team, teams_for_season
from nflreadpy.config import get_config
from polars.testing import assert_frame_equal

FIXTURES = Path(__file__).parents[1] / "fixtures"
AS_OF = datetime(2026, 11, 28, 21, 34, tzinfo=UTC)


@pytest.fixture
def completed() -> pl.DataFrame:
    return pl.read_csv(FIXTURES / "nflverse-schedule-2022.csv", schema=SOURCE_SCHEMA)


@pytest.fixture
def edges() -> pl.DataFrame:
    return pl.read_csv(FIXTURES / "nflverse-schedule-edges.csv", schema=SOURCE_SCHEMA)


def _ingest_fixture(monkeypatch, rows: pl.DataFrame, output_dir: Path) -> dict:
    monkeypatch.setattr(
        schedule_ingest.nflreadpy, "load_schedules", lambda *, seasons: rows
    )
    return schedule_ingest.ingest_schedules([2022], output_dir)["seasons"]["2022"]


def _correct_score(rows: pl.DataFrame) -> pl.DataFrame:
    target = pl.col("game_id") == "2022_01_IND_HOU"
    return rows.with_columns(
        pl.when(target).then(21).otherwise(pl.col("away_score")).alias("away_score"),
        pl.when(target).then(-1).otherwise(pl.col("result")).alias("result"),
        pl.when(target).then(41).otherwise(pl.col("total")).alias("total"),
    )


def test_replay_completed_season(monkeypatch, tmp_path, completed) -> None:
    calls = []

    def load(*, seasons: list[int]) -> pl.DataFrame:
        calls.append(seasons)
        assert get_config().cache_mode == "off"
        assert get_config().timeout == 20
        return completed.reverse() if len(calls) == 1 else completed

    monkeypatch.setattr(schedule_ingest.nflreadpy, "load_schedules", load)
    original_config = get_config().model_dump()
    first = schedule_ingest.ingest_schedules([2022], tmp_path)
    entry = first["seasons"]["2022"]
    parquet = tmp_path / entry["parquet_path"]
    original_bytes = parquet.read_bytes()
    original_mtime = parquet.stat().st_mtime_ns
    assert json.loads((tmp_path / "manifest.json").read_text()) == first
    assert entry["season"] == 2022
    assert entry["source_url"] == schedule_ingest.SOURCE_URL
    assert (
        entry["input_sha256"]
        == "7ab3c95431346c28cde068950c24ec0486428230b22fef0e043db2a9d0e84e67"
    )
    assert datetime.fromisoformat(entry["retrieved_at"]).utcoffset() == timedelta(0)

    second = schedule_ingest.ingest_schedules([2022, 2022], tmp_path)["seasons"]["2022"]
    assert get_config().model_dump() == original_config
    assert second["parquet_path"] == entry["parquet_path"]
    assert second["input_sha256"] == entry["input_sha256"]
    assert parquet.stat().st_mtime_ns == original_mtime
    assert parquet.read_bytes() == original_bytes
    replay_dir = tmp_path / "replay"
    replay = schedule_ingest.ingest_schedules([2022], replay_dir)["seasons"]["2022"]
    assert calls == [[2022]] * 3
    assert (replay_dir / replay["parquet_path"]).read_bytes() == original_bytes

    games = pl.read_parquet(parquet, hive_partitioning=False)
    assert games.schema == GAME_SCHEMA
    assert games.height == entry["game_count"] == 284
    assert games.filter(pl.col("game_type") == "REG").height == 271
    assert games.filter(pl.col("status") == "final").height == 284
    assert games["game_id"].is_sorted()
    assert "2022_17_BUF_CIN" not in games["game_id"]
    assert games.filter(pl.col("game_id") == "2022_01_IND_HOU").select(
        "away_score", "home_score"
    ).row(0) == (20, 20)
    assert (
        games.filter(pl.col("game_id") == "2022_02_IND_JAX")["away_score"].item() == 0
    )


def test_resolves_current_and_historical_teams(edges) -> None:
    current = teams_for_season(2026)
    expected = "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LA LAC LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS"
    assert set(current) == set(expected.split())
    assert {team.franchise_id for team in current.values()} == set(current)
    assert "HOU" not in teams_for_season(1999)
    assert teams_for_season(2002)["HOU"].name == "Houston Texans"
    assert teams_for_season(2020)["WAS"].name == "Washington Football Team"
    assert teams_for_season(2022)["WAS"].name == "Washington Commanders"

    historical = project_schedule_fields(edges.filter(pl.col("season") == 2015))
    games = normalize_games(historical, 2015, as_of=AS_OF)
    assert [
        Team(*row) for row in games.select("home_franchise_id", "home_team_name").rows()
    ] == [
        Team("LV", "Oakland Raiders"),
        Team("LAC", "San Diego Chargers"),
        Team("LA", "St. Louis Rams"),
    ]
    assert "STL" not in teams_for_season(2016)
    assert "SD" not in teams_for_season(2017)
    assert "OAK" not in teams_for_season(2020)


def test_source_game_status_and_kickoff(edges) -> None:
    scheduled = edges.filter(pl.col("season") == 2026)
    kickoff = datetime(2026, 11, 29, 18, tzinfo=UTC)
    before = normalize_games(scheduled, 2026, as_of=kickoff - timedelta(minutes=1)).row(
        0, named=True
    )
    assert before["kickoff_at"] == kickoff
    assert before["status"] == "scheduled"
    assert before["away_score"] is None and before["home_score"] is None
    after = normalize_games(scheduled, 2026, as_of=kickoff).row(0, named=True)
    assert after["status"] == "unresolved"

    one_score = scheduled.with_columns(pl.lit(0).alias("away_score"))
    unresolved = normalize_games(one_score, 2026, as_of=AS_OF).row(0, named=True)
    assert unresolved["status"] == "unresolved"
    assert unresolved["away_score"] is None and unresolved["home_score"] is None

    no_kickoff = normalize_games(
        edges.filter(pl.col("season") == 1999), 1999, as_of=AS_OF
    ).row(0, named=True)
    assert no_kickoff["status"] == "final"
    assert no_kickoff["kickoff_at"] is None
    rescheduled = normalize_games(
        edges.filter(pl.col("season") == 2020), 2020, as_of=AS_OF
    ).row(0, named=True)
    assert rescheduled["game_id"] == "2020_12_BAL_PIT"
    assert rescheduled["game_date"] == date(2020, 12, 2)
    assert rescheduled["kickoff_at"] == datetime(2020, 12, 2, 20, 40, tzinfo=UTC)


def test_rejects_schema_drift_and_conflicting_scores(completed) -> None:
    with pytest.raises(ValueError, match="Source field home_score"):
        project_schedule_fields(completed.drop("home_score"))
    with pytest.raises(ValueError, match="duplicate game IDs"):
        project_schedule_fields(pl.concat([completed, completed.head(1)]))
    conflicting = completed.head(1).with_columns(pl.lit(-1).alias("total"))
    with pytest.raises(ValueError, match="negative score or point total"):
        normalize_games(conflicting, 2022, as_of=AS_OF)
    conflicting = completed.head(1).with_columns(pl.lit(999).alias("result"))
    with pytest.raises(ValueError, match="inconsistent scores"):
        normalize_games(conflicting, 2022, as_of=AS_OF)


def test_incomplete_season_cannot_publish_partial_batch(
    monkeypatch, tmp_path, completed, edges
) -> None:
    _ingest_fixture(monkeypatch, completed, tmp_path)
    manifest = (tmp_path / "manifest.json").read_bytes()
    files = list(tmp_path.glob("season=*/*.parquet"))

    incomplete = edges.filter(pl.col("season") == 2024)
    candidate = pl.concat([_correct_score(completed), incomplete])
    monkeypatch.setattr(
        schedule_ingest.nflreadpy, "load_schedules", lambda *, seasons: candidate
    )
    with pytest.raises(ValueError, match="Season 2024 has .* regular-season games"):
        schedule_ingest.ingest_schedules([2022, 2024], tmp_path)

    assert (tmp_path / "manifest.json").read_bytes() == manifest
    assert list(tmp_path.glob("season=*/*.parquet")) == files


def test_lost_final_cannot_replace_last_good(monkeypatch, tmp_path, completed) -> None:
    entry = _ingest_fixture(monkeypatch, completed, tmp_path)
    partial = completed.with_columns(
        pl.when(pl.col("game_id") == "2022_01_IND_HOU")
        .then(None)
        .otherwise(pl.col("home_score"))
        .alias("home_score"),
    )
    with pytest.raises(
        ValueError, match="lost a previously final result for 2022_01_IND_HOU"
    ):
        _ingest_fixture(monkeypatch, partial, tmp_path)

    assert (
        json.loads((tmp_path / "manifest.json").read_text())["seasons"]["2022"] == entry
    )


def test_interrupted_publish_keeps_previous_snapshot(
    monkeypatch, tmp_path, completed
) -> None:
    initial = _ingest_fixture(monkeypatch, completed, tmp_path)
    manifest_path = tmp_path / "manifest.json"
    previous = manifest_path.read_bytes()
    replace = Path.replace

    def interrupt(source: Path, destination: Path):
        if destination == manifest_path:
            raise OSError("interrupted before manifest replacement")
        return replace(source, destination)

    corrected = _correct_score(completed)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            _ingest_fixture(patch, corrected, tmp_path)
    assert manifest_path.read_bytes() == previous
    recovered = _ingest_fixture(monkeypatch, corrected, tmp_path)
    assert recovered["parquet_path"] != initial["parquet_path"]
    games = pl.read_parquet(
        tmp_path / recovered["parquet_path"], hive_partitioning=False
    )
    assert_frame_equal(
        games, normalize_games(project_schedule_fields(corrected), 2022, as_of=AS_OF)
    )


@pytest.mark.parametrize("recover", [False, True])
def test_download_retries_are_bounded(
    monkeypatch, tmp_path, completed, recover
) -> None:
    _ingest_fixture(monkeypatch, completed, tmp_path)
    manifest = (tmp_path / "manifest.json").read_bytes()
    attempts = []
    delays = []

    def load(*, seasons: list[int]) -> pl.DataFrame:
        attempts.append(seasons)
        if recover and len(attempts) == 3:
            return completed
        raise ConnectionError("simulated source failure")

    monkeypatch.setattr(schedule_ingest, "sleep", delays.append)
    monkeypatch.setattr(schedule_ingest.nflreadpy, "load_schedules", load)
    if recover:
        schedule_ingest.ingest_schedules([2022], tmp_path)
    else:
        with pytest.raises(RuntimeError, match="after 3 attempts"):
            schedule_ingest.ingest_schedules([2022], tmp_path)
        assert (tmp_path / "manifest.json").read_bytes() == manifest
    assert attempts == [[2022]] * 3
    assert delays == [1, 2]


def test_another_writer_cannot_start(tmp_path) -> None:
    with (tmp_path / ".ingest.lock").open("a") as lock:
        flock(lock, LOCK_EX)
        with pytest.raises(RuntimeError, match="already running"):
            schedule_ingest.ingest_schedules([2022], tmp_path)
