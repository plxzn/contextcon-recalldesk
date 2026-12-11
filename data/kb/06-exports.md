# Runbook RB-EXP: Export and report timeouts

Applies to: CSV/Parquet export, scheduled reports
Owner: Platform Support (tier 2)
Last verified: 2026-11-18

## Symptoms
- Export progress stays at 0 %, then fails with `504` or `export_timeout`.
- Scheduled reports arrive empty at 06:00.
- A download works for one site but not for the whole org.

## First checks
1. Note the selected range, the number of series, and the plan tier.
2. **Reports > Runs**: read the failure reason of the last three runs.
3. Confirm whether the export is synchronous (`/v2/export`) or async (`/v2/export/jobs`).

## Known causes and fixes

### C1. Range above the plan limit (export_timeout)
Synchronous exports are limited to 31 days (Starter/Growth) or 92 days (Enterprise).

Fix: use the async export job for longer ranges, or split the range into 31-day windows.

### C2. Too many series in one request
Orgs with more than 400 series exceed the per-request budget.

Fix: filter by site or tag, or request aggregated series (`resolution=1h`).

### C3. Scheduled report overlaps its own run (empty report)
A 06:00 report that takes 70 minutes still runs at 07:00.

Fix: set the schedule to at least 2× the observed duration, and enable
**skip if previous run is still active**.

### C4. Empty report because of a timezone boundary
The schedule uses the org timezone; the dataset uses UTC.

Fix: set the report timezone explicitly and check the sample window in the run detail.

## Escalate when
- The export fails with `500` for a range under the limit on two different orgs. Collect
  the request id and route to the data platform queue.
