import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import polars as pl
import pytest
from build_history_fixture import REPLAY_SEASONS, write_sources
from nfl_analytics.history import backfill
from nfl_analytics.history_contract import (
    check_archive,
    passing_replay_path,
    read_history_season,
    read_passing_replay,
    season_path,
)
from nfl_analytics.snapshot_contract import encode_snapshot


def test_resumes_after_missing_source_without_replacing_public_archive(tmp_path):
    sources = tmp_path / "raw"
    write_sources(sources)
    output = tmp_path / "history.json"
    checkpoints = tmp_path / "checkpoints"
    missing = sources / "play_by_play_2023.parquet"
    asset = missing.read_bytes()
    missing.unlink()
    output.write_bytes(b"Last published archive")

    with pytest.raises(FileNotFoundError, match=missing.name):
        backfill(REPLAY_SEASONS, checkpoints, output, source_dir=sources)
    manifest = checkpoints / "season=2022" / "manifest.json"
    initial = manifest.read_bytes()
    assert output.read_bytes() == b"Last published archive"
    assert not (checkpoints / "season=2023" / "manifest.json").exists()

    missing.write_bytes(asset)
    (sources / "stats_player_week_2022.parquet").unlink()
    backfill(REPLAY_SEASONS, checkpoints, output, source_dir=sources)
    index = check_archive(output)
    assert [season["season"] for season in index["seasons"]] == [2023, 2022]
    player_games = pl.read_parquet(
        manifest.parent / json.loads(initial)["revision"] / "player_game.parquet"
    )
    assert player_games.height == player_games.n_unique(["game_id", "player_id"]) == 542
    assert manifest.read_bytes() == initial

    first_archive = output.read_bytes()
    backfill(REPLAY_SEASONS, checkpoints, output, source_dir=tmp_path / "absent")
    assert check_archive(output) == index
    assert output.read_bytes() == first_archive


def test_refresh_preserves_checkpoint_and_index_on_duplicate_player_games(tmp_path):
    sources = tmp_path / "raw"
    write_sources(sources)
    output = tmp_path / "history.json"
    checkpoints = tmp_path / "checkpoints"
    backfill([2022], checkpoints, output, source_dir=sources)
    initial = output.read_bytes()
    manifest = checkpoints / "season=2022" / "manifest.json"
    initial_checkpoint = manifest.read_bytes()
    source = sources / "stats_player_week_2022.parquet"
    players = pl.read_parquet(source)
    pl.concat([players, players.head(1)]).write_parquet(source)

    with pytest.raises(ValueError, match="duplicate player games"):
        backfill([2022], checkpoints, output, source_dir=sources, refresh=True)
    assert check_archive(output)["seasons"][0]["season"] == 2022
    assert output.read_bytes() == initial
    assert manifest.read_bytes() == initial_checkpoint


def test_null_stats_weighted_efficiency_and_stable_traded_player(tmp_path):
    sources = tmp_path / "raw"
    write_sources(sources)
    path = sources / "stats_player_week_2022.parquet"
    rows = pl.read_parquet(path)
    atl = rows.filter(pl.col("team") == "ATL")["player_id"][0]
    pit = rows.filter(pl.col("team") == "PIT")["player_id"][0]
    # Use a single identity for two non-overlapping appearances on different teams.
    rows.with_columns(
        pl.when((pl.col("team") == "ATL") & (pl.col("week") == 1))
        .then(pl.lit(pit))
        .otherwise(pl.col("player_id"))
        .alias("player_id")
    ).write_parquet(path)
    output = tmp_path / "history.json"
    checkpoints = tmp_path / "checkpoints"
    backfill([2022], checkpoints, output, source_dir=sources)
    entry = check_archive(output)["seasons"][0]
    season = read_history_season(season_path(output, entry).read_bytes())
    falcons = next(team for team in season["teams"] if team["franchise_id"] == "ATL")
    missing = next(week for week in falcons["weeks"] if week["week"] == 1)
    assert missing["passing_yards"] is None
    assert missing["epa_per_play"] is None and missing["success_rate"] is None
    assert missing["rated_plays"] == 0 and missing["eligible_plays"] == 2
    assert falcons["passing_yards"] is None
    assert falcons["rated_plays"] == 33 and falcons["eligible_plays"] == 35
    assert falcons["epa_per_play"] == pytest.approx(19 / 33, abs=0.0005)
    assert falcons["success_rate"] == pytest.approx(17 / 33, abs=0.00005)
    assert [
        leader["yards"] for leader in season["leaderboards"]["passing_yards"]
    ] == sorted(
        (leader["yards"] for leader in season["leaderboards"]["passing_yards"]),
        reverse=True,
    )
    manifest = checkpoints / "season=2022" / "manifest.json"
    player_seasons = pl.read_parquet(
        manifest.parent
        / json.loads(manifest.read_bytes())["revision"]
        / "player_season.parquet"
    )
    traded = player_seasons.filter(pl.col("player_id") == pit).row(0, named=True)
    assert traded["franchise_ids"] == ["ATL", "PIT"]
    assert traded["passing_yards"] is None
    assert traded["games_recorded"] == 18
    assert player_seasons.filter(pl.col("player_id") == atl)["games_recorded"][0] == 16
    boards = season["player_efficiency"]
    assert pit not in {row["player_id"] for row in boards["passing_yards"]["players"]}
    runner = next(
        row for row in boards["rushing_yards"]["players"] if row["player_id"] == pit
    )
    assert runner["franchise_ids"] == ["ATL", "PIT"]
    assert runner["yards"] == 18 * 75
    assert runner["opportunities"] == traded["carries"]

    season_path(output, entry).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum mismatch"):
        check_archive(output)


def test_defense_uses_opponents_raw_plays_and_validates_advanced_stats(tmp_path):
    sources = tmp_path / "raw"
    write_sources(sources)
    path = sources / "play_by_play_2022.parquet"
    plays = pl.read_parquet(path)
    # Atlanta's Week 2 opponent defends three rated plays against Atlanta
    # and two in every other game. New Orleans faces no rated plays all year.
    plays.with_columns(
        pl.when(
            pl.col("game_id").str.contains("_NO(?:_|$)") & (pl.col("posteam") != "NO")
        )
        .then(None)
        .when(pl.col("posteam") != "ATL")
        .then(0.0)
        .otherwise(pl.col("epa"))
        .alias("epa")
    ).write_parquet(path)
    output = tmp_path / "history.json"
    backfill([2022], tmp_path / "checkpoints", output, source_dir=sources)
    [entry] = check_archive(output)["seasons"]
    season = read_history_season(season_path(output, entry).read_bytes())
    teams = {team["franchise_id"]: team for team in season["teams"]}
    assert teams["LA"]["defense"] == {
        "epa_per_play": round(4 / 35, 3),
        "success_rate": round(2 / 35, 4),
        "rated_plays": 35,
        "eligible_plays": 35,
    }
    assert teams["NO"]["defense"] == {
        "epa_per_play": None,
        "success_rate": None,
        "rated_plays": 0,
        "eligible_plays": 34,
    }
    assert teams["ATL"]["defense"]["epa_per_play"] == 0
    assert teams["ATL"]["defense"]["success_rate"] == 0
    teams["LA"]["defense"]["epa_per_play"] = 0.5
    with pytest.raises(ValueError, match="Inconsistent defensive epa_per_play"):
        read_history_season(encode_snapshot(season))
    teams["LA"]["defense"]["epa_per_play"] = round(4 / 35, 3)
    passing = season["player_efficiency"]["passing_yards"]
    assert len(passing["players"]) > 10
    passing["players"][0]["opportunities"] = passing["minimum"] - 1
    with pytest.raises(ValueError, match="Invalid player efficiency"):
        read_history_season(encode_snapshot(season))


def test_legacy_checkpoint_adds_efficiency_offline_without_rewriting_it(tmp_path):
    sources = tmp_path / "raw"
    write_sources(sources)
    output = tmp_path / "history.json"
    checkpoints = tmp_path / "checkpoints"
    backfill([2022], checkpoints, output, source_dir=sources)
    [entry] = check_archive(output)["seasons"]
    manifest = checkpoints / "season=2022" / "manifest.json"
    checkpoint = json.loads(manifest.read_bytes())
    path = manifest.parent / checkpoint["revision"] / "season.json"
    season = json.loads(path.read_bytes())
    del season["player_efficiency"]
    for team in season["teams"]:
        del team["defense"]
    legacy = encode_snapshot(season)
    read_history_season(legacy)
    path.write_bytes(legacy)
    checkpoint["files"]["season.json"] = {
        "bytes": len(legacy),
        "sha256": sha256(legacy).hexdigest(),
    }
    manifest.write_bytes(encode_snapshot(checkpoint))
    backfill([2022], checkpoints, output, source_dir=tmp_path / "absent")
    assert check_archive(output)["seasons"] == [entry]
    assert path.read_bytes() == legacy


def test_passing_replay_carries_byes_and_ranks_complete_totals_by_player_id(tmp_path):
    sources = tmp_path / "raw"
    write_sources(sources)
    source = sources / "stats_player_week_2022.parquet"
    rows = pl.read_parquet(source).with_columns(
        pl.lit(0, dtype=pl.Int64).alias("attempts")
    )
    traded, tied, missing_yards, missing_attempts = (
        f"00-{number:07d}" for number in range(100, 104)
    )
    # Pittsburgh had a Week 9 bye. The traded player next appears for Atlanta.
    assert rows.filter((pl.col("team") == "PIT") & (pl.col("week") == 9)).is_empty()
    appearances = [
        (8, "PIT", traded, "Traded passer", 250, 24),
        (8, "CAR", missing_yards, "Missing yards", 400, 30),
        (8, "BUF", missing_attempts, "Missing attempts", 450, 32),
        (9, "CAR", missing_yards, "Missing yards", None, 25),
        (9, "BUF", missing_attempts, "Missing attempts", 400, None),
        (9, "NO", tied, "Other passer", 250, 25),
        (10, "ATL", traded, "Traded passer", 275, 29),
        (10, "CAR", missing_yards, "Missing yards", 380, 28),
        (10, "BUF", missing_attempts, "Missing attempts", 385, 27),
    ]
    players = []
    for week, team, player_id, name, yards, attempts in appearances:
        game = rows.filter((pl.col("team") == team) & (pl.col("week") == week)).row(
            0, named=True
        )
        players.append(
            dict(
                game,
                player_id=player_id,
                player_display_name=name,
                passing_yards=yards,
                attempts=attempts,
            )
        )
    pl.concat([rows, pl.DataFrame(players, schema=rows.schema)]).write_parquet(source)

    output = tmp_path / "history.json"
    backfill([2022], tmp_path / "checkpoints", output, source_dir=sources)
    [entry] = check_archive(output)["seasons"]
    season = read_history_season(season_path(output, entry).read_bytes())
    path = passing_replay_path(output, entry)
    replay = read_passing_replay(path.read_bytes(), season)
    weeks = {frame["week"]: frame["leaders"] for frame in replay["weeks"]}

    assert list(weeks) == list(range(1, 19))
    assert weeks[7] == []
    assert [player["player_id"] for player in weeks[8]] == [
        missing_attempts,
        missing_yards,
        traded,
    ]
    assert [(player["player_id"], player["yards"]) for player in weeks[9]] == [
        (traded, 250),
        (tied, 250),
    ]
    assert weeks[9][0]["franchise_ids"] == ["PIT"]
    assert [(player["player_id"], player["yards"]) for player in weeks[10]] == [
        (traded, 525),
        (tied, 250),
    ]
    assert weeks[10][0]["franchise_ids"] == ["ATL", "PIT"]
    assert weeks[18] == weeks[10] == season["leaderboards"]["passing_yards"]

    weeks[18][0]["yards"] += 1
    with pytest.raises(ValueError, match="Final passing replay frame disagrees"):
        read_passing_replay(encode_snapshot(replay), season)
    path.write_bytes(encode_snapshot(replay))
    with pytest.raises(ValueError, match="Passing replay checksum mismatch"):
        check_archive(output)


def test_history_cli_builds_checks_and_appends_offline(tmp_path):
    sources = tmp_path / "raw"
    write_sources(sources)
    baseline = tmp_path / "baseline" / "history.json"
    candidate = tmp_path / "candidate" / "history.json"
    cli = Path(sys.executable).with_name("nfl-backfill-history")
    command = [
        str(cli),
        "--source-dir",
        str(sources),
        "--output-dir",
        str(tmp_path / "checkpoints"),
    ]

    subprocess.run(
        [*command, "--season", "2022", "--output", str(baseline)], check=True
    )
    subprocess.run(
        [
            *command,
            "--append",
            "--season",
            "2023",
            "--baseline",
            str(baseline),
            "--output",
            str(candidate),
        ],
        check=True,
    )
    subprocess.run(
        [str(cli), "--check", str(candidate), "--baseline", str(baseline)],
        check=True,
    )

    [prior] = check_archive(baseline)["seasons"]
    added, retained = check_archive(candidate)["seasons"]
    assert added["season"] == 2023
    assert retained == prior
    assert (
        season_path(candidate, retained).read_bytes()
        == season_path(baseline, prior).read_bytes()
    )
    assert (
        passing_replay_path(candidate, retained).read_bytes()
        == passing_replay_path(baseline, prior).read_bytes()
    )
