"""Minimal MCP client for Meko (JSON-RPC 2.0 over HTTP, streamable responses).

Why a hand-written client: the hackathon entry must show agents talking to Meko
through its MCP endpoint, not through a bespoke SDK. This client implements
`initialize` -> `tools/list` -> `tools/call`, which is all an MCP tool caller
needs, and it records per-call latency and payload size so the benchmark can
report real numbers.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

import requests


class MekoError(RuntimeError):
    pass


@dataclass
class ToolCall:
    tool: str
    ok: bool
    latency_ms: float
    request_bytes: int
    response_chars: int
    error: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)


class MekoMCP:
    """Thin MCP-over-HTTP client bound to one Meko deployment."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:7777",
        token: str | None = None,
        *,
        user_agent: str = "recalldesk/1.0",
        timeout: float = 60.0,
    ) -> None:
        if not base_url.rstrip("/").endswith("/mcp"):
            base_url = base_url.rstrip("/") + "/mcp"
        self.base_url = base_url
        self.token = token
        self.user_agent = user_agent
        self.timeout = timeout
        self.session = requests.Session()
        self.calls: list[ToolCall] = []
        self._id = 0
        self._session_id: str | None = None

    # ---------------------------------------------------------------- transport
    def _headers(self) -> dict[str, str]:
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": self.user_agent,
        }
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if self._session_id:
            h["Mcp-Session-Id"] = self._session_id
        return h

    def _post(self, body: dict[str, Any]) -> tuple[int, Any]:
        r = self.session.post(self.base_url, headers=self._headers(), json=body, timeout=self.timeout)
        self._session_id = r.headers.get("mcp-session-id", self._session_id)
        ctype = r.headers.get("content-type", "")
        if "text/event-stream" in ctype:
            msgs = [json.loads(line[5:].strip()) for line in r.text.splitlines() if line.startswith("data:")]
            return r.status_code, (msgs[-1] if msgs else None)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, {"raw": r.text}

    def _rpc(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self._id += 1
        status, msg = self._post({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}})
        if not isinstance(msg, dict):
            raise MekoError(f"{method}: unexpected response (HTTP {status})")
        if "error" in msg and msg["error"]:
            raise MekoError(f"{method}: {msg['error'].get('message', msg['error'])}")
        return msg.get("result")

    # ------------------------------------------------------------------- set up
    def initialize(self) -> dict[str, Any]:
        result = self._rpc(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "recalldesk", "version": "1.0"},
            },
        )
        try:  # best effort notification; servers tolerate it going missing
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except Exception:
            pass
        return result or {}

    def list_tools(self) -> list[dict[str, Any]]:
        return (self._rpc("tools/list") or {}).get("tools", [])

    # ------------------------------------------------------------------- calling
    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Call one MCP tool. Returns the parsed JSON payload Meko sends back."""
        t0 = time.perf_counter()
        req_bytes = len(json.dumps(arguments).encode())
        try:
            result = self._rpc("tools/call", {"name": tool, "arguments": arguments})
        except Exception as exc:  # network or JSON-RPC error
            self.calls.append(
                ToolCall(tool, False, (time.perf_counter() - t0) * 1000, req_bytes, 0, str(exc))
            )
            raise
        latency = (time.perf_counter() - t0) * 1000
        text = ""
        for block in (result or {}).get("content", []):
            if block.get("type") == "text":
                text += block.get("text", "")
        if (result or {}).get("isError"):
            self.calls.append(ToolCall(tool, False, latency, req_bytes, len(text), text[:500]))
            raise MekoError(f"{tool} failed: {text[:500]}")
        payload: Any = {}
        if text:
            try:
                payload = json.loads(text)
            except ValueError:
                payload = {"text": text}
        self.calls.append(ToolCall(tool, True, latency, req_bytes, len(text), None, payload if isinstance(payload, dict) else {}))
        return payload if isinstance(payload, dict) else {"data": payload}

    # ----------------------------------------------------------------- reporting
    def stats(self) -> dict[str, Any]:
        ok = [c for c in self.calls if c.ok]
        lat = sorted(c.latency_ms for c in ok)
        return {
            "tool_calls": len(self.calls),
            "tool_calls_failed": len(self.calls) - len(ok),
            "tool_latency_ms_mean": round(sum(lat) / len(lat), 2) if lat else 0.0,
            "tool_latency_ms_p95": round(lat[int(0.95 * (len(lat) - 1))], 2) if lat else 0.0,
            "mcp_response_chars": sum(c.response_chars for c in self.calls),
            "by_tool": {
                name: sum(1 for c in self.calls if c.tool == name)
                for name in sorted({c.tool for c in self.calls})
            },
        }
