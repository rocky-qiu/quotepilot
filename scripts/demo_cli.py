"""One-command end-to-end demo (LangGraph orchestration, SPEC v2).

    python scripts/demo_cli.py
    python scripts/demo_cli.py --approve 63.50 --comment "Adjusted after benchmark review"
    python scripts/demo_cli.py --mode live

The facade auto-resolves extraction conflicts (path-A suggestion) and policy
questions (confirm), then STOPS at engineer approval - the same run can be
approved interactively in the web UI via thread_id instead.

Outputs: out/<quote_id>.json and out/<quote_id>.md (customer-facing draft).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit("QuotePilot v2 requires Python >= 3.10 (LangGraph). "
             "Use start.bat - it picks a suitable interpreter automatically.")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import pipeline, store  # noqa: E402
from core.report import render_md  # noqa: E402
from core.schemas import to_dict  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--drawing")
    ap.add_argument("--rfq")
    ap.add_argument("--approve", type=float, help="engineer-adjusted unit price")
    ap.add_argument("--comment", default="Approved in HITL review panel")
    ap.add_argument("--mode", choices=("auto", "mock", "live"), default="auto",
                    help="LLM mode: auto=.env, mock=offline, live=real endpoint")
    args = ap.parse_args()

    seen = []

    def on_event(ev):
        seen.append(ev)
        print(f"[{ev.stage:>15}] {ev.status:<8} {ev.message}", flush=True)

    print("QuotePilot - AI RFQ-to-Quote Pipeline for PrecisionMotion GmbH (LangGraph)")
    print("-" * 72)
    draft = pipeline.run(args.drawing, args.rfq, on_event=on_event, mode=args.mode)
    data = to_dict(draft)
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    (out / f"{draft.quote_id}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"{draft.quote_id}.md").write_text(render_md(data), encoding="utf-8")
    print("-" * 72)
    used_mode = next((e.payload.get("llm_mode") for e in seen
                      if e.stage == "parse" and e.status == "done"), args.mode)
    print(f"Mode: {used_mode} | Draft: {draft.quote_id} | unit price {draft.unit_price_eur:.2f} EUR/pc "
          f"| total {draft.total_eur:,.2f} EUR")
    print(f"Files: out/{draft.quote_id}.json, out/{draft.quote_id}.md")

    if args.approve:
        res = store.approve(draft.quote_id, args.comment, args.approve,
                            draft.part_number, draft.part_name)
        print(f"HITL approved -> {res['status']} @ {res['unit_price_eur']:.2f} EUR/pc "
              f"| correction written back to knowledge base")


if __name__ == "__main__":
    main()
