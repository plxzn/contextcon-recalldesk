# RecallDesk — a support desk that never solves the same ticket twice

**ContextCon: Remember Everything (YugabyteDB / Meko, theme 02 "Never Solve It Twice").**
Three support agents share one Meko datapack: what one agent (or one human) learns, the
next ticket already knows.

* A ticket that is solved once becomes **verified memory**; the next ticket with the same
  error code resolves in **two agent turns** instead of three, with the original ticket cited.
* A case no runbook covers goes to a human, and the human's answer is promoted into the
  datapack's **collective memory** - the very next ticket of that class reuses it.
* Measured on 42 synthetic tickets, 2 passes, both pipelines: **71.0% fewer prompt tokens per
  ticket** (11,058 → 3,204) with **quality unchanged or better** (71.7 → 74.5 /100).

```text
no memory (context stuffing)   ███████████████████████████████████  11,058 tok/ticket   71.7 q
Meko (shared context)          ██████████                            3,204 tok/ticket   74.5 q
```

## What is in here

| Path | What it is |
|---|---|
| `src/recalldesk/agents.py` | triage:tier1 → resolver:tier2 → curator:memory, one conversation per agent per ticket |
| `src/recalldesk/mcp_client.py` | a small MCP client (JSON-RPC over HTTP): `initialize` → `tools/list` → `tools/call` |
| `src/recalldesk/meko.py` | every Meko operation the agents use (datapack, knowledge base, memory, promote, conversations, artifacts, metrics) |
| `src/recalldesk/llm.py` | pluggable model: offline deterministic reference model (default) or any OpenAI-compatible endpoint |
| `src/recalldesk/benchmark.py` | runs both pipelines over the same tickets and writes `results/latest.json` |
| `src/recalldesk/scoring.py` | the quality rubric (action recall, route, grounding, safety) |
| `data/kb/*.md` | 10 runbooks and policies, uploaded to Meko's knowledge base |
| `data/tickets.jsonl` | 42 synthetic tickets, 8 families, 8 in Korean, 2 human-only cases |
| `docs/` | architecture, how Meko is used, methodology, results, limitations, an audit walkthrough |
| `results/` | `latest.json`, `results.csv`, per-ticket traces, figures |

## Run it (5 minutes, 0 cost, no account)

Meko is open source (Apache-2.0) and runs locally as one binary. No card, no cloud account,
no paid model key.

```bash
# 1. Meko (server + web UI + MCP + REST on :7777)
curl -fsSL https://mekodata.ai/install.sh | sh
meko start && meko status        # wait for "Context engine ready"

# 2. this project
git clone https://github.com/plxzn/contextcon-recalldesk.git
cd contextcon-recalldesk
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# 3. datapack + knowledge base
python -m recalldesk.cli setup

# 4. the demo: two agents, one learned fix, a human escalation
python -m recalldesk.cli demo

# 5. the measurement (2 passes × 42 tickets × 2 pipelines)
python -m recalldesk.cli benchmark --passes 2
python -m recalldesk.cli report
```

Want a real model instead of the deterministic reference model? Any OpenAI-compatible
endpoint works - no code change:

```bash
export RECALLDESK_LLM=openai
export RECALLDESK_LLM_BASE_URL=https://api.openai.com/v1     # or Groq / Together / llama.cpp
export RECALLDESK_LLM_API_KEY=sk-...
export RECALLDESK_LLM_MODEL=gpt-4o-mini
```

## The demo, in one screen

```text
T-1001  Site 41 offline since last night (E-4012)            steps=3  tok=1,374  q=30
        → escalated: its text never says "certificate", so retrieval returns the
          symptom section (an honest miss, documented in docs/LIMITATIONS.md)

T-1002  No data from line 2 after the weekend (E-4012)       steps=3  tok=1,695  q=100
        → certificate rotated, collector restarted, fix stored as verified memory

T-1006  GX-200 drops telemetry every 90 s, nothing in runbook steps=3  tok=3,612  q=80
        → escalated; support lead answers; answer promoted to collective memory

T-1007  Second GX-200 site, same 90-second drop              steps=2  tok=2,625  q=100
        → a *different agent, different shift* reuses the human's fix, in two turns
```

## How Meko is used

| Meko feature | Where |
|---|---|
| Datapack | one governed context space per run (`MEKO_DATAPACK`) |
| Knowledge base | the 10 runbooks/policies, uploaded once, searched with `knowledgebase_search` |
| `context_search` | triage: memory + knowledge + past conversations in one call |
| `memory_add` | curator: every approved fix becomes a durable memory with metadata (ticket, family, verifier) |
| `memory_promote` | human-verified fixes become collective memory every agent can retrieve |
| Conversations | one stored thread per agent per ticket - Meko's traces then show the whole handoff |
| Artifacts | the run's audit report is stored in the datapack (`artifact_put`) |
| Metrics | `datapack_metrics` reports its own token savings; we publish those next to ours |

Details and the exact tool calls: [`docs/MEKO_USAGE.md`](docs/MEKO_USAGE.md).

## Honest limits

The reference model is a keyword-grounder, not a reasoning model: it copies steps out of the
evidence it is given, so it cannot be better than its context (that is the point of the
measurement) and it is weaker than a real LLM on free-form tickets. Retrieval on Korean
tickets is weaker still. Everything we measured, including the failures, is in
[`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) and every number can be regenerated with the
commands above.

## License

MIT (see `LICENSE`). The tickets, customers and products are synthetic.
