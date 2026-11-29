"""Exercise the refresh decision and export budget gates used by Actions."""

from functools import partial
from importlib import import_module
from pathlib import Path

import pytest
from build_snapshot_fixture import REPLAYED_AT, build_fixture_models
from nfl_analytics.schedule_ingest import read_schedule_manifest
from nfl_analytics.snapshot import build_snapshot

SCRIPTS = Path(__file__).resolve().parents[2] / ".github/scripts"


@pytest.fixture
def prepare(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return import_module("prepare_release")


@pytest.fixture(scope="module")
def releases(tmp_path_factory):
    versions = {}
    for label, missing in [("earlier", "2023_08_CAR_ATL"), ("later", None)]:
        directory = tmp_path_factory.mktemp(label)
        schedules, database = build_fixture_models(directory, missing_final=missing)
        snapshot = directory / "snapshot.json"
        build_snapshot(database, schedules, snapshot, generated_at=REPLAYED_AT)
        versions[label] = (schedules, database, snapshot)
    return versions


@pytest.mark.parametrize(
    ("before", "after", "publish"),
    [
        ("earlier", "later", "true"),
        ("later", "later", "false"),
        ("later", "earlier", None),
    ],
)
def test_refresh_records_changed_unchanged_and_invalid_input(
    monkeypatch, tmp_path, prepare, releases, before, after, publish
):
    schedules, database, _ = releases[after]
    baseline = releases[before][2]
    outputs = tmp_path / "outputs"
    summary = tmp_path / "summary"
    public = tmp_path / "public"
    monkeypatch.setenv("GITHUB_OUTPUT", str(outputs))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(prepare, "PUBLIC", public)
    monkeypatch.setattr(
        prepare,
        "ingest_schedules",
        lambda _: read_schedule_manifest(schedules / "manifest.json"),
    )
    monkeypatch.setattr(prepare, "build_analytics", lambda: database)
    monkeypatch.setattr(
        prepare, "build_snapshot", partial(build_snapshot, schedule_dir=schedules)
    )

    if publish is None:
        original = baseline.read_bytes()
        with pytest.raises(ValueError, match="lost a previously final result"):
            prepare.stage_release("refresh", baseline, None)
        assert not outputs.exists()
        assert baseline.read_bytes() == original
        assert not (public / prepare.SNAPSHOT_PATH).exists()
        assert "Validate the candidate snapshot failed" in summary.read_text()
    else:
        prepare.stage_release("refresh", baseline, None)
        assert f"publish={publish}" in outputs.read_text().splitlines()
        coverage = summary.read_text()
        assert "| 2022 | 284 | 32 | 542 | 271 | 0 | 0 | 2023-01-08 |" in coverage
        assert ("Skip publish" in coverage) is (publish == "false")


def test_app_only_release_preserves_the_live_snapshot(
    monkeypatch, tmp_path, prepare, releases
):
    baseline = releases["later"][2]
    outputs = tmp_path / "outputs"
    public = tmp_path / "public"
    monkeypatch.setenv("GITHUB_OUTPUT", str(outputs))
    monkeypatch.setattr(prepare, "PUBLIC", public)
    monkeypatch.setattr(
        prepare, "ingest_schedules", lambda _: pytest.fail("Unexpected fetch")
    )

    prepare.stage_release("app-only", baseline, None)

    assert (public / prepare.SNAPSHOT_PATH).read_bytes() == baseline.read_bytes()
    assert "publish=true" in outputs.read_text().splitlines()


@pytest.mark.parametrize(
    ("budget", "asset"),
    [
        ("FRONTEND_GZIP_BUDGET", "Frontend JS and CSS"),
        ("GZIP_BUDGET", "Dashboard snapshot"),
    ],
)
def test_export_budget_blocks_the_actual_files(
    monkeypatch, tmp_path, prepare, budget, asset
):
    output = tmp_path / "outputs"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    script = tmp_path / "_next/static/chunks/dashboard.js"
    script.parent.mkdir(parents=True)
    script.write_text("console.log('dashboard')")
    snapshot = tmp_path / prepare.SNAPSHOT_PATH
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text('{"schema_version":1}')

    monkeypatch.setattr(prepare, budget, 1)
    with pytest.raises(ValueError, match=asset):
        prepare.check_export(tmp_path)
    assert not output.exists()
