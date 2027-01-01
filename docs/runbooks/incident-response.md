# Personametry operations

Start with [Actions](https://github.com/khanmjk/personametry/actions), the [live manifest](https://personametry.com/release.json) and [the dashboard](https://personametry.com/). Record Johannesburg time, run links, commit, first failing step, last known good revision, visible impact and recovery evidence in the journal. Keep data, secrets and personal context out of logs.

## Daily checks

- Confirm a successful [Harvest sync](harvest_data_refresh.md) and a downstream build within 30 hours. A skipped deploy after failed sync does not count. A later documentation-only commit need not match the live SHA.
- Check the deploy log for the exact revision, manifest digest validation and successful byte comparisons of index.html and the three JSON payloads. A manual recheck is possible with `python3 scripts/check_live.py <deployed-sha>`. Without EXPECTED_MANIFEST this verifies consistency against the published manifest only.
- Check recent data, a historical year, Sleep comparisons, Work/Life with sleep toggled and optimizer readiness. The pre-release suite exercises all eleven routes in Chrome. It cannot guarantee every chart value or every client browser.

## Recovery decisions

| Failure | Response |
| --- | --- |
| No scheduled run | Check whether schedules remain enabled, runner availability and default branch. Use workflow dispatch on current main when the cause is resolved. |
| Harvest authentication, schema, pagination or totals | Leave the last good data in place. Check provider status and API changes. Resolve credentials privately. Reproduce contract changes with fixtures before resuming. |
| Registry or install failure | Inspect the first error. Retry an intermittent fetch once on current main. Reconcile manifest and lock together for deterministic failures. Never delete the lock as a workaround. |
| Tests, dates or browser error | Isolate in a branch at current main. Add a minimal regression case, fix it and require all checks. No retry loop. |
| Missing Pages artifact or provider failure | The job waits 30 seconds, checks main and retries the same artifact once. Check Pages status and run ID. Never deploy a superseded commit. |
| Live digest or browser mismatch | Check the custom domain and deployment status after propagation. If still wrong, treat as an incident since the release may already be live. Revert only the offending code on top of current main, retain current data and run the entire pipeline. Use a fresh build even if an older artifact is available. |
| Blogger unavailable | The article list is optional. Keep the link to the blog and investigate the feed warning separately. Move to a supported feed or curated index if it persists. |

## Weekly maintenance

[Dependency health](https://github.com/khanmjk/personametry/actions/workflows/maintenance.yml) runs on Mondays at 07:23 South African time, on relevant pushes and on dependency PRs. Read the job summary and retain the 28-day artifact when investigating changes. Compare both lockfiles against the same registry responses. Check deprecation flags, direct release gaps, full and production-only audits, installed outdated entries and pip-audit. The initial baseline is 83d64f5c. Counts can change as advisories change.

Block production high or critical findings, critical full-tree findings, more than six full-tree highs, unavailable registry coverage and Python audit failures. Six is a ceiling for the January baseline. Review newly affected packages even when the total stays flat. Ratchet the ceiling down as upstream fixes land. Inspect mapped browser packages before dismissing development dependencies. Prioritise a supported router upgrade, then the HTML parser and minifier chains. Revisit targeted npm overrides after each upstream fix.

Dependabot checks npm, pip and Actions on Mondays. Require green build and inventory on the current candidate, inspect the diff, and verify production after merging. Only narrowly scoped patch updates qualify for unattended handling. Major migrations, permissions, changes to data meaning, credentials, workflow edits and history changes require explicit review. Review Harvest, Blogger, Pages and runtime lifecycle announcements weekly. Test calendar boundaries with a fixed clock year-round.
