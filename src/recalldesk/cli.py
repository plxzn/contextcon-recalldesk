"""Command line for RecallDesk.

    python -m recalldesk.cli setup        # datapack + knowledge base ingest
    python -m recalldesk.cli status       # what Meko holds right now
    python -m recalldesk.cli demo         # live walkthrough on a few tickets
    python -m recalldesk.cli benchmark    # both pipelines, writes results/latest.json
    python -m recalldesk.cli report       # tables + figures from the last benchmark
    python -m recalldesk.cli review T-1006 --approve   # human-in-the-loop approval
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .benchmark import benchmark, load_json, load_jsonl, prepare_datapack
from .config import Config


def cmd_setup(cfg: Config, args) -> None:
    meko = prepare_datapack(cfg, args.datapack or cfg.datapack_name, fresh=True)
    print(json.dumps({"datapack_id": meko.ensure_datapack(), "uri": cfg.meko_url}, indent=1))
    print(json.dumps(meko.describe(), ensure_ascii=False, indent=1)[:1500])


def cmd_status(cfg: Config, args) -> None:
    from .meko import Meko

    meko = Meko(cfg)
    print(json.dumps({"datapack": meko.ensure_datapack()}, indent=1))
    print(json.dumps(meko.describe(), ensure_ascii=False, indent=1))
    print(json.dumps(meko.metrics(days=0), ensure_ascii=False, indent=1))


def cmd_demo(cfg: Config, args) -> None:
    from .agents import MekoBackend, SupportTeam
    from .scoring import score_ticket

    tickets = load_jsonl(cfg.tickets_path)
    gold = load_json(cfg.gold_path)
    human = {v["ticket"]: v for v in load_json(Path(cfg.tickets_path).parent / "human_fixes.json").values()}
    picks = args.tickets.split(",") if args.tickets else ["T-1001", "T-1002", "T-1006", "T-1007"]
    datapack = args.datapack or f"recalldesk-demo-{__import__('time').strftime('%Y%m%d-%H%M%S')}"
    meko = prepare_datapack(cfg, datapack, fresh=True)
    team = SupportTeam(MekoBackend(meko, meko.cfg), meko.cfg)
    for tid in picks:
        ticket = next(t for t in tickets if t["id"] == tid)
        res = team.handle(ticket, gold[tid], human.get(tid))
        sc = score_ticket(res, gold[tid])
        print("\n" + "=" * 78)
        print(f"{ticket['id']}  [{ticket['family']}]  {ticket['subject']}")
        print("-" * 78)
        print(res.answer)
        print("-" * 78)
        print(f"steps={len(res.steps)}  prompt_tokens={res.prompt_tokens}  route={res.route}  "
              f"reused_from={res.reused_from}  quality={sc.total:.0f}  memory={res.memory_id}")
        if res.mcp_token_savings:
            print("meko token_savings:", json.dumps(res.mcp_token_savings, ensure_ascii=False))


def cmd_benchmark(cfg: Config, args) -> None:
    benchmark(cfg, passes=args.passes, modes=tuple(args.modes.split(",")),
              datapack=args.datapack, quiet=args.quiet)


def cmd_report(cfg: Config, args) -> None:
    from .report import build_report

    build_report(cfg, Path(args.input) if args.input else cfg.results_dir / "latest.json")


def cmd_review(cfg: Config, args) -> None:
    """Human-in-the-loop: promote (or drop) a fix the agents proposed."""
    from .meko import Meko

    meko = Meko(cfg)
    hits = meko.memory_search(args.memory_query or args.ticket, meko.ingest_conversation(),
                              agent_id="curator:memory", limit=10)
    if not hits:
        print("no memory matched; nothing to review")
        return
    hit = hits[0]
    print(f"ticket: {args.ticket}\nmemory id: {hit.ref}\nscore: {hit.score:.2f}\n---\n{hit.text}\n---")
    if args.approve:
        # a promotion needs a stored chat from the promoting agent
        cid = meko.conversation(f"review-{args.ticket}", f"Human review {args.ticket}",
                                {"ticket": args.ticket}, agent_id="curator:memory")
        print(json.dumps(meko.promote([hit.ref], cid), ensure_ascii=False))
        print("promoted to collective memory")
    elif args.reject:
        print("kept private (no promotion)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="recalldesk")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("setup"); p.add_argument("--datapack")
    p.set_defaults(fn=cmd_setup)

    p = sub.add_parser("status"); p.set_defaults(fn=cmd_status)

    p = sub.add_parser("demo"); p.add_argument("--tickets"); p.add_argument("--datapack")
    p.set_defaults(fn=cmd_demo)

    p = sub.add_parser("benchmark")
    p.add_argument("--passes", type=int, default=3)
    p.add_argument("--modes", default="baseline,meko")
    p.add_argument("--datapack")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(fn=cmd_benchmark)

    p = sub.add_parser("report"); p.add_argument("--input"); p.set_defaults(fn=cmd_report)

    p = sub.add_parser("review")
    p.add_argument("ticket")
    p.add_argument("--memory-query")
    p.add_argument("--approve", action="store_true")
    p.add_argument("--reject", action="store_true")
    p.set_defaults(fn=cmd_review)

    args = parser.parse_args(argv)
    cfg = Config().ensure()
    args.fn(cfg, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
