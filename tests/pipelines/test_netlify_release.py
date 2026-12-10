"""Exercise the release boundary with a simulated Netlify project."""

import json
from datetime import UTC, datetime
from email.message import Message
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from zipfile import ZipFile

import pytest

SOURCE = Path(__file__).resolve().parents[2] / ".github/scripts/netlify_release.py"
SPEC = spec_from_file_location("netlify_release_workflow", SOURCE)
assert SPEC is not None and SPEC.loader is not None
release = module_from_spec(SPEC)
SPEC.loader.exec_module(release)

ORIGIN = "https://analytics.example.com"
SITE_ID = "aeb93ce7-252c-45e8-9fd4-82f5d3af89b6"
SITE_PATH = f"sites/{SITE_ID}"
PREVIOUS = b'{"snapshot_id":"previous"}'
CANDIDATE = b'{"snapshot_id":"candidate"}'
HOMEPAGE = (
    b'<title>Analytics</title><script src="/_next/static/chunks/app.js"></script>'
)
HISTORICAL_SEASON = b'{"season":2025}'
HISTORICAL_CHECKSUM = sha256(HISTORICAL_SEASON).hexdigest()
HISTORICAL_FILE = f"data/v1/history/2025-{HISTORICAL_CHECKSUM}.json"
PASSING_REPLAY = b'{"season":2025,"weeks":[]}'
REPLAY_CHECKSUM = sha256(PASSING_REPLAY).hexdigest()
REPLAY_FILE = f"data/v1/history/2025-passing-replay-{REPLAY_CHECKSUM}.json"
HISTORY_INDEX = json.dumps(
    {
        "seasons": [
            {
                "season": 2025,
                "sha256": HISTORICAL_CHECKSUM,
                "passing_replay_sha256": REPLAY_CHECKSUM,
            }
        ]
    }
).encode()


def test_release_window_rolls_over_in_eastern_time():
    assert release.release_seasons(datetime(2026, 9, 1, 3, 59, tzinfo=UTC)) == (
        2024,
        2025,
    )
    assert release.release_seasons(datetime(2026, 9, 1, 4, tzinfo=UTC)) == (2025, 2026)


def test_live_reads_retry_transient_failures_up_to_three_times(monkeypatch):
    attempts, waits = [], []

    def open_url(url, **kwargs):
        attempts.append(url)
        raise HTTPError(url, 503, "Unavailable", Message(), BytesIO())

    monkeypatch.setattr(release, "open_url", open_url)
    monkeypatch.setattr(release, "sleep", waits.append)
    with pytest.raises(HTTPError, match="503"):
        release.live_snapshot(ORIGIN)
    assert attempts == [f"{ORIGIN}/{release.SNAPSHOT_PATH}"] * 3
    assert waits == [1, 2]


def test_ambiguous_upload_is_never_retried(monkeypatch):
    uploads = []

    def open_url(url, *, data, **kwargs):
        uploads.append(data)
        raise TimeoutError("connection timed out")

    monkeypatch.setattr(release, "open_url", open_url)
    monkeypatch.setattr(release, "sleep", lambda _: pytest.fail("Unexpected retry"))
    with pytest.raises(TimeoutError):
        release.read_url(f"{release.NETLIFY_API}/{SITE_PATH}/deploys", data=b"ZIP")
    assert uploads == [b"ZIP"]


@pytest.mark.parametrize(
    ("mode", "body", "error"),
    [
        ("bootstrap", None, None),
        ("bootstrap", PREVIOUS, "requires a 404"),
        ("refresh", None, "snapshot is missing"),
        ("refresh", PREVIOUS, None),
        ("app-only", b"", None),
    ],
)
def test_baseline_fetch_respects_release_mode(monkeypatch, tmp_path, mode, body, error):
    destination = tmp_path / "baseline.json"
    output = tmp_path / "output"
    monkeypatch.setenv("RELEASE_MODE", mode)
    monkeypatch.setenv("NETLIFY_PRODUCTION_URL", ORIGIN)
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(release, "live_snapshot", lambda origin: (body, "no-cache"))

    if error:
        with pytest.raises(ValueError, match=error):
            release.fetch_baseline(destination)
        assert not destination.exists()
        assert not output.exists()
        return

    digest = sha256(body).hexdigest() if body is not None else ""
    assert release.fetch_baseline(destination) is None
    assert output.read_text() == f"digest={digest}\n"
    if body is not None:
        assert destination.read_bytes() == body


@pytest.mark.parametrize(
    "scenario",
    [
        "verified",
        "moved baseline",
        "moved history",
        "moved main",
        "upload failure",
        "changed archive",
        "changed replay",
        "wrong homepage",
    ],
)
def test_upload_requires_current_main_and_baseline(monkeypatch, tmp_path, scenario):
    package = tmp_path / "static-site.zip"
    summary = tmp_path / "summary"
    site = {
        "id": SITE_ID,
        "ssl_url": ORIGIN,
        "published_deploy": {"id": "previous-deploy"},
    }
    uploads = []

    with ZipFile(package, "w") as archive:
        archive.writestr("index.html", HOMEPAGE)
        archive.writestr(release.SNAPSHOT_PATH, CANDIDATE)
        archive.writestr(release.HISTORY_PATH, HISTORY_INDEX)
        archive.writestr(
            HISTORICAL_FILE,
            b"changed" if scenario == "changed archive" else HISTORICAL_SEASON,
        )
        archive.writestr(
            REPLAY_FILE, b"changed" if scenario == "changed replay" else PASSING_REPLAY
        )

    settings = {
        "NETLIFY_PRODUCTION_URL": ORIGIN,
        "NETLIFY_SITE_ID": SITE_ID,
        "APP_FINGERPRINT": sha256(b"/_next/static/chunks/app.js").hexdigest(),
        "SNAPSHOT_DIGEST": sha256(CANDIDATE).hexdigest(),
        "SNAPSHOT_ID": json.loads(CANDIDATE)["snapshot_id"],
        "BASELINE_DIGEST": sha256(PREVIOUS).hexdigest(),
        "HISTORY_DIGEST": sha256(HISTORY_INDEX).hexdigest(),
        "HISTORY_BASELINE_DIGEST": "",
        "GITHUB_RUN_ID": "12",
        "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_STEP_SUMMARY": str(summary),
    }
    for name, value in settings.items():
        monkeypatch.setenv(name, value)

    def api(path, data=None):
        if data is not None:
            uploads.append((path, data))
            if scenario == "upload failure":
                raise OSError("network ended during upload")
            site["published_deploy"] = {"id": "candidate-deploy"}
            return {"id": "candidate-deploy"}
        if path == SITE_PATH:
            return site
        assert path == f"{SITE_PATH}/deploys/candidate-deploy"
        return {
            "state": "ready",
            "deploy_ssl_url": "https://candidate-deploy--analytics.netlify.app",
        }

    def live_snapshot(origin):
        assert origin == ORIGIN
        if scenario == "moved baseline":
            return b"another snapshot", "no-cache"
        return (CANDIDATE if uploads else PREVIOUS), "public, no-cache"

    def verify_main():
        if scenario == "moved main":
            raise ValueError("revision is no longer current")

    def live_asset(origin, path):
        assert origin == ORIGIN
        if path == "":
            if scenario == "wrong homepage":
                return HOMEPAGE.replace(b"app.js", b"old-app.js"), ""
            return HOMEPAGE + b'<script src="/.netlify/scripts/hud"></script>', ""
        if path == release.HISTORY_PATH:
            return (
                HISTORY_INDEX if uploads or scenario == "moved history" else None
            ), "public, no-cache"
        assert uploads
        return {HISTORICAL_FILE: HISTORICAL_SEASON, REPLAY_FILE: PASSING_REPLAY}[
            path
        ], "public, immutable"

    monkeypatch.setattr(release, "netlify_request", api)
    monkeypatch.setattr(release, "live_snapshot", live_snapshot)
    monkeypatch.setattr(release, "live_asset", live_asset)
    monkeypatch.setattr(release, "verify_main", verify_main)
    clock = iter([0, 0, 121])
    monkeypatch.setattr(release, "monotonic", lambda: next(clock))
    monkeypatch.setattr(release, "sleep", lambda _: None)

    if scenario == "verified":
        release.publish(package)
        message = summary.read_text()
        assert "previous-deploy" in message
        assert "candidate-deploy" in message
        assert "https://candidate-deploy--analytics.netlify.app" in message
        assert settings["APP_FINGERPRINT"] in message
        assert "Verified snapshot" in message
        assert sha256(HISTORY_INDEX).hexdigest() in message
    elif scenario in {"moved baseline", "moved history"}:
        with pytest.raises(ValueError, match="Production data changed"):
            release.publish(package)
    elif scenario == "moved main":
        with pytest.raises(ValueError, match="revision is no longer current"):
            release.publish(package)
    elif scenario in {"changed archive", "changed replay"}:
        with pytest.raises(ValueError, match="changed archive file"):
            release.publish(package)
    else:
        with pytest.raises(ValueError, match="Check Netlify and the public snapshot"):
            release.publish(package)
        assert "Verified snapshot" not in summary.read_text()

    if scenario in {"verified", "upload failure", "wrong homepage"}:
        assert uploads == [
            (f"{SITE_PATH}/deploys?title=GitHub+Actions+12%2F1", package.read_bytes())
        ]
    else:
        assert not uploads


@pytest.mark.parametrize("missing", [None, HISTORICAL_FILE, REPLAY_FILE])
def test_fetch_history_baseline_checks_all_public_files(monkeypatch, tmp_path, missing):
    destination = tmp_path / "old" / "history.json"
    outputs = tmp_path / "outputs"
    monkeypatch.setenv("NETLIFY_PRODUCTION_URL", ORIGIN)
    monkeypatch.setenv("GITHUB_OUTPUT", str(outputs))

    def live_asset(origin, path):
        assert origin == ORIGIN
        if path == release.HISTORY_PATH:
            return HISTORY_INDEX, "no-cache"
        if path == missing:
            return None, ""
        return {HISTORICAL_FILE: HISTORICAL_SEASON, REPLAY_FILE: PASSING_REPLAY}[
            path
        ], "immutable"

    monkeypatch.setattr(release, "live_asset", live_asset)
    if missing is None:
        release.fetch_history_baseline(destination)
        assert destination.read_bytes() == HISTORY_INDEX
        assert (
            destination.parent / HISTORICAL_FILE.removeprefix("data/v1/")
        ).read_bytes() == HISTORICAL_SEASON
        assert (
            destination.parent / REPLAY_FILE.removeprefix("data/v1/")
        ).read_bytes() == PASSING_REPLAY
        assert sha256(HISTORY_INDEX).hexdigest() in outputs.read_text()
    else:
        with pytest.raises(ValueError, match="Missing or changed live archive file"):
            release.fetch_history_baseline(destination)
        assert not destination.exists()
