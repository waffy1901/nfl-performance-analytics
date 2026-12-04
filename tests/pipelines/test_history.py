import json
import subprocess
import sys
from pathlib import Path

import polars as pl
import pytest
from build_history_fixture import REPLAY_SEASONS, write_sources
from nfl_analytics.history import backfill
from nfl_analytics.history_contract import (
    check_archive,
    read_history_season,
    season_path,
)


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

    season_path(output, entry).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum mismatch"):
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
