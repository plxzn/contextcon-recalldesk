"""Configuration for RecallDesk.

Everything is environment-driven so the same code runs against
  * the open-source Meko build on this machine (free, no account), or
  * Meko Cloud / BYOC (the datapack is served from YugabyteDB),
without a code change.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _default_local_token() -> str | None:
    """Read the token of a local Meko install (`meko token --json`)."""
    exe = shutil.which("meko") or str(Path.home() / ".local/bin/meko")
    if not Path(exe).exists():
        return None
    try:
        out = subprocess.run([exe, "token", "--json"], capture_output=True, text=True, timeout=20)
        return json.loads(out.stdout)["token"]
    except Exception:
        return None


@dataclass
class Config:
    meko_url: str = field(default_factory=lambda: os.getenv("MEKO_URL", "http://127.0.0.1:7777"))
    meko_token: str | None = field(default_factory=lambda: os.getenv("MEKO_TOKEN") or _default_local_token())
    datapack_name: str = field(default_factory=lambda: os.getenv("MEKO_DATAPACK", "recalldesk"))
    kb_dir: Path = field(default_factory=lambda: Path(os.getenv("RECALLDESK_KB", ROOT / "data" / "kb")))
    tickets_path: Path = field(default_factory=lambda: Path(os.getenv("RECALLDESK_TICKETS", ROOT / "data" / "tickets.jsonl")))
    gold_path: Path = field(default_factory=lambda: Path(os.getenv("RECALLDESK_GOLD", ROOT / "data" / "gold_fixes.json")))
    results_dir: Path = field(default_factory=lambda: Path(os.getenv("RECALLDESK_RESULTS", ROOT / "results")))
    llm_provider: str = field(default_factory=lambda: os.getenv("RECALLDESK_LLM", "deterministic"))
    llm_base_url: str = field(default_factory=lambda: os.getenv("RECALLDESK_LLM_BASE_URL", ""))
    llm_api_key: str = field(default_factory=lambda: os.getenv("RECALLDESK_LLM_API_KEY", ""))
    llm_model: str = field(default_factory=lambda: os.getenv("RECALLDESK_LLM_MODEL", "gpt-4o-mini"))
    evidence_limit: int = field(default_factory=lambda: int(os.getenv("RECALLDESK_EVIDENCE_LIMIT", "6")))
    reuse_threshold: float = field(default_factory=lambda: float(os.getenv("RECALLDESK_REUSE_THRESHOLD", "0.45")))

    def ensure(self) -> "Config":
        if not self.meko_token:
            raise SystemExit(
                "No Meko token. Run `meko start` (open-source Meko, no account) or set "
                "MEKO_TOKEN/MEKO_URL for a cloud deployment."
            )
        self.results_dir.mkdir(parents=True, exist_ok=True)
        return self
