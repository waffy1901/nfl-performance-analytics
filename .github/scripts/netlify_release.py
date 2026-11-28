"""Read the production baseline and upload a verified static release to Netlify."""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

SNAPSHOT_PATH = "data/v1/snapshot.json"
NETLIFY_API = "https://api.netlify.com/api/v1"


class NoRedirects(HTTPRedirectHandler):
    """Use fixed origins for both the public readback and the authenticated API."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_url(url: str, *, data: bytes | None = None, headers: dict | None = None):
    return build_opener(NoRedirects()).open(
        Request(url, data, headers or {}), timeout=60 if data is not None else 20
    )


def production_url() -> str:
    value = os.environ["NETLIFY_PRODUCTION_URL"].rstrip("/")
    url = urlsplit(value)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.netloc != url.hostname
        or url.path
        or url.query
        or url.fragment
    ):
        raise ValueError(
            "NETLIFY_PRODUCTION_URL must be the canonical HTTPS site origin"
        )
    return value


def live_snapshot(origin: str) -> tuple[bytes | None, str]:
    try:
        with open_url(
            f"{origin}/{SNAPSHOT_PATH}", headers={"Cache-Control": "no-cache"}
        ) as response:
            return response.read(), response.headers.get("Cache-Control", "")
    except HTTPError as error:
        if error.code != 404:
            raise
        return None, ""


def write_github_file(variable: str, line: str) -> None:
    if destination := os.environ.get(variable):
        with Path(destination).open("a", encoding="utf-8") as file:
            print(line, file=file)


def fetch_baseline(destination: Path) -> None:
    mode = os.environ["RELEASE_MODE"]
    live, _ = live_snapshot(production_url())
    if mode == "bootstrap":
        if live is not None:
            raise ValueError("Bootstrap requires a 404 at the production snapshot URL")
    elif live is None:
        raise ValueError(
            "Production snapshot is missing. Use bootstrap for the first release."
        )
    else:
        destination.write_bytes(live)
    digest = sha256(live).hexdigest() if live is not None else ""
    write_github_file("GITHUB_OUTPUT", f"digest={digest}")


def verify_main() -> None:
    expected = os.environ["GITHUB_SHA"]
    local = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    remote = subprocess.check_output(
        ["git", "ls-remote", "--exit-code", "origin", "refs/heads/main"], text=True
    ).split()
    if (
        os.environ["GITHUB_REF"] != "refs/heads/main"
        or local != expected
        or remote != [expected, "refs/heads/main"]
    ):
        raise ValueError(
            "Release revision is no longer the current main. Dispatch a new run."
        )


def netlify_request(path: str, data: bytes | None = None) -> dict:
    token = os.environ["NETLIFY_AUTH_TOKEN"]
    if not token:
        raise ValueError("NETLIFY_AUTH_TOKEN is required in the production environment")
    headers = {"Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "application/zip"
    with open_url(f"{NETLIFY_API}/{path}", data=data, headers=headers) as response:
        return json.load(response)


def submitted_id(response: dict) -> str:
    deploy_id = response.get("id")
    if not isinstance(deploy_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", deploy_id):
        raise ValueError("Netlify response did not contain a usable deploy ID")
    return deploy_id


def published_id(site: dict) -> str | None:
    published = site.get("published_deploy")
    return submitted_id(published) if published else None


def verify_site(site: dict, site_id: str, origin: str) -> None:
    hosts = {
        urlsplit(site.get("ssl_url") or "").hostname,
        urlsplit(site.get("url") or "").hostname,
        site.get("custom_domain"),
        *(site.get("domain_aliases") or []),
    }
    if site.get("id") != site_id or urlsplit(origin).hostname not in hosts:
        raise ValueError("NETLIFY_PRODUCTION_URL does not belong to NETLIFY_SITE_ID")


def await_promotion(
    site_path: str, deploy_id: str, origin: str, expected_digest: str
) -> None:
    deadline = monotonic() + 120
    while monotonic() < deadline:
        deploy = netlify_request(f"{site_path}/deploys/{deploy_id}")
        if deploy["state"] == "error":
            raise ValueError(f"Netlify rejected deploy {deploy_id}")
        if (
            deploy["state"] == "ready"
            and published_id(netlify_request(site_path)) == deploy_id
        ):
            live, cache_control = live_snapshot(origin)
            if live is not None and sha256(live).hexdigest() == expected_digest:
                directives = {
                    value.strip().lower() for value in cache_control.split(",")
                }
                if "no-cache" not in directives:
                    raise ValueError("The live snapshot is missing its no-cache header")
                return
        sleep(5)
    raise ValueError(
        f"Timed out verifying published deploy and live snapshot for {deploy_id}"
    )


def publish(package: Path) -> None:
    expected_digest = os.environ["SNAPSHOT_DIGEST"]
    snapshot_id = os.environ["SNAPSHOT_ID"]
    baseline_digest = os.environ["BASELINE_DIGEST"]
    with ZipFile(package) as archive:
        snapshot = archive.read(SNAPSHOT_PATH)
        if (
            sha256(snapshot).hexdigest() != expected_digest
            or json.loads(snapshot)["snapshot_id"] != snapshot_id
        ):
            raise ValueError(
                "The release archive does not contain the verified snapshot"
            )
    payload = package.read_bytes()
    origin = production_url()
    site_id = str(UUID(os.environ["NETLIFY_SITE_ID"]))
    site_path = f"sites/{site_id}"
    site = netlify_request(site_path)
    verify_site(site, site_id, origin)
    previous_deploy = published_id(site)
    live, _ = live_snapshot(origin)
    if (sha256(live).hexdigest() if live is not None else "") != baseline_digest:
        raise ValueError(
            "The production snapshot changed after preparation. Dispatch a new run."
        )
    verify_main()

    write_github_file(
        "GITHUB_STEP_SUMMARY",
        f"- Previous Netlify deploy `{previous_deploy or 'none'}`",
    )
    title = f"GitHub Actions {os.environ['GITHUB_RUN_ID']}/{os.environ['GITHUB_RUN_ATTEMPT']}"
    try:
        deploy_id = submitted_id(
            netlify_request(
                f"{site_path}/deploys?{urlencode({'title': title})}", payload
            )
        )
        write_github_file(
            "GITHUB_STEP_SUMMARY", f"- Submitted Netlify deploy `{deploy_id}`"
        )
        await_promotion(site_path, deploy_id, origin, expected_digest)
    except (OSError, ValueError, KeyError) as error:
        raise ValueError(
            f"{error}. Check Netlify and the public snapshot before starting another release."
        ) from error

    write_github_file(
        "GITHUB_STEP_SUMMARY", f"- Verified snapshot `{snapshot_id}` on {origin}"
    )
    print(f"Verified Netlify deploy {deploy_id} with snapshot {snapshot_id}")


def release_seasons(now: datetime) -> tuple[int, int]:
    eastern = now.astimezone(ZoneInfo("America/New_York"))
    latest = eastern.year if eastern.month >= 9 else eastern.year - 1
    return latest - 1, latest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-main")
    commands.add_parser("seasons")
    commands.add_parser("baseline").add_argument("file", type=Path)
    commands.add_parser("publish").add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "check-main":
            verify_main()
        elif args.command == "seasons":
            print(*release_seasons(datetime.now().astimezone()))
        elif args.command == "baseline":
            fetch_baseline(args.file)
        else:
            publish(args.archive)
    except (
        OSError,
        ValueError,
        KeyError,
        BadZipFile,
        subprocess.CalledProcessError,
    ) as error:
        print(f"Release failed. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
