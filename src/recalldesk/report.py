"""Turn the last benchmark run into the numbers we publish.

    python -m recalldesk.cli report
Writes results/results.csv, results/traces/<ticket>.json, docs/RESULTS.md and
docs/figures/*.png
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

from .config import Config

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
FIGS = DOCS / "figures"


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


def build_report(cfg: Config, input_path: Path) -> dict[str, Any]:
    data = json.loads(Path(input_path).read_text(encoding="utf-8"))
    DOCS.mkdir(parents=True, exist_ok=True)
    FIGS.mkdir(parents=True, exist_ok=True)
    traces_dir = cfg.results_dir / "traces"
    traces_dir.mkdir(parents=True, exist_ok=True)

    modes = data["modes"]
    b, m = modes.get("baseline"), modes.get("meko")

    # ---- per-run CSV -------------------------------------------------------
    csv_path = cfg.results_dir / "results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        fields = ["mode", "pass", "ticket_id", "family", "language", "steps", "prompt_tokens",
                  "completion_tokens", "quality", "route", "gold_route", "reused_from", "latency_ms"]
        w.writerow(fields)
        for mode, res in modes.items():
            for r in res["rows"]:
                w.writerow([mode] + [r.get(k) for k in fields[1:]])

    # ---- traces -----------------------------------------------------------
    for mode, res in modes.items():
        for r in res["rows"]:
            if r["pass"] != res["rows"][0]["pass"] and r["pass"] != 1:
                continue
            (traces_dir / f"{mode}-{r['ticket_id']}.json").write_text(
                json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")

    # ---- figures ----------------------------------------------------------
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:  # pragma: no cover
        plt = None

    if plt is not None and b and m:
        fig, ax = plt.subplots(figsize=(6, 3.4))
        names = ["No memory\n(context stuffing)", "Meko\n(shared context)"]
        vals = [b["summary"]["prompt_tokens_per_run"], m["summary"]["prompt_tokens_per_run"]]
        bars = ax.bar(names, vals, color=["#8a8f98", "#1f7a8c"])
        ax.set_ylabel("Prompt tokens per ticket")
        ax.set_title("Context sent to the model, per ticket")
        for bar, v in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width() / 2, v * 1.01, f"{v:,.0f}", ha="center", fontsize=10)
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        fig.savefig(FIGS / "tokens-per-ticket.png", dpi=160)
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(6, 3.4))
        ax.bar(names, [b["summary"]["quality_mean"], m["summary"]["quality_mean"]],
               color=["#8a8f98", "#1f7a8c"])
        ax.set_ylim(0, 100)
        ax.set_ylabel("Quality score (0-100)")
        ax.set_title("Resolution quality on the same 42 tickets")
        for i, v in enumerate([b["summary"]["quality_mean"], m["summary"]["quality_mean"]]):
            ax.text(i, v + 1.5, f"{v:.1f}", ha="center", fontsize=10)
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        fig.savefig(FIGS / "quality.png", dpi=160)
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(6, 3.4))
        by = m["by_repeat"]
        labels = ["first time", "repeat"]
        keys = ["first", "repeat"]
        toks = [by[k]["prompt_tokens"] for k in keys]
        steps = [by[k]["steps"] for k in keys]
        ax.bar(labels, toks, color=["#c98b3a", "#1f7a8c"])
        ax.set_ylabel("Prompt tokens per ticket")
        ax.set_title("First-time vs repeat, with Meko")
        for i, (v, s) in enumerate(zip(toks, steps)):
            ax.text(i, v * 1.01, f"{v:,.0f} tok · {s:.2f} steps", ha="center", fontsize=9)
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        fig.savefig(FIGS / "first-vs-repeat.png", dpi=160)
        plt.close(fig)

    # ---- RESULTS.md -------------------------------------------------------
    lines: list[str] = []
    lines.append("# Results\n")
    lines.append(f"Generated from `{Path(input_path).name}` on {data['generated_at']} "
                 f"({data['passes']} passes × {data['tickets']} tickets per mode).\n")
    if b and m:
        bs, ms = b["summary"], m["summary"]
        c = data["comparison"]
        lines.append("## Headline\n")
        lines.append(_table(
            ["Metric", "No memory (baseline)", "Meko", "Difference"],
            [
                ["Prompt tokens per ticket", f"{bs['prompt_tokens_per_run']:,.0f}",
                 f"{ms['prompt_tokens_per_run']:,.0f}", f"-{c['prompt_tokens_per_run']['reduction_pct']}%"],
                ["Total prompt tokens", f"{bs['prompt_tokens_total']:,}",
                 f"{ms['prompt_tokens_total']:,}", f"{c['prompt_tokens_total']['ratio']}× fewer"],
                ["Agent steps per ticket", f"{bs['steps_per_run']}", f"{ms['steps_per_run']}",
                 f"-{round(100*(1-ms['steps_per_run']/bs['steps_per_run']),1)}%"],
                ["Quality score (0-100)", f"{bs['quality_mean']}", f"{ms['quality_mean']}",
                 f"+{round(ms['quality_mean']-bs['quality_mean'],1)}"],
                ["Runs measured", f"{bs['runs']}", f"{ms['runs']}", ""],
            ]))
        lines.append("")
        lines.append("## First time vs repeat (Meko)\n")
        rows = []
        for k, label in (("first", "First time (no verified fix yet)"), ("repeat", "Repeat (fix already in memory)")):
            g = m["by_repeat"].get(k)
            if not g:
                continue
            rows.append([label, f"{g['runs']:.0f}", f"{g['steps']:.2f}",
                         f"{g['prompt_tokens']:,.0f}", f"{g['quality']:.1f}"])
        lines.append(_table(["Ticket class", "Runs", "Steps", "Prompt tokens", "Quality"], rows))
        lines.append("")
        lines.append("## Per family\n")
        rows = []
        for fam in sorted(m["by_family"]):
            gm, gb = m["by_family"][fam], b["by_family"].get(fam, {})
            rows.append([fam, f"{gb.get('prompt_tokens',0):,.0f}", f"{gm.get('prompt_tokens',0):,.0f}",
                         f"{gb.get('quality',0):.0f}", f"{gm.get('quality',0):.0f}", f"{gm.get('steps',0):.2f}"])
        lines.append(_table(["Family", "Baseline tokens", "Meko tokens", "Baseline quality",
                             "Meko quality", "Meko steps"], rows))
        lines.append("")
        lines.append("## Per pass (does it get better as memory fills?)\n")
        rows = []
        for p in sorted(m["by_pass"]):
            rows.append([f"pass {p}", f"{m['by_pass'][p]['prompt_tokens']:,.0f}",
                         f"{m['by_pass'][p]['steps']:.2f}", f"{m['by_pass'][p]['quality']:.1f}"])
        lines.append(_table(["Pass", "Prompt tokens", "Steps", "Quality"], rows))
        lines.append("")
        lines.append("## What the datapack holds after the run\n")
        desc = ms.get("meko_describe", {})
        met = ms.get("meko_metrics", {})
        keys = ["knowledge_count", "knowledge_base_file_count", "memory_count",
                "collective_memory_count", "conversation_count"]
        rows = [[k, desc.get(k)] for k in keys if k in desc]
        if rows:
            lines.append(_table(["Field", "Value"], rows))
            lines.append("")
        if met:
            ce = met.get("context_efficiency", {})
            lines.append(f"Meko's own accounting: {met.get('searches')} searches, "
                         f"{ce.get('tokens_sent', 0):,} tokens sent, {ce.get('saved_pct', 0)}% saved "
                         f"against sending the whole datapack.\n")
        lines.append("Figures: `figures/tokens-per-ticket.png`, `figures/quality.png`, "
                     "`figures/first-vs-repeat.png`. Per-run rows: `results/results.csv`. "
                     "Per-ticket traces: `results/traces/`.\n")
    (DOCS / "RESULTS.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {DOCS/'RESULTS.md'}, {csv_path}, traces ({len(list(traces_dir.glob('*.json')))})")
    return data


def summarize_modes(data: dict[str, Any]) -> dict[str, Any]:
    return {mode: res["summary"] for mode, res in data["modes"].items()}
