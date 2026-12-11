# Runbook RB-API: 429 rate limits and batch failures

Applies to: Public REST API v2, bulk ingestion endpoints
Owner: Platform Support (tier 2)
Last verified: 2026-12-02

## Symptoms
- `429 Too Many Requests` with `X-RateLimit-Remaining: 0`.
- Nightly batch jobs fail halfway and retry from the start.
- One integration degrades after a new site was onboarded.

## First checks
1. Ask for the API key prefix (never the full key) and the plan tier.
2. Read `X-RateLimit-Limit` and `X-RateLimit-Reset` from the failing response.
3. Check whether several integrations share one key.

## Known causes and fixes

### C1. Plan rate limit reached (429 Too Many Requests)
Limits are per key per minute: Starter 120, Growth 600, Enterprise 3,000.

Fix: batch requests (`POST /v2/samples:batch`, up to 500 samples per call), spread the
job with a token bucket, and honour `Retry-After` on 429. Upgrade is the customer's
decision, never something support promises.

### C2. No backoff on retry (429 retry storm)
A retry loop without backoff turns one 429 into a sustained 429.

Fix: exponential backoff with jitter, starting at 1 s, capped at 60 s, maximum 5 attempts.

### C3. Shared key across tenants
One noisy tenant consumes the shared budget.

Fix: issue one key per integration, and scope keys to the minimum permissions.

### C4. Oversized pages (400 invalid page size)
`GET /v2/samples?limit=50000` is rejected and the client retries the same call.

Fix: use `limit<=5000` with cursor pagination, or the async export endpoint for ranges
wider than 24 hours.

## Escalate when
- The customer is Enterprise and needs a temporary limit increase for a migration:
  capture the request volume and the window, and route to the platform team. Do not
  change limits yourself.
