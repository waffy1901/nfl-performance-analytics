from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import duckdb
import polars as pl
import pytest
from nfl_analytics import schedule_ingest
from nfl_analytics.schedules import SOURCE_SCHEMA

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location(
    "benchmark_backfill_workflow", ROOT / ".github/scripts/benchmark_backfill.py"
)
assert SPEC is not None and SPEC.loader is not None
benchmark = module_from_spec(SPEC)
SPEC.loader.exec_module(benchmark)


@pytest.fixture
def replay(monkeypatch):
    rows = pl.read_csv(
        ROOT / "tests/fixtures/nflverse-schedule-2022.csv", schema=SOURCE_SCHEMA
    )
    calls = []

    def fetch(seasons):
        calls.append(seasons)
        return rows

    monkeypatch.setattr(schedule_ingest, "_fetch_schedules", fetch)
    return calls


def test_benchmark_reports_counts_and_successful_rerun(tmp_path, replay):
    report = benchmark.run_benchmark(tmp_path, (2022,))

    assert replay == [[2022], [2022]]
    assert "| 2022 | 284 | 271 | 542 | 32 |" in report
    assert "| **Combined trial** | 284 | 271 | 542 | 32 |" in report
    assert "Rerun reused `season=2022/" in report
    assert "passed v1 validation" in report


def test_benchmark_rejects_duplicate_keys_on_rerun(monkeypatch, tmp_path, replay):
    build = benchmark.build_analytics

    def build_with_duplicate(schedule_dir, output_dir):
        database = build(schedule_dir, output_dir)
        if len(replay) == 2:
            with duckdb.connect(str(database)) as connection:
                connection.execute(
                    "INSERT INTO team_game SELECT * FROM team_game LIMIT 1"
                )
        return database

    monkeypatch.setattr(benchmark, "build_analytics", build_with_duplicate)

    with pytest.raises(ValueError, match="duplicate records"):
        benchmark.run_benchmark(tmp_path, (2022,))
