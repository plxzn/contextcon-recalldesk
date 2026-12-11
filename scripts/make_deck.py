"""Build the project presentation (PDF) from the same slides as the demo video.

    python scripts/make_deck.py     -> presentation/recalldesk-deck.pdf
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("mkv", ROOT / "scripts" / "make_video.py")
mkv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mkv)  # noqa: E402


def build_deck() -> Path:
    data = mkv.json.loads((ROOT / "results" / "latest.json").read_text())
    audit = mkv.json.loads((ROOT / "results" / "audit-evidence.json").read_text())
    b, m = data["modes"]["baseline"]["summary"], data["modes"]["meko"]["summary"]
    cmp = data["comparison"]
    res = audit["results"]

    pages: list[Image.Image] = []
    pages.append(mkv.slide("RecallDesk - never solve the same ticket twice",
                           [("ContextCon: Remember Everything (YugabyteDB / Meko)", "h"),
                            ("Theme 02 - Agentic support: \"If one agent fixed it yesterday,", "b"),
                            ("every agent knows it today.\"", "b"),
                            ("", "b"),
                            ("Three support agents share one Meko datapack: a solved ticket becomes", "b"),
                            ("memory, a human's answer becomes collective memory, and the next", "b"),
                            ("ticket of that class is answered in two turns.", "b"),
                            ("", "b"),
                            ("42 synthetic tickets - 84 measured runs per pipeline - $0 spent - open source", "s")],
                           footer="github.com/plxzn/contextcon-recalldesk"))
    pages.append(mkv.slide("Problem",
                           [("Support teams re-solve the same problem every day.", "h"),
                            ("An agent resolves an issue; the fix lives in that one conversation. The next", "b"),
                            ("agent, or the same agent in a new session, works it out from scratch: time, tokens,", "b"),
                            ("customer patience, and answers that do not match.", "b"),
                            ("", "b"),
                            ("Two ways to give an agent context", "h"),
                            ("stuff the corpus    every prompt carries 10 documents (~11k tokens), no memory", "b"),
                            ("Meko               retrieval over memory + knowledge + past conversations", "b")]))
    pages.append(mkv.slide("What we built",
                           [("triage:tier1 -> resolver:tier2 -> curator:memory -> human (POL-01)", "h"),
                            ("triage      memory_search first, then context_search across all sources", "b"),
                            ("resolver    knowledgebase_search; answers only from cause sections, always cited", "b"),
                            ("curator     approve into memory, or escalate; a human's fix is promoted at once", "b"),
                            ("", "b"),
                            ("One Meko datapack per run:", "s"),
                            ("knowledge base (10 runbooks/policies) - private memory - collective memory", "b"),
                            ("one conversation per agent per ticket - artifacts - decision traces", "b"),
                            ("", "b"),
                            ("MCP over HTTP, 14 of Meko's 40 tools; local open-source Meko or Meko Cloud", "s")],
                           footer="docs/ARCHITECTURE.md - docs/MEKO_USAGE.md"))
    pages.append(mkv.terminal_slide(
        "Demo - a human's fix comes back as a two-turn resolution",
        [f"T-1001  {res['T-1001']['steps']} steps, {res['T-1001']['tokens']:,} tok, q={res['T-1001']['quality']:.0f}  "
         f"-> {'escalated' if res['T-1001']['route']=='escalate' else 'resolved from runbook'}",
         f"T-1002  {res['T-1002']['steps']} steps, {res['T-1002']['tokens']:,} tok, q={res['T-1002']['quality']:.0f}  -> resolved from the runbook",
         f"T-1006  {res['T-1006']['steps']} steps, {res['T-1006']['tokens']:,} tok, q={res['T-1006']['quality']:.0f}  -> escalated; lead answers (GX-200 defect)",
         f"T-1007  {res['T-1007']['steps']} steps, {res['T-1007']['tokens']:,} tok, q={res['T-1007']['quality']:.0f}  -> reuses the human's fix, cites it",
         "",
         "#T-1007 answer (verbatim, from the real run):",
         res["T-1007"]["answer"]],
        footer="docs/AUDIT.md - two-minute walkthrough of this decision"))
    pages.append(mkv.terminal_slide(
        "Results - same 42 tickets, same model",
        [f"#metric                     baseline        meko       difference",
         f"prompt tokens / ticket      {b['prompt_tokens_per_run']:>8,.0f}   {m['prompt_tokens_per_run']:>8,.0f}   -{cmp['prompt_tokens_per_run']['reduction_pct']}%",
         f"total prompt tokens         {b['prompt_tokens_total']:>8,}   {m['prompt_tokens_total']:>8,}   {cmp['prompt_tokens_total']['ratio']}x fewer",
         f"steps / ticket              {b['steps_per_run']:>8}   {m['steps_per_run']:>8}",
         f"quality (0-100)             {b['quality_mean']:>8}   {m['quality_mean']:>8}",
         f"runs                        {b['runs']:>8}   {m['runs']:>8}",
         "",
         "#Meko's own accounting (datapack_metrics): 94% saved against sending the whole datapack"],
        footer="docs/RESULTS.md - results/results.csv - results/traces/"))
    pages.append(mkv.slide("What we learned (and kept in the repo)",
                           [("Memory poisoning is real.", "h"),
                            ("A score-only reuse rule made later passes worse: quality 75 -> 14/100 while", "b"),
                            ("tokens fell to 806. Reuse now needs an identifier match, and the curator never", "b"),
                            ("stores the same fix twice; quality then held at 73-75 with 71% fewer tokens.", "b"),
                            ("", "b"),
                            ("Korean tickets retrieve worse (no lexical overlap with English runbooks),", "s"),
                            ("except where they share an error code - the argument for storing codes.", "s"),
                            ("The reference model is a keyword-grounder; a real LLM is one env var away,", "s"),
                            ("and we publish only what we measured.", "s")],
                           footer="docs/LIMITATIONS.md"))
    pages.append(mkv.slide("Run it - 5 minutes, no account, no card",
                           [("curl -fsSL https://mekodata.ai/install.sh | sh   # open-source Meko", "b"),
                            ("meko start && meko status", "b"),
                            ("git clone https://github.com/plxzn/contextcon-recalldesk && cd contextcon-recalldesk", "b"),
                            ("pip install -r requirements.txt", "b"),
                            ("python -m recalldesk.cli setup        # datapack + knowledge base", "b"),
                            ("python -m recalldesk.cli demo         # the four tickets", "b"),
                            ("python -m recalldesk.cli benchmark    # the measurement", "b"),
                            ("", "b"),
                            ("Meko Cloud instead: export MEKO_URL=https://mcp.mekodata.ai MEKO_TOKEN=mko_tkn_…", "s"),
                            ("Real model instead: export RECALLDESK_LLM=openai RECALLDESK_LLM_BASE_URL=… ", "s")],
                           footer="MIT licensed - synthetic data only"))

    out = ROOT / "presentation"
    out.mkdir(exist_ok=True)
    pdf = out / "recalldesk-deck.pdf"
    pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=110.0)
    print(f"wrote {pdf} ({len(pages)} pages)")
    return pdf


if __name__ == "__main__":
    build_deck()
