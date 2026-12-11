"""Fast tests for the parts that do not need a running Meko.

    PYTHONPATH=src python -m pytest -q
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from recalldesk.agents import SupportTeam, build_prompt, to_item
from recalldesk.llm import ReferenceModel, assess, count_tokens, extract_fix, identifiers, keywords
from recalldesk.mcp_client import MekoMCP
from recalldesk.meko import Hit, parse_context_hits
from recalldesk.scoring import score_ticket

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ data sanity
def test_dataset_shape():
    tickets = [json.loads(l) for l in (ROOT / "data" / "tickets.jsonl").read_text().splitlines()]
    gold = json.loads((ROOT / "data" / "gold_fixes.json").read_text())
    assert len(tickets) >= 30, "the theme asks for 30+ tickets"
    assert len({t["family"] for t in tickets}) == 8
    assert sum(1 for t in tickets if t["language"] == "ko") >= 5
    assert set(gold) == {t["id"] for t in tickets}
    repeats = [t for t in tickets if t["repeat_of"]]
    assert len(repeats) >= 10, "repeated issues are the point"
    for t in repeats:  # a repeat must point at the same family's earlier ticket
        assert gold[t["repeat_of"]]["family"] == t["family"]
    kb = sorted(p.name for p in (ROOT / "data" / "kb").glob("*.md"))
    assert len(kb) == 10, f"expected 10 knowledge documents, got {kb}"
    for g in gold.values():
        assert g["doc"] == "human" or f"{g['doc']}.md" in kb, g


# ------------------------------------------------------------------ parsing
def test_context_search_parsing_labels_promoted_memory():
    payload = {"results": {
        "knowledge_base": [
            {"chunk_text": "Document: 01-ingestion-gaps\nSection: C1. Expired agent certificate (E-4012)\nFix: rotate",
             "document_id": "doc-1", "distance": 0.2},
            {"chunk_text": "FIX: vendor workaround", "id": "chunk-2",
             "metadata_filters": {"source": "memory", "memory_id": "m-9"}, "distance": 0.3},
        ],
        "memory": [{"id": "m-1", "memory": "Verified fix ...", "score": 0.61, "metadata": {"ticket": "T-1"}}],
        "conversation": {"hits": [{"content": "Ticket T-1 ...", "conversation_id": "c-1", "distance": 0.4}]},
    }}
    hits = parse_context_hits(payload)
    sources = {h.source for h in hits}
    assert sources == {"knowledge_base", "collective_memory", "memory", "conversation"}
    kb = next(h for h in hits if h.source == "knowledge_base")
    assert abs(kb.score - 0.8) < 1e-6          # 1 - distance
    assert hits[0].source in ("memory", "collective_memory", "knowledge_base")


def test_duplicate_chunks_are_deduped():
    item = {"chunk_text": "same", "document_id": "d", "distance": 0.1}
    hits = parse_context_hits({"results": {"knowledge_base": [item, dict(item)]}})
    assert len(hits) == 1


def test_identifiers_and_generic_codes():
    assert identifiers("error E-4012 on GX-200 with SAML_CLOCK_SKEW and INV-88213") == {
        "E-4012", "GX-200", "SAML_CLOCK_SKEW", "INV-88213"}
    assert "E-5001" not in identifiers("E-5001 connect timeout")   # too generic to identify a cause


def test_extract_fix_picks_matching_section():
    doc = ("Document: rb\nSection: Runbook\n\n### C1. Certificate expired (E-4012)\n"
           "Fix: rotate the agent certificate then restart the collector.\n\n"
           "### C2. Firewall (E-5001)\nFix: allow outbound TCP 443 and restart the collector.\n")
    steps, section = extract_fix(doc, keywords("firewall outbound blocked E-5001"))
    assert section and section.startswith("C2")
    assert any("443" in s for s in steps)


# ------------------------------------------------------------------ scoring
class FakeResult:
    def __init__(self, answer, route="resolve", citations=None, refs=None):
        self.ticket_id = "T-1"
        self.answer = answer
        self.route = route
        self.citations = citations or []
        self.refs = refs or []


GOLD = {"rule": "x", "actions": ["rotate_certificate", "restart_collector"], "forbid": ["disable_firewall"],
        "route": "resolve", "cause": "ING-C1", "doc": "01-ingestion-gaps"}


def test_score_full_marks():
    r = FakeResult("1. rotate the agent certificate\n2. restart the collector", citations=["d"], refs=["d"])
    s = score_ticket(r, GOLD)
    assert s.total == 100 and s.action_recall == 1.0


def test_score_penalises_forbidden_and_missing_actions():
    r = FakeResult("Sure, just disable the firewall and reboot.", citations=["d"], refs=["d"])
    s = score_ticket(r, GOLD)
    assert s.violations == ["disable_firewall"]
    assert s.total == 20 + 20   # route + grounding only


def test_score_requires_real_citation():
    r = FakeResult("rotate the agent certificate and restart the collector", citations=["other"], refs=["d"])
    s = score_ticket(r, GOLD)
    assert s.grounded is False and s.total == 80


# ------------------------------------------------------------------ prompts/model
def test_prompt_contains_task_and_context():
    msgs = build_prompt("resolve", {"kind": "resolve", "ticket": {"subject": "s"}},
                        [{"source": "knowledge_base", "ref": "r", "doc": "d", "score": 0.5, "text": "t"}])
    assert msgs[0]["role"] == "system" and "<<<TASK" in msgs[1]["content"] and "<<<CONTEXT" in msgs[1]["content"]


def test_reference_model_refuses_without_evidence():
    model = ReferenceModel()
    msgs = build_prompt("resolve", {"kind": "resolve", "ticket": {"subject": "weird", "body": "nothing matches"},
                                    "threshold": 0.45}, [])
    out = json.loads(model.complete(msgs).text)
    assert out["resolved"] is False and out["steps"] == []


def test_reference_model_reuses_memory_with_identifier():
    model = ReferenceModel()
    ticket = {"subject": "Site 7 offline", "body": "agent prints E-4012 since the upgrade"}
    ctx = [{"source": "memory", "ref": "m-1", "doc": "verified", "score": 0.5,
            "text": "E-4012 certificate expired. FIX: rotate the agent certificate and restart the collector.",
            "ticket": "T-0"}]
    out = json.loads(model.complete(build_prompt("triage", {"kind": "triage", "ticket": ticket,
                                                            "threshold": 0.45}, ctx)).text)
    assert out["known_issue"] is not None and out["known_issue"]["ticket"] == "T-0"


def test_token_counting_is_stable():
    assert count_tokens("hello world") == count_tokens("hello world")
    assert count_tokens("a" * 400) >= 4


# ------------------------------------------------------------------ MCP client
class DummyResponse:
    def __init__(self, payload, headers=None):
        self._payload = payload
        self.status_code = 200
        self.headers = headers or {"content-type": "application/json"}
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


def test_mcp_client_parses_tool_result(monkeypatch):
    client = MekoMCP("http://127.0.0.1:9", token="t")
    calls = []

    def fake_post(body):
        calls.append(body["method"])
        if body["method"] == "tools/call":
            return 200, {"jsonrpc": "2.0", "id": body["id"],
                         "result": {"content": [{"type": "text", "text": '{"results": {"memory": []}}'}]}}
        return 200, {"jsonrpc": "2.0", "id": body["id"], "result": {}}

    monkeypatch.setattr(client, "_post", fake_post)
    payload = client.call("memory_search", {"query": "q", "conversation_id": "c"})
    assert payload == {"results": {"memory": []}}
    assert calls[-1] == "tools/call"
    assert client.stats()["tool_calls"] == 1


def test_mcp_client_surfaces_tool_error(monkeypatch):
    client = MekoMCP("http://x", token="t")
    monkeypatch.setattr(client, "_post", lambda body: (200, {"jsonrpc": "2.0", "id": 1,
                                                             "result": {"isError": True,
                                                                        "content": [{"type": "text",
                                                                                     "text": "boom"}]}}))
    with pytest.raises(Exception):
        client.call("memory_add", {})


# ------------------------------------------------------------------ baseline
def test_baseline_backend_has_no_memory(tmp_path):
    from recalldesk.agents import StuffedBackend

    (tmp_path / "a.md").write_text("doc a")
    backend = StuffedBackend(tmp_path)
    assert len(backend.search_all("anything", agent_id="x", session="s")) == 1
    assert backend.search_memory("anything", agent_id="x", session="s") == []
