"""Stage a deterministic, test-only snapshot without contacting nflverse."""

import argparse
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import polars as pl
from nfl_analytics import schedule_ingest
from nfl_analytics.analytics import build_analytics
from nfl_analytics.schedules import SOURCE_SCHEMA
from nfl_analytics.snapshot import DEFAULT_OUTPUT, build_snapshot

REPLAYED_AT = datetime(2023, 11, 2, 16, tzinfo=UTC)
SCORES_MISSING = dict.fromkeys(("away_score", "home_score", "result", "total"))
DELAYED_RESULT = "2023_08_LV_NO"


class ReplayClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return REPLAYED_AT.astimezone(tz)


def build_fixture_models(
    directory: Path, *, missing_final: str | None = None
) -> tuple[Path, Path]:
    """Replay real 2022 plus a redated copy with an active-season cutoff."""
    completed = pl.read_csv(
        Path(__file__).parents[1] / "fixtures" / "nflverse-schedule-2022.csv",
        schema=SOURCE_SCHEMA,
    )
    active = []
    for row in completed.filter(pl.col("game_type") == "REG").iter_rows(named=True):
        day = date.fromisoformat(row["gameday"]) + timedelta(weeks=52)
        game_id = row["game_id"].replace("2022_", "2023_", 1)
        row.update(game_id=game_id, season=2023, gameday=day.isoformat())
        if day >= REPLAYED_AT.date() or game_id in {DELAYED_RESULT, missing_final}:
            row.update(SCORES_MISSING)
        active.append(row)
    # Restore the canceled 2022 game as a scheduled row in the derived slate.
    active.append(
        {
            "game_id": "2023_17_BUF_CIN",
            "season": 2023,
            "game_type": "REG",
            "week": 17,
            "gameday": "2024-01-01",
            "gametime": "20:15",
            "away_team": "BUF",
            "home_team": "CIN",
            **SCORES_MISSING,
        }
    )

    rows = pl.concat([completed, pl.DataFrame(active, schema=SOURCE_SCHEMA)])
    schedules = directory / "schedules"
    with (
        patch.object(schedule_ingest, "_fetch_schedules", return_value=rows),
        patch.object(schedule_ingest, "datetime", ReplayClock),
    ):
        schedule_ingest.ingest_schedules([2022, 2023], schedules)
    return schedules, build_analytics(schedules, directory / "analytics")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="nfl-snapshot-fixture-") as directory:
        schedules, database = build_fixture_models(Path(directory))
        print(
            build_snapshot(database, schedules, args.output, generated_at=REPLAYED_AT)
        )


if __name__ == "__main__":
    main()
