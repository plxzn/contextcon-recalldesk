"""Model layer.

Two providers, one interface, identical prompts:

* `ReferenceModel` - deterministic and offline. It reads the context blocks it is
  given, ranks them against the ticket with a keyword/overlap score, and copies
  the fix steps out of the winning evidence. It cannot invent a step, so the
  quality of its answer is exactly the quality of the context it was handed:
  which is the thing this project measures. Zero cost, fully reproducible.
* `OpenAICompatProvider` - any OpenAI-compatible endpoint (OpenAI, Groq,
  Together, a local llama.cpp server). Set RECALLDESK_LLM=openai plus
  RECALLDESK_LLM_BASE_URL / _API_KEY / _MODEL and the same agents run on a real
  model. No paid key is needed for the published results.

Token accounting counts the exact prompt sent to the model, so the baseline
(full-context) and Meko (retrieved-context) runs are comparable.
"""
from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass
from typing import Any

from .config import Config

try:  # optional, only for accurate token counts
    import tiktoken

    _ENC = tiktoken.get_encoding("cl100k_base")
except Exception:  # pragma: no cover - offline fallback
    _ENC = None


def count_tokens(text: str) -> int:
    if _ENC is not None:
        return len(_ENC.encode(text))
    return max(1, math.ceil(len(text) / 4))


@dataclass
class Completion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    provider: str


CONTEXT_RE = re.compile(r"<<<CONTEXT\n(.*?)\n>>>", re.S)
TASK_RE = re.compile(r"<<<TASK\n(.*?)\n>>>", re.S)

STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "was",
    "we", "our", "you", "your", "it", "this", "that", "with", "at", "as", "by", "be",
    "have", "has", "not", "no", "all", "us", "from", "since", "after", "before", "but",
    "they", "their", "them", "i", "my", "me", "do", "does", "did", "can", "could",
    "would", "should", "will", "if", "so", "than", "then", "there", "here", "when",
    "what", "which", "who", "how", "why", "about", "into", "over", "under", "again",
    "very", "just", "any", "some", "more", "most", "much", "also", "been", "being",
}


def keywords(text: str) -> set[str]:
    out = set()
    for raw in re.findall(r"[A-Za-z0-9][A-Za-z0-9_.:-]{1,}", text):
        w = raw.lower().strip(".:-")
        if len(w) < 3 or w in STOP:
            continue
        out.add(w)
    return out


def overlap(ticket_kw: set[str], text: str) -> float:
    """Share of the ticket's salient terms a piece of context covers."""
    if not ticket_kw:
        return 0.0
    ctx = keywords(text)
    if not ctx:
        return 0.0
    hit = ticket_kw & ctx
    # error codes and model names matter far more than ordinary words
    weighted = sum(3.0 if any(c.isdigit() for c in w) else 1.0 for w in hit)
    total = sum(3.0 if any(c.isdigit() for c in w) else 1.0 for w in ticket_kw)
    return min(1.0, weighted / total)


ID_RE = re.compile(
    r"\b(?:E-\d{3,4}|INV-\d+|GX-\d{3}(?!-)|SAML_[A-Z_]{3,}|missing_attribute: email|[A-Z]{4,}_[A-Z_]{3,})\b"
)

# Codes that several unrelated causes share: matching on them says nothing about
# the cause, so they never count as evidence of the same issue.
GENERIC_IDS = {"E-5001"}


def identifiers(text: str) -> set[str]:
    """Machine-checkable identifiers: error codes, invoice ids, model names, SAML codes."""
    return {m.group(0) for m in ID_RE.finditer(text or "")} - GENERIC_IDS


def assess(evidence: str, ticket_text: str, *, heading: str | None = None,
           retrieval: float = 0.0) -> tuple[float, float, float]:
    """How much does this evidence actually support an answer?

    Returns (confidence, identifier_coverage, lexical_coverage). The three signals
    are deliberately different in kind, so no single one can fake an answer:

      * lexical coverage - does the text use the ticket's salient terms
      * identifier coverage - is the ticket's error code / model / invoice id named
        in the part of the evidence that says what the cause *is* (heading or lead)
      * retrieval strength  - how strongly Meko ranked this piece

    A confident answer needs a clear winner; a code that appears somewhere deep in
    an unrelated runbook does not count, which is why GX-200 tickets do not match
    the E-5001 firewall runbook.
    """
    sim = overlap(keywords(ticket_text), evidence)
    ids = identifiers(ticket_text)
    lead = f"{heading or ''} {(evidence or '')[:320]}".lower()
    cov = (sum(1 for i in ids if i.lower() in lead) / len(ids)) if ids else 0.0
    conf = 0.45 * sim + 0.30 * cov + 0.25 * min(1.0, retrieval / 0.9)
    return round(conf, 3), cov, sim


def _sections(text: str) -> list[tuple[str, str]]:
    """Split a runbook into (heading, body) pairs on `###` headings."""
    parts = re.split(r"\n###\s+", text or "")
    out: list[tuple[str, str]] = []
    for part in parts[1:]:
        head, _, body = part.partition("\n")
        out.append((head.strip(), body))
    return out


def _fix_block(text: str) -> str:
    m = re.search(r"\bFix:\s*(.+)", text, re.S | re.I)
    return m.group(1) if m else text


def _extract_steps(text: str, limit: int = 6) -> list[str]:
    """Pull the actionable steps out of a runbook 'Fix:' block or a fix memory."""
    block = text
    m = re.search(r"\bFix:\s*(.+)", text, re.S | re.I)
    if m:
        block = m.group(1)
    steps: list[str] = []
    for line in block.splitlines():
        line = line.strip().strip("`").strip()
        if not line:
            continue
        if re.match(r"^(orbi-agent|orbi-|POST |GET |timedatectl|journalctl|export |icacls)", line):
            steps.append(line)
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            s = sentence.strip(" .")
            if len(s) < 12:
                continue
            s = re.sub(r"^(then|and|finally|also|verify with)\s+", "", s, flags=re.I)
            steps.append(s)
    seen, out = set(), []
    for s in steps:
        key = re.sub(r"\W+", "", s.lower())[:60]
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def extract_fix(text: str, ticket_kw: set[str], limit: int = 6) -> tuple[list[str], str | None]:
    """Take the steps out of the evidence that actually matches the ticket.

    A whole runbook holds several causes; the section whose heading and body best
    cover the ticket's terms wins, and only its `Fix:` block becomes steps. That
    keeps a stuffed-corpus baseline honest: it has the document, but it still has
    to find the right section among the noise.
    """
    text = text or ""
    sections = _sections(text)
    if sections:
        best = max(sections, key=lambda s: overlap(ticket_kw, s[0] + " " + s[1]))
        return _extract_steps(_fix_block(best[1]), limit), best[0]
    return _extract_steps(text, limit), None


class ReferenceModel:
    """Deterministic 'model': grounded selection + verbatim step extraction."""

    name = "reference-deterministic"

    def complete(self, messages: list[dict[str, str]]) -> Completion:
        t0 = time.perf_counter()
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        user = "\n".join(m["content"] for m in messages if m["role"] == "user")
        prompt_tokens = count_tokens(system + user)
        task_m = TASK_RE.search(user)
        ctx_m = CONTEXT_RE.search(user)
        task = json.loads(task_m.group(1)) if task_m else {}
        context = json.loads(ctx_m.group(1)) if ctx_m else []
        ticket = task.get("ticket", {})
        ticket_text = f"{ticket.get('subject','')} {ticket.get('body','')}"
        tkw = keywords(ticket_text)
        threshold = float(task.get("threshold", 0.62))

        scored = []
        usable = {"knowledge_base", "memory", "collective_memory", "corpus"}
        for item in context:
            if item.get("source") not in usable:
                continue  # a past chat is context, never a fix to copy
            text = item.get("text", "")
            if text.strip() and text.strip() in ticket_text:
                continue  # the ticket itself is not evidence
            conf, cov, sim = assess(text, ticket_text, heading=item.get("section"),
                                    retrieval=float(item.get("score") or 0.0))
            scored.append((conf, sim, cov, item))
        scored.sort(key=lambda x: x[0], reverse=True)
        best = scored[0] if scored else (0.0, 0.0, 0.0, None)

        if task.get("kind") == "triage":
            known = None
            item = best[3]
            # Reuse is decided on verified fixes specifically: a runbook that ranks
            # slightly higher does not stop the desk from recognising an issue it has
            # already solved.
            mem = [x for x in scored if x[3].get("source") in ("memory", "collective_memory")]
            mem_best = max(mem, key=lambda x: x[0], default=None)
            reuse_ok = mem_best is not None and (
                mem_best[2] >= 0.999 or mem_best[0] >= 0.70)
            if reuse_ok:
                item_known = mem_best[3]
                known = {
                    "ref": item_known.get("ref"),
                    "doc": item_known.get("doc"),
                    "ticket": item_known.get("ticket") or (item_known.get("meta") or {}).get("ticket"),
                    "text": item_known.get("text"),
                    "score": round(mem_best[0], 3),
                }
            payload = {
                "family": item.get("doc") if item else None,
                "severity": ticket.get("severity_guess", "P2"),
                "known_issue": known,
                "confidence": round(best[0], 3),
                # Search with the ticket's own words: a bag of alphabetised keywords
                # loses the phrase-level signal the hybrid retriever uses.
                "query": ticket_text.strip()[:400],
            }
        elif task.get("kind") == "curator":
            steps = task.get("steps") or []
            citations = task.get("citations") or []
            confidence = float(task.get("confidence") or 0.0)
            route = task.get("route")
            needs_human = (route == "escalate" or not steps or not citations
                           or confidence < threshold or ticket.get("money_impact"))
            memory = None
            if not needs_human:
                codes = sorted(identifiers(ticket_text))
                code_txt = f" Codes: {', '.join(codes)}." if codes else ""
                memory = (f"Verified fix ({ticket.get('family')}) for {ticket.get('subject')}.{code_txt} "
                          + "; ".join(steps[:6]) + f". Learned from ticket {ticket.get('id')}.")
            payload = {
                "approve": not needs_human,
                "escalate": needs_human,
                "reason": ("policy POL-01: no verified fix or low confidence" if needs_human
                           else "policy POL-01: resolved, cited and above threshold"),
                "memory": memory,
            }
        else:  # resolve
            # A runbook's "Symptoms" or "First checks" section describes the ticket but
            # does not fix it. A support engineer reads the cause sections; so does the
            # model, which ranks cause sections (C1, C2, ...) and verified fixes first.
            def is_fix(x) -> bool:
                section = str(x[3].get("section") or "")
                return bool(re.search(r"(^|[>])\s*C\d", section)) or x[3].get("source") in (
                    "memory", "collective_memory")

            candidates = [x for x in scored if is_fix(x)] or scored
            pick = max(candidates, key=lambda x: x[0]) if candidates else None
            item = pick[3] if pick else None
            steps, section = extract_fix(item.get("text", ""), tkw) if item else ([], None)
            conf, cov, sim = (pick[0], pick[2], pick[1]) if pick else (0.0, 0.0, 0.0)
            retrieval = float(item.get("score") or 0) if item else 0.0
            ids = identifiers(ticket_text)
            if ids:
                grounded = (cov >= 0.999 and retrieval >= 0.35) or conf >= 0.55
            else:
                grounded = conf >= 0.42 and retrieval >= 0.30
            resolved = bool(steps) and grounded
            missing = [] if resolved else ["a runbook or verified fix for this symptom"]
            payload = {
                "resolved": resolved,
                "steps": steps,
                "citations": [item.get("ref")] if item and steps else [],
                "confidence": round(conf, 3),
                "missing": missing,
                "based_on": item.get("doc") if item else None,
                "section": section or (item.get("section") if item else None),
            }
        text = json.dumps(payload, ensure_ascii=False)
        return Completion(text, prompt_tokens, count_tokens(text), (time.perf_counter() - t0) * 1000, self.name)


class OpenAICompatProvider:
    """Any OpenAI-compatible chat endpoint (no vendor lock, no paid key required)."""

    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        import requests

        self._requests = requests
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.name = f"openai-compat:{model}"

    def complete(self, messages: list[dict[str, str]]) -> Completion:
        t0 = time.perf_counter()
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        r = self._requests.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            json=body,
            timeout=120,
        )
        r.raise_for_status()
        data = r.json()
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        return Completion(
            text,
            int(usage.get("prompt_tokens") or count_tokens(json.dumps(messages))),
            int(usage.get("completion_tokens") or count_tokens(text)),
            (time.perf_counter() - t0) * 1000,
            self.name,
        )


def build_model(cfg: Config):
    if cfg.llm_provider.lower() in ("openai", "openai-compat", "compat"):
        if not cfg.llm_base_url or not cfg.llm_api_key:
            raise SystemExit("RECALLDESK_LLM=openai needs RECALLDESK_LLM_BASE_URL and RECALLDESK_LLM_API_KEY")
        return OpenAICompatProvider(cfg.llm_base_url, cfg.llm_api_key, cfg.llm_model)
    return ReferenceModel()
