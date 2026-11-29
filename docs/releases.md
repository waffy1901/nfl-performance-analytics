# Publishing the dashboard

Use a Netlify Free project with Git-based production deploys disabled so the **Publish dashboard** workflow is the sole publisher. Set the GitHub repository variable `NETLIFY_PRODUCTION_URL` to the site's canonical HTTPS origin. In a GitHub `production` environment restricted to `main`, set `NETLIFY_SITE_ID` as a variable and `NETLIFY_AUTH_TOKEN` as a secret. [Netlify ZIP deploy API](https://docs.netlify.com/api-and-cli-guides/api-guides/get-started-with-api/#zip-file-method)

Dispatch the workflow on `main` with one of these modes.

| Mode | When to use it |
| --- | --- |
| `bootstrap` | The first release. The production snapshot URL must return HTTP 404. |
| `refresh` | Ingest and validate the latest two regular seasons. The window rolls over September 1 Eastern time. An identical snapshot ID skips the build and upload. |
| `app-only` | Publish app changes with the exact verified snapshot already on the site. |
| `history` | Build the 2016–2025 archive and publish it with the current two-season snapshot. An identical history index skips deployment. |

Once the archive is live, `refresh` and `app-only` carry forward its verified index and season files. The upload and production readback verify the snapshot, archive index, and every referenced season. Save the archive index SHA-256 with the snapshot and deploy IDs for restore verification. [Historical backfill](historical-backfill.md)

The workflow validates the data and smoke-tests the export before requesting Netlify credentials. It rechecks `main` and the live snapshot immediately before uploading the ZIP. A successful run confirms that Netlify published the submitted deploy and that the stable URL serves the verified snapshot with revalidation enabled.

Keep the snapshot and deploy IDs from the workflow summary together. If the upload status is unclear, inspect the live deploy and `/data/v1/snapshot.json` before dispatching again. The recovery drill in [#8](https://github.com/waffy1901/nfl-performance-analytics/issues/8) requires restoring a retained app and snapshot pair and verifying both on the production URL. Complete that drill before enabling the scheduled refresh.
