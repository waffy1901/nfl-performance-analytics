from datetime import date, timedelta
from pathlib import Path
from shutil import copyfile

import duckdb
import pytest
from build_snapshot_fixture import REPLAYED_AT, build_fixture_models
from nfl_analytics import snapshot_contract
from nfl_analytics.snapshot import _freshness_deadline, build_snapshot
from nfl_analytics.snapshot_contract import content_id, encode_snapshot, read_snapshot


@pytest.fixture(scope="module")
def replay(tmp_path_factory) -> tuple[Path, Path, Path]:
    directory = tmp_path_factory.mktemp("dashboard-replay")
    schedules, database = build_fixture_models(directory)
    output = directory / "snapshot.json"
    build_snapshot(database, schedules, output, generated_at=REPLAYED_AT)
    return schedules, database, output


def test_replay_includes_league_results_trends_and_freshness(replay) -> None:
    snapshot = read_snapshot(replay[2])
    active, completed = snapshot["seasons"]
    assert [active["season"], completed["season"]] == [2023, 2022]
    assert len(active["teams"]) == len(completed["teams"]) == 32
    assert active["stale_after"] == "2023-11-01T13:00:00Z"
    assert completed["stale_after"] is None
    assert completed["last_final_date"] == "2023-01-08"
    assert sum(team["games_unresolved"] for team in active["teams"]) == 2
    assert sum(team["games_played"] for team in completed["teams"]) == 542
    teams = {team["franchise_id"]: team for team in completed["teams"]}
    assert [
        teams["ATL"][field]
        for field in ("wins", "losses", "point_differential", "league_rank")
    ] == [
        7,
        10,
        -21,
        20,
    ]
    pit_games = teams["PIT"]["games"]
    assert [game["trailing_3_points_for"] for game in pit_games[:3]] == [
        None,
        None,
        sum(game["points_for"] for game in pit_games[:3]) / 3,
    ]


def test_freshness_deadline_tracks_eastern_time_across_dst() -> None:
    assert _freshness_deadline(date(2026, 10, 25)) == "2026-10-28T13:00:00Z"
    assert _freshness_deadline(date(2026, 11, 1)) == "2026-11-04T14:00:00Z"


def test_retrieval_only_refresh_keeps_the_content_id(replay, tmp_path) -> None:
    schedules, database, previous = replay
    later_db = tmp_path / "later.duckdb"
    copyfile(database, later_db)
    with duckdb.connect(str(later_db)) as connection:
        connection.execute("""
            UPDATE schedule_sources
            SET retrieved_at_utc = retrieved_at_utc + INTERVAL '1 minute'
        """)
    output = tmp_path / "later.json"
    identifier = build_snapshot(
        later_db,
        schedules,
        output,
        baseline=previous,
        generated_at=REPLAYED_AT + timedelta(minutes=1),
    )
    assert identifier == read_snapshot(previous)["snapshot_id"]
    assert output.read_bytes() != previous.read_bytes()


def test_failed_candidate_preserves_the_staged_snapshot(replay, tmp_path) -> None:
    schedules, database, previous = replay
    broken_db = tmp_path / "broken.duckdb"
    copyfile(database, broken_db)
    with duckdb.connect(str(broken_db)) as connection:
        connection.execute("""
            DELETE FROM team_game
            WHERE season = 2022 AND franchise_id = 'ATL' AND is_home
        """)
    staged = tmp_path / "snapshot.json"
    original = previous.read_bytes()
    staged.write_bytes(original)

    with pytest.raises(ValueError, match="Analytics and schedule results disagree"):
        build_snapshot(broken_db, schedules, staged)
    assert staged.read_bytes() == original


def test_previously_final_game_cannot_disappear_from_a_valid_candidate(
    replay, tmp_path
) -> None:
    _, _, previous = replay
    schedules, database = build_fixture_models(
        tmp_path, missing_final="2023_08_CAR_ATL"
    )
    candidate = tmp_path / "candidate.json"
    build_snapshot(database, schedules, candidate, generated_at=REPLAYED_AT)
    assert (
        read_snapshot(candidate)["snapshot_id"]
        != read_snapshot(previous)["snapshot_id"]
    )

    with pytest.raises(
        ValueError, match="lost a previously final result for 2023_08_CAR_ATL"
    ):
        build_snapshot(
            database, schedules, candidate, baseline=previous, generated_at=REPLAYED_AT
        )


def test_check_rejects_an_unsupported_metric_version_and_an_invalid_id(
    replay, tmp_path
) -> None:
    candidate = tmp_path / "candidate.json"
    snapshot = read_snapshot(replay[2])
    snapshot["metric_definition_version"] = 2
    candidate.write_bytes(encode_snapshot(snapshot))
    with pytest.raises(ValueError, match="metric_definition_version"):
        read_snapshot(candidate)

    snapshot["metric_definition_version"] = 1
    snapshot["snapshot_id"] = "0" * 64
    candidate.write_bytes(encode_snapshot(snapshot))
    with pytest.raises(ValueError, match="ID does not match"):
        read_snapshot(candidate)


def test_check_reconciles_counts_even_with_a_matching_hash(replay, tmp_path) -> None:
    candidate = tmp_path / "candidate.json"
    snapshot = read_snapshot(replay[2])
    snapshot["seasons"][0]["teams"][0]["wins"] += 1
    snapshot["snapshot_id"] = content_id(snapshot)
    candidate.write_bytes(encode_snapshot(snapshot))

    with pytest.raises(ValueError, match="wins does not match"):
        read_snapshot(candidate)


def test_check_enforces_gzip_budget(replay, monkeypatch) -> None:
    monkeypatch.setattr(snapshot_contract, "GZIP_BUDGET", 1)
    with pytest.raises(ValueError, match="gzip bytes"):
        read_snapshot(replay[2])
