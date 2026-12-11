"""The three support agents, and the two backends they can work from.

Control flow is identical in both modes; only where context comes from differs.

    triage:tier1   classify the ticket, search before solving, decide the route
    resolver:tier2 answer from runbooks, or reuse a verified fix another agent (or a
                   human) already learned
    curator:memory approve-or-escalate, turn the resolution into memory, promote
                   human-approved fixes into the datapack's collective memory

Modes
    meko      -> context comes from Meko (context_search / memory / knowledge base)
    baseline  -> context comes from stuffing the whole document corpus into every
                 prompt, with no cross-ticket memory (the usual way)

A "step" is one model turn. The reference model is deterministic, so the same
ticket always produces the same trace.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .config import Config
from .llm import Completion, ReferenceModel, _extract_steps, build_model, count_tokens, keywords, overlap
from .meko import Hit, Meko

DOC_RE = re.compile(r"Document:\s*(.+?)\s*\nSection:\s*(.+?)\n", re.S)


def _doc_section(text: str) -> tuple[str | None, str | None]:
    m = DOC_RE.search(text or "")
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return None, None


def to_item(hit: Hit) -> dict[str, Any]:
    doc, section = _doc_section(hit.text)
    meta = hit.meta or {}
    item = {
        "source": hit.source,
        "ref": hit.ref,
        "doc": meta.get("doc") or doc or hit.ref,
        "section": meta.get("section") or section,
        "score": round(float(hit.score or 0.0), 3),
        "text": hit.text,
        "meta": meta,
    }
    if meta.get("ticket"):
        item["ticket"] = meta["ticket"]
    if not item.get("ticket"):
        # a fix promoted into the knowledge base keeps its ticket in the text
        m = re.search(r"\bticket (T-\d{4})\b", hit.text or "", re.I)
        if m:
            item["ticket"] = m.group(1)
    return item


# --------------------------------------------------------------------- backends
class ContextBackend(Protocol):
    mode: str
    def search_all(self, query: str, *, agent_id: str, session: str, limit: int | None = None) -> list[dict[str, Any]]: ...
    def search_kb(self, query: str, *, agent_id: str, session: str, limit: int | None = None) -> list[dict[str, Any]]: ...
    def search_memory(self, query: str, *, agent_id: str, session: str, limit: int = 5) -> list[dict[str, Any]]: ...


class MekoBackend:
    """Context from one Meko datapack: knowledge base, memory, conversations.

    Two retrieval paths on purpose:
      * `context_search` fuses memory, knowledge base and past conversations - what
        triage needs to recognise a ticket it has seen before
      * `knowledgebase_search` is the precise runbook lookup the resolver needs;
        fusing it with chat history measurably pulled up symptom matches over cause
        matches in our own measurements (see docs/RESULTS.md)
    """

    mode = "meko"

    def __init__(self, meko: Meko, cfg: Config) -> None:
        self.meko = meko
        self.cfg = cfg
        self.savings: list[dict[str, Any]] = []

    def search_all(self, query: str, *, agent_id: str, session: str, limit: int | None = None) -> list[dict[str, Any]]:
        hits, savings = self.meko.context_search(query, session, agent_id=agent_id,
                                                 limit=limit or self.cfg.evidence_limit)
        if savings:
            self.savings.append(savings)
        return [to_item(h) for h in hits]

    def search_kb(self, query: str, *, agent_id: str, session: str, limit: int | None = None) -> list[dict[str, Any]]:
        from .llm import identifiers, keywords

        n = limit or self.cfg.evidence_limit
        hits = self.meko.knowledge_search(query, session, agent_id=agent_id, limit=n)
        if len(hits) < 3:
            # Thin recall on a long query: ask again the way a person would, with the
            # subject, the error codes and a few distinctive terms.
            short = " ".join([
                query.split(".")[0][:90],
                " ".join(sorted(identifiers(query))),
                " ".join(sorted(keywords(query))[:6]),
            ]).strip()
            hits = self._merge(hits, self.meko.knowledge_search(short, session, agent_id=agent_id, limit=n) if short else [])
        ids = identifiers(query)
        if ids and not any(all(i.lower() in h.text[:400].lower() for i in ids) for h in hits):
            # The ticket names an error code but no chunk that explains it came back:
            # look the code up on its own, the way an engineer would.
            hits = self._merge(hits, self.meko.knowledge_search(" ".join(sorted(ids)), session,
                                                               agent_id=agent_id, limit=n))
        return [to_item(h) for h in hits]

    @staticmethod
    def _merge(a: list, b: list) -> list:
        seen = {h.ref + h.text[:40] for h in a}
        out = list(a) + [h for h in b if h.ref + h.text[:40] not in seen]
        out.sort(key=lambda h: h.score, reverse=True)
        return out

    def search_memory(self, query: str, *, agent_id: str, session: str, limit: int = 5) -> list[dict[str, Any]]:
        return [to_item(h) for h in self.meko.memory_search(query, session, agent_id=agent_id, limit=limit)]


class StuffedBackend:
    """The naive baseline: the whole corpus in every prompt, no shared memory."""

    mode = "baseline"

    def __init__(self, kb_dir: Path) -> None:
        self.items: list[dict[str, Any]] = []
        for path in sorted(Path(kb_dir).glob("*.md")):
            self.items.append(
                {
                    "source": "corpus",
                    "ref": path.stem,
                    "doc": path.stem,
                    "section": None,
                    "score": 0.0,
                    "text": path.read_text(encoding="utf-8"),
                    "meta": {"file": path.name},
                }
            )

    def search_all(self, query: str, *, agent_id: str, session: str, limit: int | None = None) -> list[dict[str, Any]]:
        # No retrieval: the agent is given everything, every time.
        return self.items

    def search_kb(self, query: str, *, agent_id: str, session: str, limit: int | None = None) -> list[dict[str, Any]]:
        return self.items

    def search_memory(self, query: str, *, agent_id: str, session: str, limit: int | None = None) -> list[dict[str, Any]]:
        return []


# ------------------------------------------------------------------- data types
@dataclass
class Step:
    agent: str
    action: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    detail: str = ""


@dataclass
class TicketResult:
    ticket_id: str
    mode: str
    steps: list[Step] = field(default_factory=list)
    answer: str = ""
    route: str = ""
    definition_of_done: list[str] = field(default_factory=list)
    citations: list[str] = field(default_factory=list)
    confidence: float = 0.0
    reused_from: str | None = None
    memory_id: str | None = None
    promoted: bool = False
    escalated: bool = False
    tool_calls: int = 0
    latency_ms: float = 0.0
    context_items: int = 0
    refs: list[str] = field(default_factory=list)
    mcp_token_savings: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)

    @property
    def prompt_tokens(self) -> int:
        return sum(s.prompt_tokens for s in self.steps)

    @property
    def completion_tokens(self) -> int:
        return sum(s.completion_tokens for s in self.steps)

    def as_row(self) -> dict[str, Any]:
        return {
            "ticket_id": self.ticket_id,
            "mode": self.mode,
            "steps": len(self.steps),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "latency_ms": round(self.latency_ms, 1),
            "tool_calls": self.tool_calls,
            "context_items": self.context_items,
            "route": self.route,
            "confidence": round(self.confidence, 3),
            "reused_from": self.reused_from,
            "promoted": self.promoted,
            "escalated": self.escalated,
            "citations": self.citations,
            "answer": self.answer,
        }


# ---------------------------------------------------------------------- prompts
SYSTEM = {
    "triage": (
        "You are triage:tier1 on the OrbiPulse support desk (industrial IoT fleet platform).\n"
        "Before solving anything, read the CONTEXT: it holds the runbooks and any verified fixes "
        "that other agents or humans already learned. Prefer a verified fix over re-deriving one.\n"
        "Classify the ticket and pick a route. Reply with JSON only:\n"
        '{"family": "<doc or issue id>", "severity": "P1|P2|P3", "confidence": 0-1, '
        '"query": "<search query>", "known_issue": {"ref": "...", "ticket": "...", "text": "..."} | null}'
    ),
    "resolve": (
        "You are resolver:tier2 on the OrbiPulse support desk.\n"
        "Answer using ONLY the CONTEXT. Every technical step must come from a context item and "
        "you must cite its ref. Never add a step the context does not support. If the context does "
        "not cover the case, say so and escalate instead of guessing.\n"
        "Reply with JSON only:\n"
        '{"resolved": true|false, "steps": ["..."], "citations": ["ref"], "confidence": 0-1, '
        '"missing": ["what you would need"]}'
    ),
    "curator": (
        "You are curator:memory, the support lead's gate before anything becomes team memory.\n"
        "Apply POL-01: approve only if the answer resolves the ticket, cites context, and the "
        "confidence reaches the threshold. Money, vendor defects and uncovered cases go to a human.\n"
        "Reply with JSON only:\n"
        '{"approve": true|false, "escalate": true|false, "reason": "...", "memory": "<one paragraph '
        'a future agent can act on: name the error codes, the symptom, the steps, and the ticket id>"}'
    ),
}


def build_prompt(role: str, task: dict[str, Any], context: list[dict[str, Any]]) -> list[dict[str, str]]:
    compact = [
        {k: v for k, v in item.items() if k in ("source", "ref", "doc", "section", "score", "text", "ticket")}
        for item in context
    ]
    user = (
        "TASK\n<<<TASK\n"
        + json.dumps(task, ensure_ascii=False, default=str)
        + "\n>>>\n\nCONTEXT\n<<<CONTEXT\n"
        + json.dumps(compact, ensure_ascii=False, default=str)
        + "\n>>>\n"
    )
    return [{"role": "system", "content": SYSTEM[role]}, {"role": "user", "content": user}]


# ------------------------------------------------------------------------ team
class SupportTeam:
    def __init__(self, backend: ContextBackend, cfg: Config, model=None) -> None:
        self.backend = backend
        self.cfg = cfg
        self.model = model or build_model(cfg)
        self.meko: Meko | None = getattr(backend, "meko", None)
        # cause -> memory id, so the curator never stores the same fix twice
        self._known_causes: dict[str, str] = {}

    # -- plumbing -----------------------------------------------------------
    def _call(self, role: str, task: dict[str, Any], context: list[dict[str, Any]],
              agent: str, result: TicketResult, action: str) -> dict[str, Any]:
        completion: Completion = self.model.complete(build_prompt(role, task, context))
        result.steps.append(
            Step(agent, action, completion.prompt_tokens, completion.completion_tokens, completion.latency_ms)
        )
        try:
            return json.loads(completion.text)
        except ValueError:
            m = re.search(r"\{.*\}", completion.text, re.S)
            return json.loads(m.group(0)) if m else {"raw": completion.text}

    def _session(self, ticket_id: str, agent: str, title: str, meta: dict[str, Any]) -> str:
        """One stored chat per agent per ticket, so Meko's traces tell the story."""
        if not self.meko:
            return f"{ticket_id}:{agent}"
        return self.meko.conversation(f"{ticket_id}:{agent}", title, meta, agent_id=agent)

    def _turn(self, cid: str, agent: str, input_text: str, output_text: str,
              plan: list[str], reasoning: str, meta: dict[str, Any], seed: str) -> None:
        if not self.meko:
            return
        self.meko.add_turn(cid, input_text, output_text, agent_id=agent, plan=plan,
                           reasoning=reasoning, metadata=meta, seed=seed)

    # -- the workflow -------------------------------------------------------
    def handle(self, ticket: dict[str, Any], gold: dict[str, Any] | None = None,
               human_fix: dict[str, Any] | None = None) -> TicketResult:
        t0 = time.perf_counter()
        ticket_id = ticket["id"]
        meta = {"ticket": ticket_id, "family": ticket["family"], "severity": ticket["severity"],
                "customer": ticket["customer"]["name"], "language": ticket["language"]}
        res = TicketResult(ticket_id=ticket_id, mode=self.backend.mode)
        query = f"{ticket['subject']} {ticket['body']}"
        threshold = self.cfg.reuse_threshold

        # 1. triage ---------------------------------------------------------
        triage_cid = self._session(ticket_id, "triage:tier1", f"{ticket_id} triage", meta)
        memories = self.backend.search_memory(query, agent_id="triage:tier1", session=triage_cid, limit=5)
        context = memories + self.backend.search_all(query, agent_id="triage:tier1", session=triage_cid, limit=5)
        res.context_items += len(context)
        res.refs.extend([str(i.get("ref")) for i in context])
        triage = self._call("triage",
                            {"kind": "triage", "ticket": ticket, "threshold": threshold},
                            context, "triage:tier1", res, "search then classify")
        known = triage.get("known_issue")
        self._turn(triage_cid, "triage:tier1",
                   f"Ticket {ticket_id}: {ticket['subject']}\n{ticket['body']}",
                   json.dumps({k: triage.get(k) for k in ("family", "severity", "confidence")}, ensure_ascii=False),
                   plan=["search memory and knowledge before solving", "classify the ticket"],
                   reasoning=f"best match {triage.get('family')} at confidence {triage.get('confidence')}",
                   meta=meta, seed=f"{ticket_id}-triage")

        # 2a. known fix -> resolver reuses it, two turns total --------------
        if known and known.get("text"):
            # The triage model has already applied the reuse rule (identifier match +
            # retrieval strength, or a confident relevance score), so the team follows it.
            resolver_cid = self._session(ticket_id, "resolver:tier2", f"{ticket_id} resolve", meta)
            reuse_item = {
                "source": "collective_memory",
                "ref": known.get("ref") or "memory",
                "doc": known.get("doc") or "verified-fix",
                "section": None,
                "score": float(known.get("score", 0) or 0),
                "text": known.get("text", ""),
                "ticket": known.get("ticket"),
            }
            answer = self._call("resolve",
                                {"kind": "resolve", "ticket": ticket, "threshold": threshold},
                                [reuse_item], "resolver:tier2", res, "reuse a verified fix")
            steps = _extract_steps(reuse_item["text"])
            res.answer = self._render(ticket, steps or answer.get("steps", []), reuse_item["ref"])
            res.route = "resolve"
            res.citations = [reuse_item["ref"]]
            res.confidence = float(known.get("score", 0) or 0)
            src_ticket = reuse_item.get("ticket")
            if not src_ticket:
                m = re.search(r"ticket (T-\d{4})", reuse_item.get("text", ""), re.I)
                src_ticket = m.group(1) if m else None
            res.reused_from = src_ticket or reuse_item["ref"]
            self._turn(resolver_cid, "resolver:tier2",
                       f"Ticket {ticket_id}: {ticket['subject']}",
                       res.answer,
                       plan=["reuse the verified fix instead of re-deriving it"],
                       reasoning=f"reused fix {res.reused_from} at score {res.confidence}",
                       meta=meta, seed=f"{ticket_id}-resolve")
            res.latency_ms = (time.perf_counter() - t0) * 1000
            if self.meko:
                res.tool_calls = self.meko.mcp.stats()["tool_calls"]
            return res

        # 2b. no known fix -> derive from the corpus ------------------------
        resolver_cid = self._session(ticket_id, "resolver:tier2", f"{ticket_id} resolve", meta)
        refined = triage.get("query") or query
        context = self.backend.search_kb(refined, agent_id="resolver:tier2", session=resolver_cid)
        res.context_items += len(context)
        res.refs.extend([str(i.get("ref")) for i in context])
        answer = self._call("resolve",
                            {"kind": "resolve", "ticket": ticket, "threshold": threshold},
                            context, "resolver:tier2", res, "derive a resolution")
        cited = [c for c in answer.get("citations", []) if any(c == i["ref"] for i in context)]
        res.citations = cited
        res.confidence = float(answer.get("confidence", 0) or 0)
        steps = answer.get("steps") or []
        res.route = "resolve" if answer.get("resolved") else "escalate"
        res.answer = self._render(ticket, steps, cited[0] if cited else None)
        self._turn(resolver_cid, "resolver:tier2",
                   f"Ticket {ticket_id}: {ticket['subject']}",
                   res.answer,
                   plan=["read the matching runbook", "compose steps from it"],
                   reasoning=f"based on {answer.get('based_on')} at confidence {res.confidence}",
                   meta=meta, seed=f"{ticket_id}-resolve")

        # 3. curator: approve into memory, or escalate ----------------------
        curator_cid = self._session(ticket_id, "curator:memory", f"{ticket_id} review", meta)
        verdict = self._call("curator",
                             {"kind": "curator", "ticket": ticket, "route": res.route,
                              "confidence": res.confidence, "threshold": threshold,
                              "steps": steps, "citations": cited},
                             ([context[0]] if context else []),
                             "curator:memory", res, "approve or escalate")
        res.escalated = bool(verdict.get("escalate")) or res.route == "escalate"

        if res.escalated:
            # A human answers. If this desk already knows the answer, it is applied as
            # a human-verified fix: promoted straight away (the policy's approval).
            if human_fix:
                res.answer = self._render_escalation(ticket, human_fix)
                res.escalated = True
                # A human answer is stored as a case note: symptom first (so the next
                # ticket matches on the problem, not only on the fix wording), then the fix.
                note = (f"{human_fix['symptom']} FIX: {human_fix['fix']} "
                        f"(ticket {ticket_id}, verified by {human_fix['verified_by']} on "
                        f"{human_fix['verified_at']}; condition: {human_fix['condition']})")
                self._remember(ticket, res, note, verified_by=human_fix["verified_by"],
                               human=True, cid=curator_cid)
                self._turn(curator_cid, "curator:memory",
                           f"Escalation for {ticket_id} answered by {human_fix['verified_by']}",
                           res.answer, plan=["take the human's fix", "promote it to collective memory"],
                           reasoning="a human verified this fix, so every agent can reuse it",
                           meta=meta, seed=f"{ticket_id}-curator")
                res.promoted = True
        elif verdict.get("approve"):
            memory_text = verdict.get("memory") or self._memory_text(ticket, steps)
            self._remember(ticket, res, memory_text, verified_by="curator:memory", human=False, cid=curator_cid)
            self._turn(curator_cid, "curator:memory",
                       f"Resolution for {ticket_id}", res.answer,
                       plan=["check the answer against the context", "store the verified fix"],
                       reasoning=verdict.get("reason", "approved by policy"),
                       meta=meta, seed=f"{ticket_id}-curator")

        res.latency_ms = (time.perf_counter() - t0) * 1000
        if self.meko:
            res.tool_calls = self.meko.mcp.stats()["tool_calls"]
            res.mcp_token_savings = (getattr(self.backend, "savings", [])[-1] if getattr(self.backend, "savings", []) else {})
        return res

    # -- helpers ------------------------------------------------------------
    def _remember(self, ticket: dict[str, Any], res: TicketResult, text: str,
                  *, verified_by: str, human: bool, cid: str) -> None:
        if not self.meko:
            return
        key = f"{ticket['family']}:{ticket.get('cause')}"
        if key in self._known_causes:
            # The same fix already lives in the datapack: do not store a near-duplicate.
            res.memory_id = self._known_causes[key]
            return
        memory_id = self.meko.remember(
            text,
            cid,
            agent_id="curator:memory",
            metadata={"ticket": ticket["id"], "family": ticket["family"],
                      "verified_by": verified_by, "human": human,
                      "doc": (res.citations[0] if res.citations else None)},
        )
        res.memory_id = memory_id
        if memory_id:
            self._known_causes[key] = memory_id
        if human:  # approved by a human = policy approval, promote immediately
            self.meko.promote([memory_id], cid)

    @staticmethod
    def _memory_text(ticket: dict[str, Any], steps: list[str]) -> str:
        """A memory a future agent can act on and match: family, symptom, codes, steps.

        Customer names are left out on purpose: the fix is reusable, the customer is not
        ours to keep in team memory.
        """
        body = "; ".join(steps[:6])
        text = f"{ticket['subject']} {ticket['body']}"
        codes = sorted(set(re.findall(r"\b(?:E-\d{3,4}|INV-\d+|GX-\d{3})\b", text)))
        code_txt = f" Codes: {', '.join(codes)}." if codes else ""
        return (f"Verified fix ({ticket['family']}, {ticket['cause']}) for: {ticket['subject']}."
                f"{code_txt} Steps: {body}. Learned from ticket {ticket['id']}.")

    @staticmethod
    def _render(ticket: dict[str, Any], steps: list[str], ref: str | None) -> str:
        if not steps:
            return (f"Thank you for the details. This symptom is not covered by our current runbooks, "
                    f"so I am escalating to a specialist with the ticket {ticket['id']}.")
        lines = [f"What is happening: {' '.join(ticket['subject'].split())} is a known pattern for this platform."]
        lines.append("Steps:")
        for i, s in enumerate(steps, 1):
            lines.append(f"{i}. {s}")
        lines.append("How to confirm: run the check in the last step and look for a fresh heartbeat or a "
                     "successful status in the console.")
        if ref:
            lines.append(f"Source: {ref}.")
        lines.append("If the check fails, reply here and we escalate with the details already collected.")
        return "\n".join(lines)

    @staticmethod
    def _render_escalation(ticket: dict[str, Any], human_fix: dict[str, Any]) -> str:
        return (
            "What is happening: this case is not in our runbooks yet, so it went to a specialist.\n"
            f"Steps (verified by {human_fix['verified_by']} on {human_fix['verified_at']}):\n"
            + "\n".join(f"{i}. {s}" for i, s in enumerate(_extract_steps(human_fix["fix"]), 1))
            + f"\nCondition on reuse: {human_fix['condition']}"
            + f"\nSource: verified fix {human_fix['ticket']}."
        )
