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

The scheduled `refresh` is Tuesday at 9 a.m. `America/New_York` in both standard and daylight time. It skips until the repository variable `SCHEDULED_REFRESH_ENABLED` is `true`. Complete and record the production restore drill in #13 before setting the variable as part of #14. Manual runs are available while the schedule is gated. [Rollback drill](https://github.com/waffy1901/nfl-performance-analytics/issues/13) · [Schedule activation](https://github.com/waffy1901/nfl-performance-analytics/issues/14)

The dashboard shows the latest included final for the selected season. Its delay warning begins after 9 a.m. Eastern on the Wednesday following the expected Tuesday refresh for the oldest outstanding game. Completed seasons keep their coverage dates. Pull request CI checks the warning with a fixed browser clock and covers the deadline across the daylight-saving change. [Snapshot contract](../contracts/v1/snapshot.md)

In GitHub personal **Settings → Notifications → Actions**, enable web or email notifications and select failed workflows only. GitHub notifies the scheduled workflow's associated actor, usually the person who last edited the cron or re-enabled the workflow. Check the failed run's annotations and summary for the failing stage, validation details, and publish decision. [GitHub workflow notifications](https://docs.github.com/en/actions/concepts/workflows-and-actions/notifications-for-workflow-runs)

GitHub can delay or drop scheduled runs under load and disables them after 60 days of repository inactivity in public repositories. If an enabled schedule has no completed refresh or unchanged-data decision by Wednesday at 9 a.m. Eastern, inspect **Actions → Publish dashboard**, re-enable a disabled workflow with `gh workflow enable publish.yml` if no rollback is in progress, and dispatch a manual `refresh`. Confirm the schedule variable and check the next Tuesday run. [GitHub schedule behavior](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) · [Re-enable a workflow](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)

## Incident triage

1. Open the failed Actions run and note the failed stage, run and attempt, code revision, snapshot IDs, and coverage. Schedule ingestion and transient HTTP reads have up to three attempts. Invalid input, a regressed snapshot, or an export over budget fails preparation before any upload. Fix the input or code and dispatch from current `main`.
2. If the upload or verification failed, look for `GitHub Actions <run>/<attempt>` in **Netlify → Deploys** or use the submitted deploy ID from the summary. The ZIP is submitted once. Check the published deploy pointer and the app and data identifiers below before dispatching again. A ready deploy can still be unpublished. If the submitted release is live and matches, record the reconciled result. If the previous release is still live, wait for any outstanding deploy to settle before deciding whether to dispatch again.
3. If a bad release is live, pause the publisher before restoring a known-good app and data pair. Keep the release paused until the live readback matches.

## Paired rollback and readback

1. Record the intended current deploy and the retained rollback target. Use their Actions runs and Netlify permalinks to record each commit, deploy ID, homepage asset fingerprint, snapshot ID and SHA-256, and archive index SHA-256 when present. A drill needs two verified releases with distinct app fingerprints and snapshot IDs.
2. Disable **Publish dashboard** with `gh workflow disable publish.yml` to pause manual and scheduled dispatch. Cancel queued runs and check for in-flight uploads. Let any submitted deploy reach a known state, then recheck the production pointer before changing it.
3. Open the retained successful deploy in Netlify and use **Publish Deploy** to restore the atomic release. Verify which deploy is marked published and compare the app and data at the canonical production origin against the retained permalink or recorded checksums. Check the history index and its referenced files when the target includes the archive. [Netlify rollback and deploy retention](https://docs.netlify.com/deploy/manage-deploys/manage-deploys-overview/#rollbacks)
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

Both retained November 28 deploys serve snapshot `397c45bb847760ac16c49dd83aa4ac521a595ce31fc5142c4db700474eaf6a99`. A local refresh against nflverse staged the same snapshot, so the new release path selected a skip. The drill in #13 needs a verified release with a distinct snapshot ID. [Bootstrap release](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46198394783) · [Archive release](https://github.com/waffy1901/nfl-performance-analytics/actions/runs/46222279542)

| Release | Commit | Deploy ID | Homepage asset fingerprint prefix |
| --- | --- | --- | --- |
| Bootstrap | `e261579` | `6b0b5a2b1f76ae4b58618536` | `a92a4adc21b8` |
| Archive | `29a0e29` | `6b0ba1ac21ac613e574cef2f` | `e64ea6186291` |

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
