"""Customer-facing draft rendering (moved from scripts/demo_cli.py in v2).

The graph's export node and the CLI share this renderer so a quote looks
identical no matter which entry point produced it.
"""
from __future__ import annotations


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
              f"{d['unit_price_eur']:.2f} EUR/pc**"]
    if d.get("findings"):
        lines += ["", "## Review findings (rule engine)",
                  "| Rule | Layer | Verdict | Message |", "|---|---|---|---|"]
        for f in d["findings"]:
            overridden = " (overridden)" if f.get("overridden") else ""
            lines.append(f"| {f['rule_id']} | {f['layer']} | {f['verdict']}{overridden} | {f['message']} |")
    lines += ["", "## Assumptions"]
    lines += [f"- {a}" for a in d["assumptions"]]
    lines += ["", "> AI-generated DRAFT. Engineer review and approval required before sending."]
    return "\n".join(lines)
