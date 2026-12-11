# Runbook RB-DSH: Dashboard and query latency

Applies to: Dashboards, time-series queries, rollups
Owner: Platform Support (tier 2)
Last verified: 2026-12-05

## Symptoms
- A dashboard takes more than 15 s to load.
- Charts time out on a 90-day range but load on 7 days.
- Latency started after a site was added or a widget was copied.

## First checks
1. Note the dashboard id, the time range, and the number of widgets.
2. **Dashboards > Query log**: find the slowest query and its series count.
3. Check whether the series carry a rollup (`1m`, `1h`).

## Known causes and fixes

### C1. Unaggregated scan over a long range (slow 90-day query)
Raw 10 s samples over 90 days scan millions of rows.

Fix: switch the widget to `resolution=1h` for ranges over 7 days, or use a rollup bucket.
Keep raw resolution for incident views only.

### C2. High-cardinality grouping
Grouping by `device_id` with 2,000 devices produces a huge result set.

Fix: group by `site` first, then drill down. Limit widgets to 12 series.

### C3. Copied widgets on one dashboard
Copying widgets multiplies identical queries.

Fix: consolidate duplicated widgets into one with a multi-select filter.

### C4. Cold cache after deploy
The first load after a deploy rebuilds the cache.

Fix: warm the cache with the scheduled report, or retry once after 30 s.

## Escalate when
- A single query on a 7-day range with under 20 series takes more than 10 s. Collect the
  query id and route to the data platform queue.
