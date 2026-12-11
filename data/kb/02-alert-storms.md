# Runbook RB-ALR: Alert storms and duplicate alerts

Applies to: Alerting rules, notification channels
Owner: Platform Support (tier 2)
Last verified: 2026-11-30

## Symptoms
- One incident produces dozens of notifications; operators mute the channel.
- The same alert arrives from two rules ("Pressure high" and "Pressure critical").
- Alerts flap: fire, resolve, fire again within minutes.

## First checks
1. **Alerts > History**: count notifications per rule for the last hour.
2. **Alerts > Rules**: look for two rules with overlapping conditions on the same metric.
3. **Alerts > Delivery**: check whether the rule has a dedupe window configured.

## Known causes and fixes

### C1. Threshold set inside the normal noise band (alert storm)
A threshold at the 50th percentile of the metric fires constantly.

Fix: move the threshold above the 95th percentile of the last 30 days, or use the
**sustained for N minutes** option (`for: 10m`). Save and silence the old rule.

### C2. Duplicate rule after an org-unit copy (duplicate alerts)
Copying a rule to a child org keeps the parent rule active, so both fire.

Fix: disable the duplicate rule (keep the org-level one), or add a `group_by: device`
dedupe key. Never delete the parent rule without the customer's written approval.

### C3. No dedupe window
Notification channels send every evaluation.

Fix: set the dedupe window to at least 15 minutes on the notification channel, and
group by `device_id` so a site-wide event arrives as one message.

### C4. Flapping metric
Sensors near a threshold oscillate.

Fix: add hysteresis (separate fire and resolve thresholds, e.g. fire at 8.0 bar,
resolve at 7.4 bar).

## Escalate when
- The storm is caused by a metric that is simply wrong (sensor calibration). Collect
  three sample values and route to Field Service; do not change thresholds to hide it.
