# Harvest refresh

The scheduled [Harvest API Sync](https://github.com/khanmjk/personametry/actions/workflows/harvest_sync.yml) starts at 07:00 UTC (09:00 Johannesburg) on main. GitHub can delay scheduled jobs. The workflow uses repository secrets HARVEST_ACCOUNT_ID and HARVEST_ACCESS_TOKEN. The browser never connects to Harvest.

1. The runner installs pinned ETL dependencies on Python 3.13 and runs the ETL tests.
2. It reads the last saved date, backs up seven days and fetches through today in Johannesburg. It follows Harvest v2 pagination links on the expected endpoint and retries timeouts, connection failures, rate limiting and selected server errors within limits.
3. It replaces matching IDs, preserves historical rows outside the batch and reconciles legacy overlap before discarding unnecessary free text on new records. It refuses empty overlap with known entries, missing pages, inconsistent totals where provided, duplicate IDs, invalid hours, shrinking history or a backwards date.
4. It stages both snapshots, validates that they match and projects the public fields. Only these two validated snapshots are committed together. A successful workflow completion triggers [Build and Deploy](https://github.com/khanmjk/personametry/actions/workflows/deploy.yml). Its normal push trigger is suppressed for the bot commit.
5. Verify the new [release](https://personametry.com/release.json), dashboard refresh time and last recorded date. The live data must be no older than two calendar days and cannot be from the future. A valid timer can have zero hours.

## Rerun

Use **Run workflow** on main only after resolving the cause. Confirm no concurrent sync. Inspect counts, last date, any overwritten records and the downstream deployment. A push of application code to main rehearses the API call against a disposable copy and discards the result. Only the sync workflow advances the stored data.

## Exceptions

An incremental sync cannot reconcile deletions or arbitrary corrections outside the overlap. Reconcile closed months against a private Harvest report. Review missing IDs and monthly totals before changing the history. Treat the legacy workbook importer as an offline migration tool. Do not commit a new workbook, overwrite either snapshot from an older checkout, or deploy a raw local build. A basic Umi build copies the unprojected files to dist. Only the validated, projected Pages artifact may be published.

See [incident response](incident-response.md) for recovery. [Harvest pagination reference](https://help.getharvest.com/api-v2/introduction/overview/pagination/)
