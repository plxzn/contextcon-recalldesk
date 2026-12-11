# Explain this decision in two minutes

Ticket **T-1007**, "Second GX-200 site with the same 90-second drop". Everything below comes
from `results/audit-evidence.json`, which is the datapack's own record (conversations, promoted
memory, artifact), not a log we wrote by hand.

## 1. What the desk knew before the ticket

T-1006 - the same symptom at another site - had **no runbook entry** (the runbooks say "escalate
for GX-200/4.7.x: vendor defect"). The agents escalated it, and the support lead, **J. Park**,
answered on 2026-11-19:

> Vendor defect in GX-200 agent 4.7.x keepalive compression. Set
> `agent.keepalive.compress=false` in the gateway profile, restart the collector, then upgrade
> the agent to 4.8.2. Condition: only GX-200 on 4.7.x.

Because a human verified it, the curator stored it as a case note and **promoted** it. In Meko:

```json
{ "id": "5c58d9b9-68e7-45bf-9ff4-e84d7b1aa38f",
  "agent_id": "curator:memory",
  "promoted_to_kb_at": "2026-12-11T06:10:22.620640215Z",
  "data": "Gateway GX-200 with agent 4.7.x stops sending telemetry every 90 s; ... FIX: Vendor defect ... (ticket T-1006, verified by Support lead J. Park on 2026-11-19; condition: Only GX-200 on agent 4.7.x ...)" }
```

## 2. Triage (agent `triage:tier1`, 1 turn, 0.9 s)

Its stored conversation (`T-1007:triage:tier1`) records:

| field | value |
|---|---|
| input | "Ticket T-1007: Second GX-200 site with the same 90-second drop …" |
| plan | `["search memory and knowledge before solving", "classify the ticket"]` |
| reasoning | `best match 46621f78… at confidence 0.637` |
| output | `{"family": "…", "severity": "P2", "confidence": 0.637}` |

Why 0.637 and not a guess: the ticket and the memory **share the model identifier `GX-200`**
(the generic `E-5001` does not count - it appears in three unrelated causes), the memory
contains the ticket's terms, and Meko returned it as the top memory.

## 3. Resolver (agent `resolver:tier2`, 1 turn, 0.03 s)

| field | value |
|---|---|
| plan | `["reuse the verified fix instead of re-deriving it"]` |
| reasoning | `reused fix 46621f78… at score 0.637` |
| citation | `46621f78…` (the verified fix) |

It did not read a runbook, because a human had already answered. **Two steps in total**, and the
reply names the source ticket and the condition on reuse.

## 4. What the reviewer can check, in this order

1. `memory_get_all(promoted=true)` → the fix exists, who verified it, when.
2. `conversation_get("T-1007:triage:tier1")` → why triage recognised it (the score and the plan).
3. `conversation_get("T-1007:resolver:tier2")` → that the reply came from that fix and nothing else.
4. `artifact_get(content_hash="the hash printed by the run")` → the whole run's audit report, stored in the datapack.

The same walkthrough works for T-1001 (a runbook-derived fix), T-1006 (the escalation), or any
row in `results/results.csv`; the trace file for each run is under `results/traces/`.

## Why this is the answer the theme asks for

* **Search before solving** - triage searched memory first, then the knowledge base.
* **Learn from every fix** - T-1001's answer became memory and resolved T-1002 in two turns.
* **Learn from people** - T-1006's human answer is what made T-1007 cheap.
* **Prove it** - 2 steps, 2,395 prompt tokens, quality 100, against 3 steps, ~11,000 tokens and
  a dead end (the baseline has no fix to reuse: it escalates again).
