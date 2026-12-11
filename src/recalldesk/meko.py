"""High-level Meko operations used by the agents.

Every call here maps to one Meko MCP tool; nothing is stored on the side.
That is the point of the project: memory, knowledge, conversations, artifacts
and traces are all Meko's, so a second agent (or a second client) sees them.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Iterable

from .config import Config
from .mcp_client import MekoError, MekoMCP


@dataclass
class Hit:
    """One retrieved piece of context."""

    source: str            # memory | knowledge_base | conversation
    text: str
    score: float
    ref: str               # memory id / document name / conversation id
    meta: dict[str, Any]

    def cite(self) -> str:
        return f"[{self.source}:{self.ref}]"


def _first(d: dict[str, Any], *keys: str, default=None):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return default


class Meko:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.mcp = MekoMCP(cfg.meko_url, cfg.meko_token)
        self.mcp.initialize()
        self.datapack_id: str | None = None
        self.bootstrap_cid: str | None = None
        self._ingest_cid: str | None = None

    # ------------------------------------------------------------------ datapack
    def bootstrap_conversation(self) -> str:
        """Meko wants a stored chat on every call, including provisioning.

        The first conversation therefore lives in the default datapack and is
        only used as the calling context for datapack_list / datapack_create.
        """
        if self.bootstrap_cid:
            return self.bootstrap_cid
        res = self.mcp.call(
            "conversation_create",
            {"session_id": "recalldesk-bootstrap", "title": "RecallDesk bootstrap",
             "agent_id": "system:recalldesk", "metadata": json.dumps({"role": "bootstrap"})},
        )
        data = res.get("data", res)
        self.bootstrap_cid = data.get("conversation_id") or data.get("id")
        if not self.bootstrap_cid:
            raise MekoError(f"could not open a bootstrap conversation: {res}")
        return self.bootstrap_cid

    def ensure_datapack(self) -> str:
        if self.datapack_id:
            return self.datapack_id
        cid = self.bootstrap_conversation()
        listing = self.mcp.call("datapack_list", {"limit": 100, "conversation_id": cid})
        items = _first(listing, "data", default=[]) or []
        if isinstance(items, dict):
            items = items.get("items", [])
        for d in items:
            if d.get("datapack_name") == self.cfg.datapack_name:
                self.datapack_id = d["datapack_id"]
                return self.datapack_id
        created = self.mcp.call(
            "datapack_create", {"name": self.cfg.datapack_name, "conversation_id": cid}
        )
        data = created.get("data", created)
        self.datapack_id = data.get("datapack_id") or data.get("id")
        if not self.datapack_id:
            raise MekoError(f"could not create datapack: {created}")
        return self.datapack_id

    def ingest_conversation(self) -> str:
        """A stored chat inside the target datapack for non-ticket operations."""
        if self._ingest_cid:
            return self._ingest_cid
        res = self.mcp.call(
            "conversation_create",
            {"session_id": "recalldesk-ingest", "title": "RecallDesk knowledge ingest",
             "agent_id": "system:ingest", "datapack_id": self.ensure_datapack(),
             "metadata": json.dumps({"role": "ingest"})},
        )
        data = res.get("data", res)
        self._ingest_cid = data.get("conversation_id") or data.get("id")
        if not self._ingest_cid:
            raise MekoError(f"could not open the ingest conversation: {res}")
        return self._ingest_cid

    def metrics(self, days: int = 0) -> dict[str, Any]:
        return self.mcp.call(
            "datapack_metrics",
            {"datapack_id": self.ensure_datapack(), "days": days, "conversation_id": self.ingest_conversation()},
        )

    def describe(self) -> dict[str, Any]:
        return self.mcp.call(
            "datapack_describe",
            {"datapack_id": self.ensure_datapack(), "conversation_id": self.ingest_conversation()},
        )

    # --------------------------------------------------------------- knowledge
    def upload_knowledge(self, paths: Iterable[str]) -> list[dict[str, Any]]:
        """Upload documents to the knowledge base and wait until they are searchable."""
        out = []
        for p in paths:
            res = self.mcp.call(
                "knowledgebase_upload_file",
                {"path": str(p), "datapack_id": self.ensure_datapack(),
                 "conversation_id": self.ingest_conversation()},
            )
            out.append(res)
        return out

    def knowledge_search(self, query: str, conversation_id: str, *, agent_id: str, limit: int = 5) -> list[Hit]:
        res = self.mcp.call(
            "knowledgebase_search",
            {"query": query, "conversation_id": conversation_id, "datapack_id": self.ensure_datapack(),
             "agent_id": agent_id, "limit": limit},
        )
        payload = res.get("results") or res.get("data") or res
        if isinstance(payload, dict):
            items = payload.get("results") or payload.get("items") or payload.get("chunks") or []
            if isinstance(items, dict):
                items = items.get("results", [])
        else:
            items = payload or []
        hits = []
        for i in items:
            if not isinstance(i, dict):
                continue
            dist = i.get("distance")
            score = max(0.0, 1.0 - _coerce_score(dist)) if dist is not None else _coerce_score(i.get("rerank_score"))
            meta = i.get("metadata_filters") or {}
            hits.append(Hit(
                "collective_memory" if str(meta.get("source", "")) == "memory" else "knowledge_base",
                str(_first(i, "chunk_text", "text", "content", default="")),
                score,
                str(_first(i, "document_id", "document_name", "id", default="")),
                meta if isinstance(meta, dict) else {},
            ))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits

    # ------------------------------------------------------------- conversations
    def conversation(self, session_id: str, title: str, metadata: dict[str, Any] | None = None,
                     agent_id: str = "curator:recalldesk") -> str:
        """Open (or reconnect) the stored chat for one agent working on one ticket.

        Meko refuses a turn from an agent that did not open the conversation, so
        the datapack holds one thread per agent per ticket: that also gives the
        trace view a clean per-agent story.
        """
        res = self.mcp.call(
            "conversation_create",
            {
                "session_id": session_id,
                "title": title,
                "datapack_id": self.ensure_datapack(),
                "agent_id": agent_id,
                "metadata": json.dumps(metadata or {}),
            },
        )
        data = res.get("data", res)
        cid = data.get("conversation_id") or data.get("id")
        if not cid:
            raise MekoError(f"conversation_create returned no id: {res}")
        return cid

    def add_turn(self, conversation_id: str, input_text: str, output_text: str, *,
                 agent_id: str, plan: list[str] | None = None, reasoning: str | None = None,
                 metadata: dict[str, Any] | None = None, seed: str | None = None) -> dict[str, Any]:
        args: dict[str, Any] = {
            "conversation_id": conversation_id,
            "input": input_text,
            "output": output_text,
            "agent_id": agent_id,
            "datapack_id": self.ensure_datapack(),
            "plan": plan or [],
            "reasoning": reasoning or "",
            "metadata": json.dumps(metadata or {}),
        }
        if seed:
            args["seed"] = seed
        return self.mcp.call("conversation_add_message", args)

    # ------------------------------------------------------------------ memory
    def remember(self, text: str, conversation_id: str, *, agent_id: str,
                 metadata: dict[str, Any] | None = None, run_id: str | None = None) -> str | None:
        args = {
            "text": text,
            "conversation_id": conversation_id,
            "datapack_id": self.ensure_datapack(),
            "agent_id": agent_id,
            "metadata": json.dumps(metadata or {}),
        }
        if run_id:
            args["run_id"] = run_id
        res = self.mcp.call("memory_add", args)
        data = res.get("data", res)
        results = data.get("results") if isinstance(data, dict) else None
        if results:
            return results[0].get("id")
        if isinstance(data, dict):
            ids = data.get("memory_ids") or data.get("ids") or []
            if isinstance(ids, str):
                return ids
            if ids:
                return ids[0]
            if data.get("id"):
                return data["id"]
        return None

    def promote(self, memory_ids: list[str], conversation_id: str, agent_id: str = "curator:recalldesk") -> dict[str, Any]:
        if not memory_ids:
            return {"data": {"inserted_ids": []}}
        return self.mcp.call(
            "memory_promote",
            {
                "memory_ids": memory_ids,
                "conversation_id": conversation_id,
                "datapack_id": self.ensure_datapack(),
                "agent_id": agent_id,
            },
        )

    # ------------------------------------------------------------------ search
    def context_search(self, query: str, conversation_id: str, *, agent_id: str,
                       limit: int | None = None) -> tuple[list[Hit], dict[str, Any]]:
        """Run one Meko context_search. Returns (hits, token_savings)."""
        res = self.mcp.call(
            "context_search",
            {
                "query": query,
                "conversation_id": conversation_id,
                "datapack_id": self.ensure_datapack(),
                "agent_id": agent_id,
                "limit": limit or self.cfg.evidence_limit,
                "force_source": "auto",
            },
        )
        savings = res.get("token_savings") or {}
        return parse_context_hits(res), savings

    def memory_search(self, query: str, conversation_id: str, *, agent_id: str, limit: int = 5) -> list[Hit]:
        res = self.mcp.call(
            "memory_search",
            {
                "query": query,
                "conversation_id": conversation_id,
                "datapack_id": self.ensure_datapack(),
                "agent_id": agent_id,
                "limit": limit,
            },
        )
        return parse_memory_hits(res)

    # ---------------------------------------------------------------- artifacts
    def put_artifact(self, filename: str, data: bytes, content_type: str, conversation_id: str,
                     agent_id: str = "curator:recalldesk") -> dict[str, Any]:
        import base64

        res = self.mcp.call(
            "artifact_put",
            {
                "filename": filename,
                "content_base64": base64.b64encode(data).decode(),
                "content_type": content_type,
                "conversation_id": conversation_id,
                "datapack_id": self.ensure_datapack(),
                "agent_id": agent_id,
            },
        )
        return res.get("data", res)


# --------------------------------------------------------------------- parsing
def _coerce_score(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def parse_context_hits(res: dict[str, Any]) -> list[Hit]:
    """Normalise context_search's three buckets into one ranked list.

    Meko answers `{"results": {"memory": [...], "knowledge_base": [...],
    "conversation": {"hits": [...], "thread": [...]}}}`; keeping the source
    label lets the resolver cite where a step came from and the scorer tell a
    reused fix from a runbook step.
    """
    payload = res.get("results") or res.get("data") or res
    hits: list[Hit] = []
    if not isinstance(payload, dict):
        return hits

    for key, source in (("memory", "memory"), ("memories", "memory"),
                        ("knowledge_base", "knowledge_base"), ("knowledgebase", "knowledge_base"),
                        ("conversation", "conversation"), ("conversations", "conversation")):
        bucket = payload.get(key)
        if not bucket:
            continue
        if isinstance(bucket, dict):
            items = bucket.get("results") or bucket.get("hits") or bucket.get("items") \
                or bucket.get("thread") or []
        else:
            items = bucket
        for it in items or []:
            if not isinstance(it, dict):
                continue
            text = _first(it, "memory", "chunk_text", "content", "text", "summary", "input", "message", default="")
            meta = it.get("metadata_filters") or it.get("metadata") or {}
            meta = meta if isinstance(meta, dict) else {}
            # A promoted memory is re-indexed into the knowledge base; label it
            # collective memory so the resolver can prefer a shared, human
            # approved fix over a runbook step.
            label = "collective_memory" if (source == "knowledge_base" and str(meta.get("source", "")) == "memory") else source
            if source == "knowledge_base":
                # `rerank_score` is a relative rank signal; `distance` is the absolute
                # hybrid distance, so similarity = 1 - distance is what a reader expects
                # a relevance number to mean.
                dist = _first(it, "distance", default=None)
                score = (max(0.0, 1.0 - _coerce_score(dist)) if dist is not None
                         else _coerce_score(_first(it, "rerank_score", default=0)))
                ref = _first(it, "document_id", "document_name", "filename", "id", default="")
            elif source == "conversation":
                score = max(0.0, 1.0 - _coerce_score(_first(it, "distance", default=1)))
                ref = _first(it, "message_id", "conversation_id", default="")
            else:
                score = _coerce_score(_first(it, "score", "similarity", "relevance", default=0))
                ref = _first(it, "id", "memory_id", default="")
            hits.append(Hit(label, str(text), score, str(ref), meta))
    # Meko can return the same chunk from two indexes (knowledge base and
    # promoted-memory views); keep the first, best-ranked copy.
    seen, unique = set(), []
    for h in hits:
        key = (h.source, h.ref, h.text[:80])
        if key in seen:
            continue
        seen.add(key)
        unique.append(h)
    unique.sort(key=lambda h: h.score, reverse=True)
    return unique


def parse_memory_hits(res: dict[str, Any]) -> list[Hit]:
    payload = res.get("results") or res.get("data") or res
    items = []
    if isinstance(payload, dict):
        items = payload.get("memories") or payload.get("results") or payload.get("items") or []
    elif isinstance(payload, list):
        items = payload
    hits = []
    for it in items:
        if not isinstance(it, dict):
            continue
        hits.append(
            Hit(
                "memory",
                str(_first(it, "memory", "text", "content", default="")),
                _coerce_score(_first(it, "score", "similarity", default=0)),
                str(_first(it, "id", "memory_id", default="")),
                it.get("metadata") or {},
            )
        )
    hits.sort(key=lambda h: h.score, reverse=True)
    return hits


def wait_until_ready(meko: Meko, keys: list[str], timeout_s: float = 120.0) -> dict[str, str]:
    """Poll document status until each upload is completed/failed."""
    states: dict[str, str] = {}
    deadline = time.time() + timeout_s
    pending = list(keys)
    while pending and time.time() < deadline:
        still = []
        for k in pending:
            try:
                res = meko.mcp.call(
                    "knowledgebase_document_status",
                    {"document_key": k, "datapack_id": meko.ensure_datapack(),
                     "conversation_id": meko.ingest_conversation()},
                )
                state = str((res.get("data", res) or {}).get("state", "")).lower()
            except MekoError:
                state = ""
            states[k] = state
            if state in ("completed", "failed", "abandoned", "oversized"):
                continue
            still.append(k)
        pending = still
        if pending:
            time.sleep(1.5)
    return states
