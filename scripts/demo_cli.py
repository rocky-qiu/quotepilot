"""One-command end-to-end demo. Zero dependencies required.

    python scripts/demo_cli.py
    python scripts/demo_cli.py --approve 63.50 "Adjusted after benchmark review"

Outputs: out/<quote_id>.json and out/<quote_id>.md (customer-facing draft).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import pipeline, store  # noqa: E402
from core.schemas import to_dict  # noqa: E402


def render_md(d: dict) -> str:
    lines = [
        f"# Quotation Draft {d['quote_id']}",
        "",
        f"- Customer: {d['customer']}",
        f"- Part: {d['part_number']} / {d['part_name']}",
        f"- Quantity: {d['quantity']} pcs",
        f"- Status: **{d['status']}** (AI draft - engineer approval required)",
        "",
        "## Drawing review",
        f"- Material: {d['review']['material']}",
        f"- Features: {', '.join(d['review']['features'])}",
        f"- Warnings: {'; '.join(d['review']['warnings']) or 'none'}",
        "",
        "## BOM",
        "| # | Part | Material | Qty | Unit weight (kg) |",
        "|---|------|----------|-----|------------------|",
    ]
    for it in d["bom"]["items"]:
        lines.append(f"| {it['item_no']} | {it['part_number']} {it['description']} | "
                     f"{it['material']} | {it['quantity']} | {it['unit_weight_kg']} |")
    lines += ["", "## Historical benchmarks (retrieved)",
              "| Quote | Part | Unit price (EUR) | Similarity |",
              "|---|---|---|---|"]
    for b in d["benchmarks"]:
        lines.append(f"| {b['quote_id']} | {b['part_number']} | {b['unit_price_eur']:.2f} | {b['similarity']} |")
    lines += ["", "## Cost breakdown (rule engine, auditable)",
              "| Line | Amount (EUR) | Formula |", "|---|---|---|"]
    for c in d["cost_lines"]:
        lines.append(f"| {c['name']} | {c['amount_eur']:.2f} | {c['formula']} |")
    lines += ["", f"**Total: {d['total_eur']:,.2f} EUR | Unit price: "
              f"{d['unit_price_eur']:.2f} EUR/pc**", "", "## Assumptions"]
    lines += [f"- {a}" for a in d["assumptions"]]
    lines += ["", "> AI-generated DRAFT. Engineer review and approval required before sending."]
    return "\n".join(lines)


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

    print("QuotePilot - AI RFQ-to-Quote Pipeline for PrecisionMotion GmbH")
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
