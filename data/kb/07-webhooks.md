# Runbook RB-WHK: Webhook signature failures

Applies to: Outbound webhooks v1/v2, HMAC-SHA256 signatures
Owner: Platform Support (tier 2)
Last verified: 2026-11-14

## Symptoms
- The customer's endpoint rejects deliveries with 401.
- `signature_mismatch` in **Integrations > Webhooks > Deliveries**.
- Deliveries work in staging and fail in production.

## First checks
1. **Integrations > Webhooks**: note the endpoint, the secret version, and the last status.
2. Compare the `X-Orbi-Signature` header format: `t=<unix>,v1=<hex>`.
3. Confirm the endpoint validates the raw body, not the parsed JSON.

## Known causes and fixes

### C1. Secret rotated on one side (signature_mismatch)
Rotating the secret in OrbiPulse without updating the endpoint rejects every delivery.

Fix: update the endpoint secret, then replay one delivery from **Deliveries > Replay**.
Keep both secrets valid during the rotation window.

### C2. Parsing before verifying (signature_mismatch on the parsed body)
Re-serialising JSON changes the bytes and breaks the HMAC.

Fix: compute the HMAC over the raw request body exactly as received.

### C3. Timestamp tolerance
Deliveries delayed by a queue are rejected when the endpoint enforces 60 s.

Fix: allow a 5-minute tolerance and verify `t` against the current time.

### C4. Charset of the signature
Some frameworks lowercase the hex or add `sha256=`.

Fix: compare case-insensitively against the `v1` value only, and strip any prefix.

## Escalate when
- The endpoint is behind a WAF that strips the signature header: ask for the WAF rule
  and route to the integration engineer.
