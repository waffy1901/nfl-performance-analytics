# Publishing the dashboard

Use a Netlify Free project with Git-based production deploys disabled so the **Publish dashboard** workflow is the sole publisher. Set the GitHub repository variable `NETLIFY_PRODUCTION_URL` to the site's canonical HTTPS origin. In a GitHub `production` environment restricted to `main`, set `NETLIFY_SITE_ID` as a variable and `NETLIFY_AUTH_TOKEN` as a secret. [Netlify ZIP deploy API](https://docs.netlify.com/api-and-cli-guides/api-guides/get-started-with-api/#zip-file-method)

## Refresh and release

Use **Actions → Publish dashboard → Run workflow** on `main`, or run `gh workflow run publish.yml --ref main -f mode=refresh` after late results arrive. Select one of these modes.

| Mode | When to use it |
| --- | --- |
| `bootstrap` | The first release. The production snapshot URL must return HTTP 404. |
| `refresh` | Ingest and validate the latest two regular seasons. The window rolls over September 1 Eastern time. An identical snapshot ID skips the build and upload. |
| `app-only` | Publish app changes with the exact verified snapshot already on the site. |
| `history` | Build the 2016–2025 archive and publish it with the current two-season snapshot. An identical history index skips deployment. |

Once the archive is live, `refresh` and `app-only` carry forward its verified index and season files. A changed release must pass the static export and gzip budgets before the deploy job obtains credentials. The deploy job rechecks `main` and the live data before uploading the ZIP, then verifies the published Netlify deploy, homepage asset fingerprint, dashboard snapshot and archive on production. [Historical backfill](historical-backfill.md)

## Weekly schedule and notifications

The scheduled `refresh` runs Tuesdays at 9 a.m. in `America/New_York`, including after daylight saving changes. It runs only when the repository variable `SCHEDULED_REFRESH_ENABLED` is `true`. [GitHub timezone scheduling](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

- **Pause future scheduled runs** Run `gh variable set SCHEDULED_REFRESH_ENABLED --body false` from the repository. Manual dispatch remains available. To pause all publishing for a restore, use the paired rollback steps below.
- **Resume** Confirm the workflow is enabled and the production restore drill passed. Run `gh variable set SCHEDULED_REFRESH_ENABLED --body true` and check the next Tuesday run in Actions. [Rollback drill](https://github.com/waffy1901/nfl-performance-analytics/issues/13) · [Schedule activation](https://github.com/waffy1901/nfl-performance-analytics/issues/14)

The dashboard shows the latest included final for the selected season. Its delay warning begins after 9 a.m. Eastern on the Wednesday following the expected Tuesday refresh for the oldest outstanding game. Completed seasons keep their coverage dates. Pull request CI checks the warning with a fixed browser clock and covers the deadline across the daylight-saving change. [Snapshot contract](../contracts/v1/snapshot.md)

In GitHub personal **Settings → Notifications → Actions**, enable web or email notifications and select failed workflows only. GitHub notifies the scheduled workflow's associated actor, usually the person who last edited the cron or re-enabled the workflow. Check the failed run's annotations and summary for the failing stage, validation details, and publish decision. [GitHub workflow notifications](https://docs.github.com/en/actions/concepts/workflows-and-actions/notifications-for-workflow-runs)

GitHub can delay or drop scheduled runs under load and disables them after 60 days of repository inactivity in public repositories. If an enabled schedule has no completed refresh or unchanged-data decision by Wednesday at 9 a.m. Eastern, inspect **Actions → Publish dashboard**, re-enable a disabled workflow with `gh workflow enable publish.yml` if no rollback is in progress, and dispatch a manual `refresh`. Confirm the schedule variable and check the next Tuesday run. [GitHub schedule behavior](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) · [Re-enable a workflow](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)

### Refresh verification

- **First scheduled refresh** The [schedule-triggered run](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46879551962) started on `main` at commit `57fdc80f58206cad6506e10cceb5569085b8da22` on Wednesday, December 2, 2026 at 7:17:09 a.m. Eastern. It published at 7:18:12 a.m. and completed at 7:18:24 a.m., before the 9 a.m. fallback cutoff. The refresh added two 2026 regular-season finals, bringing coverage to 179 through November 30 (Week 12), and retained all 272 regular-season finals for 2025. The [promotion job](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46879551962/job/143455115471) matched the current [Netlify deploy](https://app.netlify.com/projects/nfl-performance-analytics/deploys/6b100c83907f4baede925e49) `6b100c83907f4baede925e49` and the [live snapshot](https://nfl-performance-analytics.netlify.app/data/v1/snapshot.json) ID `198f920ccd549ff8943661e49816d9ae5ef3e611c552d4971db0d7918b5374f9`. No manual fallback was needed.
- **Changed** The refresh added nine 2026 finals, bringing coverage to 177 finals through November 29, 2026. It retained all 272 regular-season finals for 2025 and verified Netlify deploy `6b0cd1ba72fc415432afd744`. [Changed refresh](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46335207231)
- **Unchanged** The refresh kept the live snapshot ID and skipped the build, artifact upload, and Netlify promotion. [Unchanged refresh](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46224363345)
- **Rejected** The isolated Actions drill removed a final result from a fixture and ran the same candidate validator as production. GitHub recorded a failed run and an error annotation. The baseline fixture hash matched, staging produced no publish output, and the promotion gate skipped. Before and after the drill, Netlify served deploy `6b0cd1ba72fc415432afd744` with the same homepage fingerprint, snapshot ID and SHA-256, and all ten archive files. [Validation drill](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46335605349)

## Incident triage

1. Open the failed Actions run and note the failed stage, run and attempt, code revision, snapshot IDs, and coverage. Schedule ingestion and transient HTTP reads have up to three attempts. Invalid input, a regressed snapshot, or an export over budget fails preparation before any upload. Fix the input or code and dispatch from current `main`.
2. If the upload or verification failed, look for `GitHub Actions <run>/<attempt>` in **Netlify → Deploys** or use the submitted deploy ID from the summary. The ZIP is submitted once. Check the published deploy pointer and the app and data identifiers below before dispatching again. A ready deploy can still be unpublished. If the submitted release is live and matches, record the reconciled result. If the previous release is still live, wait for any outstanding deploy to settle before deciding whether to dispatch again.
3. If a bad release is live, pause the publisher before restoring a known-good app and data pair. Keep the release paused until the live readback matches.

## Paired rollback and readback

1. Record the intended current deploy and the retained rollback target. Use their Actions runs and Netlify permalinks to record each commit, deploy ID, homepage asset fingerprint, snapshot ID and SHA-256, and archive index SHA-256 when present. A drill needs two verified releases with distinct app fingerprints and snapshot IDs.
2. Disable **Publish dashboard** with `gh workflow disable publish.yml` to pause manual and scheduled dispatch. Cancel queued runs and check for in-flight uploads. Let any submitted deploy reach a known state, then recheck the production pointer before changing it.
3. Open the retained successful deploy in Netlify and use **Publish Deploy**, or call the Netlify restore API with the recorded site and deploy IDs. Verify which deploy is marked published and compare the app and data at the canonical production origin against the retained permalink or recorded checksums. Check the history index and its referenced files when the target includes the archive. [Netlify rollback and deploy retention](https://docs.netlify.com/deploy/manage-deploys/manage-deploys-overview/#rollbacks) · [Netlify restore API](https://open-api.netlify.com/#tag/deploy/operation/restoreSiteDeploy)
4. For the drill, publish the original intended deploy again and repeat the readback. Record both transitions with timestamps and evidence in this runbook and #13. Re-enable **Publish dashboard** after production matches the intended release. During an incident, keep `SCHEDULED_REFRESH_ENABLED` unset or `false` until the incident is resolved.

Use the production origin and each retained deploy permalink in turn. These checks require Bash, `curl`, `jq`, and Python 3.

```bash
set -o pipefail
origin=https://nfl-performance-analytics.netlify.app
curl -fsS -H 'Cache-Control: no-cache' "$origin/" |
  python3 .github/scripts/netlify_release.py fingerprint
curl -fsS -H 'Cache-Control: no-cache' "$origin/data/v1/snapshot.json" |
  jq -er '.snapshot_id'
curl -fsS -H 'Cache-Control: no-cache' "$origin/data/v1/snapshot.json" |
  shasum -a 256
```

### November 29, 2026 drill

The bootstrap and the November 29 refresh provide distinct app and snapshot pairs. The intermediate archive deploy shares the refresh's app fingerprint. The Actions runs tie each commit to a deploy. The deploy permalinks verify the app and data identifiers. [Bootstrap run](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46198394783) · [Archive run](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46222279542) · [Refresh run](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46335207231)

| Identifier | Earlier release | Intended current release |
| --- | --- | --- |
| Commit | `e261579c64bf8c8ab80eb4d33efbc133f468101b` | `743fa4c45b06fa37b0116f27dad26fb314bcac1e` |
| Netlify deploy | [6b0b5a2b1f76ae4b58618536](https://6b0b5a2b1f76ae4b58618536--nfl-performance-analytics.netlify.app) | [6b0cd1ba72fc415432afd744](https://6b0cd1ba72fc415432afd744--nfl-performance-analytics.netlify.app) |
| Homepage asset fingerprint | `a92a4adc21b8afbfe066b663d709f1f1999a0ca99d70c79c308116756680d3f8` | `e64ea6186291fd9a6cad53743ac046b188a27601adab3e424afa6f5a3d79be7d` |
| Snapshot ID | `397c45bb847760ac16c49dd83aa4ac521a595ce31fc5142c4db700474eaf6a99` | `f6f5ca4b1f8a25dfc9ad65799faba30ac1d0a3feb73ed0820dd1637500fa7de9` |
| Snapshot SHA-256 | `676d0ff16cf2301374ce3aff69de3006a0692c1ac3865a849b503550a3d4a650` | `ed3aacfe949dae371b6ab96805c571a3b4337339aa6972b9145d737c7de6b2ff` |
| Archive index SHA-256 | HTTP 404 | `7ae4ad3363cc4860c6c3c0d9538dfc97733f640850fe088e7fd4d193cce81d55` |

At 8:32:48 p.m. Eastern, **Publish dashboard** was disabled with no unfinished publish runs. Netlify reported no linked Git repository. Each production readback matched the expected deploy ID, homepage fingerprint, snapshot ID, and snapshot SHA-256.

| Restore accepted (ET) | Production verified (ET) | Release verified |
| --- | --- | --- |
| 8:32:51 p.m. | 8:32:54 p.m. | Bootstrap. Archive index returned HTTP 404. |
| 8:32:58 p.m. | 8:33:03 p.m. | November 29 refresh. Archive index and all ten season files matched. |

Both restores reused the retained deploys. The workflow was active again at 8:33:05 p.m. Eastern, with the schedule gated throughout the drill.

## Budgets and recurring cost checks

Pull request CI and the publish workflow measure the exported bytes with gzip level 6. The frontend limit is the sum of compressed Next.js JavaScript and CSS across both routes, including shared files once. The history page loads its index and one season at a time. The November 28 archive deploy provides the production baseline. [Production release](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46222279542)

| Exported asset | Production gzip bytes | CI limit |
| --- | ---: | ---: |
| Frontend JavaScript and CSS | 197,392 | 256 KiB |
| Dashboard snapshot | 21,610 | 128 KiB |
| Archive index | 5,135 | 16 KiB |
| Largest of ten archive season files | 13,535 | 24 KiB each |

On November 28, 2026, Netlify showed Free Legacy at $0.00 and no paid invoice receipts. Legacy usage is metered in bandwidth and build minutes. The project had two production deploys, both on November 28 Eastern time. GitHub's November Actions usage showed $0 billed after discounts. This is a month-to-date readback. [Netlify Legacy billing](https://docs.netlify.com/manage/accounts-and-billing/billing/billing-for-legacy-plans/billing-for-legacy-plans/) · [GitHub Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage)

- **Weekly** Check the release summary for errors, unchanged skips, payload sizes and deploy IDs. Count production publishes from Netlify Deploys for the current billing period and reconcile them with the successful Actions summaries. In **Netlify → Usage & billing**, check the plan and team usage against its limits. Track bandwidth and build minutes on Legacy. Track credits, deploys, bandwidth and requests on credit-based Free, which currently has a 300-credit hard limit and charges 15 credits per production deploy. Pause scheduled publishing while investigating unexpected usage or forecast exhaustion. [Netlify credit usage](https://docs.netlify.com/manage/accounts-and-billing/billing/billing-for-credit-based-plans/how-credits-work/)
- **At billing close** Record the period, published deploy count, usage and applicable limits, and actual Netlify charges under **Usage & billing → Invoices**. In **GitHub → Settings → Billing and licensing → Usage**, review Actions billed spend for the project and check that it still uses standard hosted runners on a public repository. Record the total before claiming a verified $0 billing period. [Netlify invoice history](https://docs.netlify.com/manage/accounts-and-billing/billing/manage-payments/#find-payment-history-or-invoices)
