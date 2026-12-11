"""Benchmark runner: the same tickets through both pipelines.

A "run" is one ticket handled end to end by the three-agent pipeline. Both modes
see the same 42 tickets in the same order, with the same reference model, so the
only difference is where context comes from.

    python -m recalldesk.cli benchmark --passes 3
"""
from __future__ import annotations

import json
import shutil
import time
import requests
from pathlib import Path
from typing import Any

from .agents import MekoBackend, StuffedBackend, SupportTeam
from .config import Config
from .meko import Meko, wait_until_ready
from .scoring import score_ticket


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def prepare_datapack(cfg: Config, name: str, fresh: bool = False) -> Meko:
    cfg = Config(**{**cfg.__dict__, "datapack_name": name})
    meko = Meko(cfg)
    dp = meko.ensure_datapack()
    if fresh:
        # a fresh datapack has no documents; upload the corpus once
        keys = []
        for res in meko.upload_knowledge(sorted(cfg.kb_dir.glob("*.md"))):
            k = res.get("document_key") or res.get("key")
            if k:
                keys.append(k)
        states = wait_until_ready(meko, keys)
        failed = {k: v for k, v in states.items() if v != "completed"}
        if failed:
            print("  ! documents not indexed:", failed)
        wait_for_index(meko)
    return meko


def wait_for_index(meko: Meko, timeout_s: float = 180.0, quiet: bool = False) -> bool:
    """Wait until the knowledge base actually answers, not just 'completed'.

    Meko reports `completed` when the document is registered; the hybrid index can
    need a few more seconds before a search sees the chunks. Measuring a cold run
    during that window would understate retrieval quality, so we hold until two
    different probe queries return hits.
    """
    probes = ["gateway offline telemetry certificate", "invoice proration VAT seat",
              "webhook signature secret", "dashboard slow query", "export timeout range"]
    deadline = time.time() + timeout_s
    docs: set[str] = set()
    cid = meko.ingest_conversation()
    while time.time() < deadline and len(docs) < 3:
        for q in probes:
            try:
                hits = meko.knowledge_search(q, cid, agent_id="system:ingest", limit=10)
            except Exception:
                continue
            for h in hits:
                for line in h.text.splitlines():
                    if line.startswith("Document: "):
                        docs.add(line[10:].strip())
                        break
                else:
                    docs.add(h.ref)
        if len(docs) < 3:
            time.sleep(2.0)
    if not quiet:
        print(f"  knowledge base ready ({len(docs)} documents answering)")
    return len(docs) >= 3


def _restart_local_meko(meko: Meko) -> None:
    """Restart a local Meko between passes.

    The bundled context engine is a separate process; on a small machine it can be
    killed while a long benchmark hammers it, and then every search quietly returns
    an empty result. Restarting between passes keeps every measured pass healthy -
    a cold pass and a warmed pass are both real, but a dead engine is not a data point.
    """
    if "127.0.0.1" not in meko.cfg.meko_url and "localhost" not in meko.cfg.meko_url:
        return
    import shutil
    import subprocess

    exe = shutil.which("meko") or str(Path.home() / ".local/bin/meko")
    if not Path(exe).exists():
        return
    subprocess.run([exe, "restart"], capture_output=True, text=True, timeout=120)
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            requests.get(meko.cfg.meko_url.rstrip("/") + "/api/v1/health", timeout=3)
            break
        except Exception:
            time.sleep(1.0)
    meko.mcp._session_id = None
    meko.mcp.initialize()
    _engine_ready(meko)


def _engine_ready(meko: Meko, timeout_s: float = 90.0) -> bool:
    """Wait until the context engine answers a search again (it restarts separately)."""
    deadline = time.time() + timeout_s
    cid = meko.ingest_conversation()
    while time.time() < deadline:
        try:
            if meko.knowledge_search("gateway offline certificate", cid,
                                     agent_id="system:ingest", limit=3):
                return True
        except Exception:
            pass
        time.sleep(1.5)
    return False


def run_mode(cfg: Config, mode: str, tickets: list[dict[str, Any]], gold: dict[str, Any],
             human_fixes: dict[str, Any], passes: int, datapack: str, quiet: bool = False) -> dict[str, Any]:
    human_by_ticket = {v["ticket"]: {**v, "id": k} for k, v in human_fixes.items()}
    model_cfg = cfg
    if mode == "meko":
        meko = prepare_datapack(cfg, datapack, fresh=True)
        backend = MekoBackend(meko, meko.cfg)
        started = meko.mcp.stats()["tool_calls"]
    else:
        backend = StuffedBackend(cfg.kb_dir)
        meko = None
        started = 0

    team = SupportTeam(backend, model_cfg)
    rows, scores = [], []
    t_all = time.perf_counter()
    for p in range(1, passes + 1):
        if meko is not None and p > 1:
            _restart_local_meko(meko)
        for idx, ticket in enumerate(tickets):
            if meko is not None and idx and idx % 15 == 0:
                # keep the local context engine inside its memory envelope
                _restart_local_meko(meko)
            g = gold[ticket["id"]]
            hf = human_by_ticket.get(ticket["id"])
            res = team.handle(ticket, g, hf)
            if meko is not None and res.context_items == 0:
                # A dead engine looks like "nothing stored". Restart once and redo the
                # ticket rather than record a fake empty-context run.
                _restart_local_meko(meko)
                res = team.handle(ticket, g, hf)
            s = score_ticket(res, g)
            row = res.as_row()
            row.update({"pass": p, "quality": s.total, "gold_route": g["route"],
                        "gold_cause": g["cause"], "family": ticket["family"],
                        "language": ticket["language"], "repeat_of": ticket["repeat_of"],
                        "expected_reuse": g.get("expected_reuse")})
            rows.append(row)
            scores.append(s)
            if not quiet:
                print(f"  [{mode} p{p}] {ticket['id']:<7} steps={row['steps']} "
                      f"tok={row['prompt_tokens']:>6} q={s.total:>5.0f} route={row['route']:<8} "
                      f"reuse={row['reused_from'] or '-'}")
    elapsed = time.perf_counter() - t_all

    summary = {
        "mode": mode,
        "passes": passes,
        "runs": len(rows),
        "tickets": len(tickets),
        "wall_s": round(elapsed, 2),
        "wall_s_per_run": round(elapsed / max(1, len(rows)), 3),
        "prompt_tokens_total": sum(r["prompt_tokens"] for r in rows),
        "completion_tokens_total": sum(r["completion_tokens"] for r in rows),
        "prompt_tokens_per_run": round(sum(r["prompt_tokens"] for r in rows) / max(1, len(rows)), 1),
        "steps_total": sum(r["steps"] for r in rows),
        "steps_per_run": round(sum(r["steps"] for r in rows) / max(1, len(rows)), 2),
        "quality_mean": round(sum(s.total for s in scores) / max(1, len(scores)), 1),
        "quality_min": round(min((s.total for s in scores), default=0), 1),
        "tool_calls": (meko.mcp.stats()["tool_calls"] - started) if meko else 0,
        "model": getattr(team.model, "name", "unknown"),
        "datapack": datapack if meko else None,
        "latency_ms_mean": round(sum(r["latency_ms"] for r in rows) / max(1, len(rows)), 1),
    }
    if meko:
        try:
            summary["meko_metrics"] = meko.metrics()
            summary["meko_describe"] = meko.describe()
        except Exception as exc:  # pragma: no cover
            summary["meko_metrics_error"] = str(exc)
        summary["meko_tool_stats"] = meko.mcp.stats()
    return {"summary": summary, "rows": rows, "scores": [s.as_dict() for s in scores]}


def group_stats(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        k = str(r.get(key))
        g = out.setdefault(k, {"runs": 0, "steps": 0, "prompt_tokens": 0, "quality": 0.0, "latency_ms": 0.0})
        g["runs"] += 1
        g["steps"] += r["steps"]
        g["prompt_tokens"] += r["prompt_tokens"]
        g["quality"] += r["quality"]
        g["latency_ms"] += r["latency_ms"]
    for g in out.values():
        n = g["runs"]
        for f in ("steps", "prompt_tokens", "quality", "latency_ms"):
            g[f] = round(g[f] / n, 2)
    return out


def benchmark(cfg: Config, passes: int = 3, modes: tuple[str, ...] = ("baseline", "meko"),
              datapack: str | None = None, quiet: bool = False) -> dict[str, Any]:
    tickets = load_jsonl(cfg.tickets_path)
    gold = load_json(cfg.gold_path)
    human = load_json(Path(cfg.tickets_path).parent / "human_fixes.json")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out: dict[str, Any] = {"generated_at": stamp, "passes": passes, "tickets": len(tickets), "modes": {}}

    for mode in modes:
        dp = datapack or f"recalldesk-{mode}-{stamp}"
        print(f"\n=== {mode.upper()} ({passes} passes over {len(tickets)} tickets) ===")
        res = run_mode(cfg, mode, tickets, gold, human, passes, dp, quiet=quiet)
        res["by_pass"] = group_stats(res["rows"], "pass")
        res["by_family"] = group_stats(res["rows"], "family")
        res["by_repeat"] = group_stats(
            [{**r, "kind": "repeat" if r["repeat_of"] else "first"} for r in res["rows"]], "kind")
        out["modes"][mode] = res

    if "baseline" in out["modes"] and "meko" in out["modes"]:
        b = out["modes"]["baseline"]["summary"]
        m = out["modes"]["meko"]["summary"]
        out["comparison"] = {
            "prompt_tokens_per_run": {"baseline": b["prompt_tokens_per_run"], "meko": m["prompt_tokens_per_run"],
                                      "reduction_pct": round(100 * (1 - m["prompt_tokens_per_run"] / max(1, b["prompt_tokens_per_run"])), 1)},
            "prompt_tokens_total": {"baseline": b["prompt_tokens_total"], "meko": m["prompt_tokens_total"],
                                    "ratio": round(b["prompt_tokens_total"] / max(1, m["prompt_tokens_total"]), 2)},
            "steps_per_run": {"baseline": b["steps_per_run"], "meko": m["steps_per_run"]},
            "quality_mean": {"baseline": b["quality_mean"], "meko": m["quality_mean"]},
            "wall_s_per_run": {"baseline": b["wall_s_per_run"], "meko": m["wall_s_per_run"]},
        }

    cfg.results_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.results_dir / f"benchmark-{stamp}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (cfg.results_dir / "latest.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nsaved {path}")
    return out
