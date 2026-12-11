# How RecallDesk uses Meko

Everything the agents know lives in one Meko datapack. Nothing is cached on the side: a second
agent, a second client, or a human in the Meko web UI sees the same memory the moment it is
written.

## 1. One datapack per run

```python
meko.ensure_datapack()      # datapack_list -> datapack_create("recalldesk-...")
```

`MEKO_DATAPACK` names it, so the same code can point at a fresh datapack per benchmark pass or
at a shared team datapack in production. Meko needs a stored conversation on every call, so the
client opens a bootstrap conversation and an ingest conversation up front - that is Meko's
"every action belongs to a chat" rule, not a workaround.

## 2. Knowledge base: the runbooks

```python
knowledgebase_upload_file(path="data/kb/01-ingestion-gaps.md", ...)
knowledgebase_document_status(document_key=...)   # poll until state=completed
```

Ten documents (8 runbooks, 2 policies) are uploaded once, then only searched. The runner also
waits until the hybrid index actually answers (`wait_for_index`), because `completed` means
"registered", not "searchable", and a cold run measured during that window would understate
retrieval.

```python
knowledgebase_search(query="Site 41 offline ... E-4012", limit=6)
# -> chunks with document_id, chunk_text, distance  (score = 1 - distance)
```

## 3. Memory: what the desk learns

```python
memory_add(text="Verified fix (ING) for Site 41 offline ... Codes: E-4012. Steps: ... Learned from ticket T-1001.",
           conversation_id=curator_cid, agent_id="curator:memory",
           metadata={"ticket": "T-1001", "family": "ING", "verified_by": "curator:memory", "human": False})
```

Each memory carries its ticket, family, verifier and whether a human approved it. Metadata is
what makes reuse safe later: the resolver cites the ticket, and the scorer can tell a reused
fix from a re-derived one.

## 4. Collective memory: the human in the loop

```python
memory_promote(memory_ids=[mid], conversation_id=curator_cid)
```

A fix a human gave is approved by definition (POL-01), so it is promoted immediately: it leaves
the private memory store, is re-indexed into the knowledge base, and becomes retrievable by
every agent in the datapack - labelled `collective_memory` in our parser so the resolver knows
it is a shared, approved fix rather than a runbook step.

## 5. Conversations: the handoff is the trace

Every agent opens its own thread per ticket:

```text
T-1007:triage:tier1     "Ticket T-1007: ..." -> {family, severity, confidence}
T-1007:resolver:tier2   "reuse the verified fix instead of re-deriving it"
T-1007:curator:memory   "Escalation for T-1006 answered by Support lead J. Park"
```

Turns are written with `conversation_add_message` including `plan`, `reasoning` and metadata,
and a deterministic `seed` so a re-run of the same ticket does not duplicate turns. Meko's
trace view then shows, per ticket, what each agent searched, decided and cited - across agents,
not per agent.

## 6. Artifacts: the run's audit report

```python
artifact_put(filename="recalldesk-audit.json", content_base64=..., content_type="application/json")
```

The audit report (every ticket, its steps, citations and score) is stored in the datapack, so
a reviewer can pull it back with `artifact_get` instead of trusting a local file.

## 7. Metrics: Meko's own accounting

```python
datapack_metrics(days=0)
# {"searches": 84, "context_efficiency": {"tokens_sent": 369400, "saved_pct": 94},
#  "context_relevance": {"high": .., "mid": .., "low": .., "relevant_pct": 50}}
```

We publish Meko's numbers next to our own prompt-token counts (`docs/RESULTS.md`). They measure
different things - Meko compares what a search sent against sending the whole datapack, we count
the exact prompt handed to the model - and both are in the report.

## 8. Running against Meko Cloud

The same client talks to `https://mcp.mekodata.ai/mcp` with an API key; in that deployment each
datapack is served from YugabyteDB (Postgres-compatible distributed SQL) instead of the local
open-source build's SQLite + sqlite-vec:

```bash
export MEKO_URL=https://mcp.mekodata.ai
export MEKO_TOKEN=mko_tkn_...          # Settings > API Keys
```

No application change. The published results were produced on the open-source build
(1.20261210.0) because it needs no account and no card; the Cloud path is supported and
configured by these two variables.

## Tool calls used

`datapack_list`, `datapack_create`, `datapack_describe`, `datapack_metrics`,
`knowledgebase_upload_file`, `knowledgebase_document_status`, `knowledgebase_search`,
`memory_add`, `memory_search`, `memory_promote`, `conversation_create`,
`conversation_add_message`, `artifact_put`, `context_search` — 14 of Meko's 40 tools, i.e. all
the parts of the context the theme asks for: conversations, memory, learning, knowledge,
artifacts and decision tracing.
