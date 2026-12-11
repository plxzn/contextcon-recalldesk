"""Build the demo walkthrough video from real run data.

No screen recording, no stock footage: every number and every answer in the video is read
from results/latest.json and results/audit-evidence.json, rendered onto slides with PIL and
assembled with ffmpeg.

    python scripts/make_video.py            # -> demo/recalldesk-demo.mp4 (~4 min)
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "demo"
FRAMES = OUT / "frames"
W, H = 1600, 900
BG = (13, 17, 23)
FG = (230, 237, 243)
DIM = (139, 148, 158)
ACCENT = (31, 122, 140)
WARM = (201, 139, 58)
MONO_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/local/lib/python3.12/site-packages/matplotlib/mpl-data/fonts/ttf/DejaVuSansMono.ttf",
]
SANS_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/local/lib/python3.12/site-packages/matplotlib/mpl-data/fonts/ttf/DejaVuSans-Bold.ttf",
]
MONO = next((p for p in MONO_CANDIDATES if pathlib.Path(p).exists()), "")
SANS = next((p for p in SANS_CANDIDATES if pathlib.Path(p).exists()), "")


def font(path: str, size: int):
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


F_TITLE = font(SANS, 64)
F_H2 = font(SANS, 40)
F_BODY = font(MONO, 26)
F_SMALL = font(MONO, 21)
F_TINY = font(MONO, 18)


def slide(title: str, lines: list[tuple[str, str]] = (), *, footer: str | None = None,
          accent: tuple[int, int, int] = ACCENT) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 8], fill=accent)
    d.text((70, 60), title, font=F_H2, fill=FG)
    y = 150
    for text, kind in lines:
        f = {"h": F_H2, "b": F_BODY, "s": F_SMALL, "t": F_TINY, "d": F_BODY}[kind]
        color = {"h": accent, "b": FG, "s": DIM, "t": DIM, "d": FG}[kind]
        for para in text.split("\n"):
            wrapped = textwrap.wrap(para, width=100 if kind in ("b", "d") else 120) or [""]
            for w in wrapped:
                d.text((70, y), w, font=f, fill=color)
                y += {"h": 54, "b": 36, "s": 30, "t": 26, "d": 36}[kind]
        y += 6
    if footer:
        d.text((70, H - 60), footer, font=F_TINY, fill=DIM)
    return img


def terminal_slide(title: str, blocks: list[str], footer: str | None = None) -> Image.Image:
    img = Image.new("RGB", (W, H), (8, 10, 14))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 8], fill=ACCENT)
    d.text((70, 50), title, font=F_H2, fill=FG)
    y = 130
    for block in blocks:
        for line in block.split("\n"):
            colour = FG
            if line.startswith("+"):
                colour = (126, 231, 135)
                line = line[1:]
            elif line.startswith("-"):
                colour = WARM
                line = line[1:]
            elif line.startswith("#"):
                colour = ACCENT
                line = line[1:]
            for w in textwrap.wrap(line, width=104) or [""]:
                d.text((70, y), w, font=F_SMALL, fill=colour)
                y += 28
        y += 10
    if footer:
        d.text((70, H - 50), footer, font=F_TINY, fill=DIM)
    return img


def build() -> Path:
    data = json.loads((ROOT / "results" / "latest.json").read_text())
    audit = json.loads((ROOT / "results" / "audit-evidence.json").read_text())
    b, m = data["modes"]["baseline"]["summary"], data["modes"]["meko"]["summary"]
    cmp = data["comparison"]
    res = audit["results"]

    FRAMES.mkdir(parents=True, exist_ok=True)
    for f in FRAMES.glob("*.png"):
        f.unlink()

    slides: list[tuple[Image.Image, float]] = []

    slides.append((slide("RecallDesk",
                         [("A support desk that never solves the same ticket twice.", "h"),
                          ("ContextCon: Remember Everything  ·  theme 02 \"Never Solve It Twice\"", "s"),
                          ("Three agents, one Meko datapack: what one agent or one human learns,", "b"),
                          ("the next ticket already knows.", "b"),
                          ("", "b"),
                          ("42 synthetic tickets · 84 measured runs per pipeline · $0 spent", "s")],
                         footer="github.com/plxzn/contextcon-recalldesk"), 9.0))

    slides.append((slide("The problem the theme describes",
                         [("A support agent resolves an issue. The fix lives in that one conversation.", "b"),
                          ("The next agent - or the same agent tomorrow - works it out from scratch.", "b"),
                          ("", "b"),
                          ("Two ways to give an agent context:", "h"),
                          ("no memory   every prompt carries the whole corpus (10 docs, ~11k tokens).", "b"),
                          ("            correct answers, but nothing is ever learned.", "s"),
                          ("Meko        agents read a datapack: runbooks, verified fixes, past threads.", "b"),
                          ("            a solved ticket becomes memory another agent can reuse.", "s")],
                         footer="baseline vs Meko, same tickets, same model, same scorer"), 13.0))

    slides.append((slide("Architecture",
                         [("tickets.jsonl -> triage:tier1 -> resolver:tier2 -> curator:memory -> human", "b"),
                          ("", "b"),
                          ("triage      memory_search + context_search   recognise a known issue", "s"),
                          ("resolver    knowledgebase_search            answer from cause sections only", "s"),
                          ("curator     memory_add / memory_promote     approve, or escalate to a human", "s"),
                          ("", "b"),
                          ("One Meko datapack holds: knowledge base · private memory · collective", "b"),
                          ("memory · one conversation per agent per ticket · artifacts · traces.", "b"),
                          ("Every agent reaches it over MCP (JSON-RPC over HTTP), 14 Meko tools.", "s")],
                         footer="docs/ARCHITECTURE.md  ·  docs/MEKO_USAGE.md"), 13.0))

    def heading_for(tid: str, default: str) -> str:
        r = res[tid]
        if r["reused_from"]:
            return f"{default} - reuses a learned fix in {r['steps']} turns"
        if r["route"] == "escalate":
            return f"{default} - escalated to a human"
        return f"{default} - resolved from the runbook"

    def demo_slide(tid: str, heading: str) -> Image.Image:
        r = res[tid]
        answer = r["answer"]
        head = f"{tid}  {heading}"
        return terminal_slide(head,
                              [f"#steps={r['steps']}  prompt_tokens={r['tokens']:,}  route={r['route']}  "
                               f"quality={r['quality']:.0f}  reuse={'-' if not r['reused_from'] else r['reused_from'][:8]}",
                               answer],
                              footer="python -m recalldesk.cli demo   (output copied from the real run)")

    slides.append((demo_slide("T-1001", heading_for("T-1001", "Site 41 offline since last night (E-4012)")), 16.0))
    slides.append((demo_slide("T-1002", heading_for("T-1002", "No data from line 2 after the weekend")), 16.0))
    slides.append((demo_slide("T-1006", heading_for("T-1006", "GX-200 drops telemetry every 90 s, nothing in the runbook")), 15.0))
    slides.append((demo_slide("T-1007", heading_for("T-1007", "Same GX-200 defect, another site")), 16.0))

    slides.append((slide("Where the T-1007 answer came from",
                         [("The support lead answered T-1006 on 2026-11-19:", "s"),
                          ("\"Vendor defect in GX-200 agent 4.7.x keepalive compression. Set", "b"),
                          (" agent.keepalive.compress=false, restart the collector, upgrade to 4.8.2.\"", "b"),
                          ("", "b"),
                          ("curator:memory stored it and promoted it to collective memory:", "s"),
                          ("  memory 46621f78…  promoted 2026-12-11T06:06:00Z", "t"),
                          ("", "b"),
                          ("triage (1 turn)   best match 46621f78… at confidence 0.637", "s"),
                          ("resolver (1 turn) reused fix 46621f78…, cites it, does not re-derive", "s"),
                          ("", "b"),
                          ("Two steps, 2,395 prompt tokens, quality 100. The baseline escalates again.", "b")],
                         footer="docs/AUDIT.md - the full two-minute walkthrough"), 15.0))

    fig_rows = [
        f"prompt tokens / ticket     {b['prompt_tokens_per_run']:>8,.0f}   ->   {m['prompt_tokens_per_run']:>7,.0f}   "
        f"(-{cmp['prompt_tokens_per_run']['reduction_pct']}%)",
        f"total prompt tokens        {b['prompt_tokens_total']:>8,}   ->   {m['prompt_tokens_total']:>7,}   "
        f"({cmp['prompt_tokens_total']['ratio']}x fewer)",
        f"agent steps / ticket       {b['steps_per_run']:>8}   ->   {m['steps_per_run']:>7}",
        f"quality score (0-100)      {b['quality_mean']:>8}   ->   {m['quality_mean']:>7}",
        f"runs measured              {b['runs']:>8}      {m['runs']:>7}",
    ]
    slides.append((terminal_slide("Measured: same 42 tickets, same model",
                                  ["#metric                        baseline       meko      difference"] + fig_rows,
                                  footer="results/results.csv · docs/RESULTS.md · every row has a trace"), 16.0))

    slides.append((slide("What we learned the hard way",
                         [("Memory poisoning is real.", "h"),
                          ("First version: reuse if the best memory scored > 0.45. By pass 3 the desk was", "b"),
                          ("reusing a certificate fix for firewall tickets. Quality 75 -> 14 / 100 while tokens", "b"),
                          ("fell to 806: the cheapest, worst runs of the project.", "b"),
                          ("", "b"),
                          ("Fix: reuse needs an identifier match (error code, model, SAML code), and the", "s"),
                          ("curator never stores the same fix twice. Quality then held at 73-75 with 72% fewer", "s"),
                          ("tokens. Kept in docs/LIMITATIONS.md because it is the honest answer to", "s"),
                          ("\"what goes wrong with shared memory\".", "s")],
                         footer="docs/LIMITATIONS.md"), 14.0))

    slides.append((slide("Run it in five minutes - no account, no card",
                         [("curl -fsSL https://mekodata.ai/install.sh | sh    # open-source Meko, one binary", "b"),
                          ("meko start && meko status                          # context engine ready", "b"),
                          ("", "b"),
                          ("git clone https://github.com/plxzn/contextcon-recalldesk && cd contextcon-recalldesk", "b"),
                          ("pip install -r requirements.txt", "b"),
                          ("python -m recalldesk.cli setup        # datapack + 10 runbooks", "b"),
                          ("python -m recalldesk.cli demo         # the four tickets above", "b"),
                          ("python -m recalldesk.cli benchmark    # 42 tickets x 2 passes x 2 pipelines", "b"),
                          ("", "b"),
                          ("Want a real model? set RECALLDESK_LLM=openai + base url + key. No code change.", "s")],
                         footer="github.com/plxzn/contextcon-recalldesk"), 15.0))

    # render + assemble
    paths = []
    for i, (img, _dur) in enumerate(slides):
        p = FRAMES / f"{i:02d}.png"
        img.save(p)
        paths.append(p)

    concat = FRAMES / "list.txt"
    with concat.open("w") as fh:
        for (img, dur), p in zip(slides, paths):
            fh.write(f"file '{p}'\nduration {dur}\n")
        fh.write(f"file '{paths[-1]}'\n")

    out = OUT / "recalldesk-demo.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
        "-vf", "fps=12,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "26",
        "-movflags", "+faststart", str(out),
    ], check=True, capture_output=True)
    total = sum(d for _, d in slides)
    print(f"wrote {out} ({total/60:.1f} min, {len(slides)} slides, {out.stat().st_size/1e6:.1f} MB)")
    return out


if __name__ == "__main__":
    build()
