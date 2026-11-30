---
name: nfl-dashboard-release
description: Plan, publish, verify, or roll back NFL Performance Analytics dashboard releases. Use for release mode selection, ambiguous Netlify uploads, production readback, and paired app and data recovery.
---

# NFL dashboard release

Use the release runbook for dispatch, triage, and restore steps. Keep planning and verification read-only. Change GitHub workflow or Netlify production state only when the requested operation authorizes it. [Release runbook](../../../docs/releases.md)

## Select a release mode

Use **Publish dashboard** (`publish.yml`) on current `main`. Choose the mode from the requested change and the live baseline.

| Mode | Use when |
| --- | --- |
| `bootstrap` | This is the first release and the production snapshot URL returns HTTP 404. Resolve other read errors before choosing a mode. |
| `refresh` | New results need to be published for the two current regular seasons. An unchanged snapshot ID skips the build and upload. |
| `app-only` | App changes need to ship with the exact verified live snapshot. Use this for an app fix even when there are no new results. |
| `history` | The 2016–2025 archive needs to be built or updated alongside the exact live snapshot. An unchanged archive index skips deployment. |

Once the archive is live, `refresh` and `app-only` carry forward its verified index and season files. Use the Actions summary for the publish or skip decision, code revision, run and attempt, and expected release identifiers. [Publish workflow](../../../.github/workflows/publish.yml)

## Verify production and reconcile uploads

Use the canonical `NETLIFY_PRODUCTION_URL` for live readback. Get the expected identifiers for a new release from the Actions summary or prepared export. For a restore, use the retained deploy permalink or recorded checksums. If any expected value is unavailable, report the readback as incomplete. A Netlify deploy can be ready without being published.

- Check Netlify's published deploy ID before and after the public reads. Require the expected ID both times.
- Read the homepage and `/data/v1/snapshot.json` with `Cache-Control: no-cache`. Use the runbook's `fingerprint` command for the homepage asset fingerprint. Compare the snapshot's `snapshot_id` and the SHA-256 of its response bytes. Require `no-cache` in the snapshot and, when present, archive index response headers.
- Compare the SHA-256 of `/data/v1/history.json` and verify every season file against the checksum in the index. The release script's read-only `history-baseline` command downloads and verifies these files using `NETLIFY_PRODUCTION_URL`. Use a fresh scratch path for each read. When the expected release has no archive, require HTTP 404 for its index. [Release script](../../../.github/scripts/netlify_release.py)

After an ambiguous upload or verification failure, use the submitted deploy ID or find `GitHub Actions <run>/<attempt>` in Netlify Deploys. The ZIP submission happens once. If the candidate is published and every readback matches, record it as reconciled. If the previous release is still live, wait until outstanding submissions settle and verify its readback before deciding on a fresh dispatch from current `main`. Investigate a mismatched readback before declaring success or retrying. If a bad release is confirmed live, use the paired restore.

## Restore the app and data together

1. Record the intended current release and a retained known-good target from their Actions runs and deploy permalinks. Capture each commit, deploy ID, homepage asset fingerprint, snapshot ID and SHA-256, and archive index SHA-256 or expected 404. Use distinct fingerprints and snapshot IDs for a drill.
2. Disable the entire publisher with `gh workflow disable publish.yml`. Cancel queued publish runs. Wait for active runs and any submitted deploys to settle, then recheck the published pointer before restoring.
3. Use **Publish Deploy** on the retained target in Netlify or the runbook's restore API. Verify the restored deploy and its app, snapshot, and archive at the canonical production origin using the checks above.
4. During a drill, reinstate the original intended deploy and repeat the full readback. Record both transitions with timestamps and evidence. Re-enable the workflow once production matches the intended release. If an incident is still open, keep `SCHEDULED_REFRESH_ENABLED` unset or false before re-enabling the workflow. [Recorded rollback and reinstatement](../../../docs/releases.md#november-29-2026-drill)
