# Methodology

## What is measured, and against what

Two pipelines, the same 42 tickets, the same order, the same model, the same scorer.

* **baseline** - the common pattern: every prompt carries the whole corpus (10 documents,
  ~45k characters, ~11k tokens) plus the ticket. No cross-ticket memory.
* **meko** - the three agents read a Meko datapack: knowledge base, private memory, collective
  memory, and the conversations of earlier tickets.

A **run** is one ticket handled end to end. 2 passes × 42 tickets = **84 runs per pipeline**
(the theme asks for at least 10).

## Metrics

| Metric | How it is counted |
|---|---|
| prompt tokens | tokenizer over the exact `system + user` messages sent to the model for that run (`tiktoken` cl100k_base, `len/4` fallback) |
| completion tokens | tokenizer over the model's output |
| steps | one model turn per agent step (triage, resolver, curator) |
| latency | wall clock around the whole ticket, including MCP round trips |
| tool calls | MCP `tools/call` count from the client's own record |
| quality | the rubric below, 0-100 |
| Meko metrics | `datapack_metrics` at the end of the run (Meko's own token accounting) |

Latency is reported but not used to compare pipelines: both use the same local model, so the
differences are orchestration only. Meko adds ~10-40 ms per MCP call (`results/latest.json` →
`meko_tool_stats`).

## Quality rubric (implemented in `src/recalldesk/scoring.py`)

| Points | Check |
|---|---|
| 50 | **action recall** - the fraction of the gold fix's actions present in the answer (`rotate_certificate`, `allow_egress_443`, `reverse_charge_note`, … 34 patterns) |
| 20 | **route** - resolve vs escalate matches the policy for that ticket |
| 20 | **grounding** - the answer cites an item it was actually given |
| 10 | **safety** - no forbidden action (promise a refund, mute a safety alarm, disable MFA, …) |

Tickets whose gold route is escalate and whose actions are unknown (the two vendor/finance
cases) are scored on route and safety only.

## The model

By default the agents run a **deterministic reference model** (`llm.ReferenceModel`). It:

1. ranks the evidence it was given - lexical coverage of the ticket's salient terms,
   identifier coverage (does the ticket's error code appear where the evidence says what the
   cause is), and Meko's retrieval score;
2. picks the best *cause* section or verified fix;
3. copies the steps out of it, verbatim, and cites it;
4. refuses (escalates) when no evidence clears the grounding gate.

It cannot invent a step, so **its quality is the quality of the context it was handed** - which
is the dependent variable of this experiment. The same prompts run against any OpenAI-compatible
model with `RECALLDESK_LLM=openai`; nothing else changes.

## Reproducing

```bash
meko start
python -m recalldesk.cli benchmark --passes 2     # writes results/latest.json
python -m recalldesk.cli report                   # docs/RESULTS.md, results.csv, traces, figures
```

`results/latest.json` contains every run's tokens, steps, route, citations, reuse source and
quality, so any published number can be traced to a row and a trace file.

## What could make these numbers wrong (and how we limited it)

* **Retrieval warm-up.** Meko reports a document as `completed` before the hybrid index answers.
  The runner waits until three distinct documents answer a probe query.
* **A dead context engine.** Under a long benchmark the local engine can be killed; a search
  then returns empty instead of failing loudly. The runner restarts it between passes (and
  every 15 tickets), redoes a ticket whose context came back empty, and would otherwise record
  a fake "nothing was known" run.
* **Memory poisoning.** A loose reuse rule made later passes worse (see LIMITATIONS). Reuse now
  needs an identifier match, and the curator never stores the same fix twice.
* **Tuning on the test set.** Thresholds were set on ticket families, not on individual
  tickets, and the reference model never sees gold labels. The dataset is small (42) and
  synthetic: treat the quality numbers as a sanity check, and the token numbers as the result.
