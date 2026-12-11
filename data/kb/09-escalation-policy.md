# Policy POL-01: Escalation and approval policy

Version 3.2 · Effective 2026-11-01 · Owner: Support Operations

## Severity
| Severity | Meaning | First response |
|---|---|---|
| P1 | Production down, safety or billing error with money impact | 30 minutes |
| P2 | Major function degraded, a workaround exists | 4 hours |
| P3 | Minor or cosmetic, question | 1 business day |

## When an agent must escalate
1. The fix would change money (credit, refund, tax, plan change). Agents never promise a
   refund or change a plan.
2. The fix needs a vendor defect confirmation or a firmware change.
3. No knowledge base entry covers the case, or the best match is below the relevance
   threshold.
4. The customer is a **regulated account** (pharma, medical device) and the change touches
   data retention.

## Human approval of new fixes
A fix that is not yet in the knowledge base becomes **collective memory** only after a
support lead approves it. The approving lead writes:
- ticket id and one-line symptom,
- the verified fix (steps),
- who verified it and when,
- any condition on reuse.

Until approval the fix is a private learning of the agent that wrote it. Approved fixes
are promoted so every agent, on every shift, retrieves them.

## Reuse rule
When a verified fix exists with relevance at or above 0.62, the agent reuses it verbatim in
substance, cites it, and states the ticket id it came from. The agent may adapt names and
ids but must not invent extra steps. If the customer situation differs on a point the fix
depends on (model, firmware, region), the agent escalates instead of guessing.
