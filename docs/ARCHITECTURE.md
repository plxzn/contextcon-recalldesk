# Architecture

```text
                         ┌──────────────────────────── one Meko datapack ───────────────────────────┐
                         │  knowledge base      memory (private)      collective memory (shared)    │
                         │  10 runbooks +       agent learnings,      human-approved fixes,          │
                         │  2 policies          ticket metadata       re-indexed for every agent    │
                         │  conversations (one thread per agent per ticket) · artifacts · traces     │
                         └───────────────▲───────────────────▲──────────────────────▲───────────────┘
                                         │ MCP (JSON-RPC over HTTP)                  │
        ┌────────────────────────────────┼───────────────────┼──────────────────────┼──────────────┐
        │ tickets.jsonl ──►  triage:tier1 ──► resolver:tier2 ──► curator:memory ──► human (POL-01)  │
        │                     │  context_search      │  knowledgebase_search      │ approve / escalate│
        │                     │  + memory_search     │  (+ memory when reusing)   │ memory_add        │
        │                     └──────────────────────┴────────────────────────────┴──────────────────┘
        │                                     model: deterministic reference | any OpenAI-compatible  │
        └────────────────────────────────────────────────────────────────────────────────────────────┘
```

## The three agents

**triage:tier1** - opens a stored conversation for the ticket, searches *memory first*
(`memory_search`), then `context_search` across memory, knowledge and past conversations.
It classifies the ticket and decides:

* a verified fix in memory covers this ticket (identifier match, e.g. the same error code)
  → **known issue**, hand to the resolver with the fix, skip re-derivation
* otherwise → resolver reads the runbooks

**resolver:tier2** - searches the knowledge base (`knowledgebase_search`) with the ticket's
own words. If recall is thin (fewer than 3 chunks) it asks again with the subject, the error
codes and the most distinctive terms - the smallest useful version of a self-learning loop.
It ranks *cause* sections (`C1`, `C2`, …) over a runbook's symptom list, and answers only
from evidence it can cite.

**curator:memory** - the support lead's gate, implementing policy POL-01: approve a fix into
memory only if it resolves the ticket, cites context and clears the confidence threshold.
Money, vendor defects and uncovered cases go to a human. A human's answer is stored as a case
note (symptom, codes, fix, verifier, condition) and **promoted immediately** - a human already
approved it. The curator never stores the same fix twice.

## Why "steps" means something

A step is one model turn. Because the reference model is deterministic, the same ticket always
produces the same trace, so a reader can check any row in `results/results.csv` against
`results/traces/`.

* first time: triage → resolver → curator = 3 turns
* known issue: triage recognises the verified fix, resolver writes the reply from it = 2 turns
  (the curator does not run: the fix is already approved and promoted)

## Baselines and fairness

The baseline is the common pattern, not a straw man: every prompt carries the **whole corpus**
(10 documents, ~11k tokens) plus the ticket, with no cross-ticket memory. It uses the same
three agents, the same prompts (minus the retrieved context), the same model and the same
scorer. It cannot reuse a human fix because it has nowhere to keep one - which is exactly the
problem the theme describes.

## Failure handling that shaped the design

Measured, not guessed (see `docs/LIMITATIONS.md`):

* a loose reuse rule (score-only) poisoned memory: by pass 3 the desk was reusing the wrong
  fix for 80% of tickets and quality fell to 14/100. Reuse now needs an identifier match
  (error code, model, SAML code) or very high confidence.
* fusing chat history into the resolver's runbook lookup pulled "Symptoms" sections above
  "Cause" sections, so the resolver uses the knowledge base directly and triage keeps
  `context_search` for recall.
* Meko's local context engine is a separate process; on a small machine it can die under a
  long benchmark. The runner restarts it between passes and redoes a ticket whose context
  came back empty, so a dead engine never becomes a data point.
