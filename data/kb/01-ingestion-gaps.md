# Runbook RB-ING: Missing telemetry / gateway offline

Applies to: OrbiPulse Gateway (all models), edge agent 4.x
Owner: Platform Support (tier 2)
Last verified: 2026-11-28

## Symptoms
- Dashboard shows a device as **Offline** or **Last seen 6h ago** while the site is running.
- Ingestion lag alert `INGEST_LAG_15M` fires for one device or a whole site.
- No new samples in `pulse_series` for the device, but the gateway LED is green.

## First checks
1. Ask for the device serial and the site id. Confirm the last sample timestamp in **Devices > Telemetry**.
2. Check **Status > Agent** for the agent version and the last heartbeat.
3. Run the connectivity test from the gateway console: `orbi-agent diag --egress`.

## Known causes and fixes

### C1. Expired agent certificate (error E-4012)
The edge agent certificate rotates every 12 months. After expiry the agent keeps
running but every upload is rejected with `E-4012 certificate expired`.

Fix: rotate the agent certificate from **Settings > Devices > Credentials**, then
restart the collector so it reloads the new chain:

```
orbi-agent cert rotate --serial <SERIAL>
orbi-agent restart collector
```

Verify with `orbi-agent diag --egress`; the next heartbeat should appear within 60 s.

### C2. Outbound 443 blocked (E-5001 connect timeout)
Sites that tightened firewall rules after an audit often block `ingest.orbipulse.io:443`.
The agent then retries forever with `E-5001 connect timeout`.

Fix: allow outbound TCP 443 to `ingest.orbipulse.io` and `mqtt.orbipulse.io`, then
restart the collector.

### C3. Clock skew above 5 minutes (E-4018 timestamp outside window)
If the gateway clock drifts, uploads are rejected with `E-4018 timestamp outside window`.

Fix: enable NTP on the gateway (`timedatectl set-ntp true` or the gateway UI), wait for
the clock to sync, restart the collector.

### C4. Collector crash loop (spool corrupted)
Seen after partial upgrades: the collector restarts every 90 s and only the first
samples arrive.

Fix: check `journalctl -u orbi-collector`, clear the corrupt spool
(`orbi-agent spool reset`), restart the collector. If it still loops, fall back to the
previous agent version and open a vendor ticket.

## Escalate when
- The site uses gateway model **GX-200** with agent 4.7.x (known vendor defect; see the
  escalation policy before promising a fix).
- Two different causes are present and the customer cannot restart the collector.
