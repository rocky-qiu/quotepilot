"""Quoting-domain rule catalog (SPEC v2 §6).

HARD  (no override, blocks release): identity mismatch, unknown material,
      missing quantity / critical geometry, cost-engine error (injected by
      the costing node, not registered here).
POLICY (confirmable, rides as warning): target below cost, margin floor,
      no benchmark, tight lead time, manual edit (appended at HITL3).
"""
from __future__ import annotations

import csv
import re

from core.review.registry import RuleContext, hard_rule, policy_rule
from core.costing import PRICE_CSV  # single source of the price table
from core.materials import material_matches

MARGIN_FLOOR = 0.10
TIGHT_LEAD_WEEKS = 4


def _known_materials() -> list[str]:
    with PRICE_CSV.open(encoding="utf-8-sig") as f:
        return [row["material"] for row in csv.DictReader(f)]


# --------------------------------------------------------------------- HARD
@hard_rule("PART_NUMBER_MISMATCH",
           policy_ref="ENG-ID-01",
           remediation="Confirm the identical part number on drawing and RFQ (HITL1).")
def _part_number_mismatch(ctx: RuleContext):
    a = (ctx.doc_part_numbers.get("drawing") or "").strip().upper()
    b = (ctx.doc_part_numbers.get("rfq") or "").strip().upper()
    if a and b and a != b:
        return {"verdict": "FAIL",
                "message": f"Drawing part number {a} != RFQ part number {b}",
                "evidence": {"drawing": a, "rfq": b},
                "input_refs": ["drawing", "rfq"]}
    return None


@hard_rule("MATERIAL_UNKNOWN",
           policy_ref="ENG-MAT-01",
           remediation="Add the material to data/material_prices.csv before quoting.")
def _material_unknown(ctx: RuleContext):
    mat = (ctx.review.material or "").strip()
    if not mat:
        return {"verdict": "FAIL", "message": "No material extracted from the drawing",
                "evidence": {}, "input_refs": ["drawing"]}
    if not any(material_matches(m, mat) for m in _known_materials()):
        return {"verdict": "FAIL",
                "message": f"Material '{mat}' is not in the price table "
                           f"(no silent fallback allowed)",
                "evidence": {"material": mat}, "input_refs": ["drawing"]}
    return None


@hard_rule("QUANTITY_MISSING",
           policy_ref="ENG-QTY-01",
           remediation="Quantity must come from the RFQ or the engineer (HITL1).")
def _quantity_missing(ctx: RuleContext):
    if not ctx.review.quantity or ctx.review.quantity <= 0:
        return {"verdict": "FAIL", "message": "Quantity missing or non-positive",
                "evidence": {"quantity": ctx.review.quantity}, "input_refs": ["rfq"]}
    return None


@hard_rule("CRITICAL_DIMENSION_MISSING",
           policy_ref="ENG-GEO-01",
           remediation="Drawing has neither features nor tolerances - cannot route processes.")
def _critical_dimension_missing(ctx: RuleContext):
    if not ctx.review.features and not ctx.review.tolerances:
        return {"verdict": "FAIL",
                "message": "No features or tolerances extracted - drawing unreadable",
                "evidence": {}, "input_refs": ["drawing"]}
    return None


# ------------------------------------------------------------------- POLICY
@policy_rule("TARGET_BELOW_COST",
             policy_ref="COM-PRICE-01",
             remediation="Confirm pricing strategy with the customer or renegotiate target.")
def _target_below_cost(ctx: RuleContext):
    target = ctx.commercial.get("target_price")
    if target is None:
        return None
    if float(target) < ctx.unit_price_eur:
        return {"verdict": "FAIL",
                "message": f"Customer target {float(target):.2f} EUR/pc is below the "
                           f"computed price {ctx.unit_price_eur:.2f} EUR/pc",
                "evidence": {"target_price": float(target),
                             "unit_price_eur": ctx.unit_price_eur},
                "input_refs": ["rfq", "costing"]}
    return None


@policy_rule("MARGIN_BELOW_FLOOR",
             policy_ref="COM-MARGIN-01",
             remediation="Raise price or reduce process cost; floor is 10%.")
def _margin_below_floor(ctx: RuleContext):
    for c in ctx.cost_lines:
        if c.name.lower() == "margin" and ctx.total_eur > 0:
            rate = c.amount_eur / (ctx.total_eur - c.amount_eur)
            if rate < MARGIN_FLOOR:
                return {"verdict": "WARN",
                        "message": f"Margin {rate:.1%} below floor {MARGIN_FLOOR:.0%}",
                        "evidence": {"margin_rate": round(rate, 4)},
                        "input_refs": ["costing"]}
    return None


@policy_rule("NO_SIMILAR_BENCHMARK",
             policy_ref="COM-BENCH-01",
             remediation="No comparable historical quote - price is model-only.")
def _no_benchmark(ctx: RuleContext):
    if not ctx.benchmarks:
        return {"verdict": "WARN", "message": "No similar historical quote retrieved",
                "evidence": {}, "input_refs": ["knowledge"]}
    return None


@policy_rule("TIGHT_LEAD_TIME",
             policy_ref="COM-LEAD-01",
             remediation=f"Lead time at or under {TIGHT_LEAD_WEEKS} weeks needs planning sign-off.")
def _tight_lead_time(ctx: RuleContext):
    lead = str(ctx.commercial.get("lead_time") or "")
    m = re.search(r"(\d+)\s*week", lead, flags=re.I)
    if m and int(m.group(1)) <= TIGHT_LEAD_WEEKS:
        return {"verdict": "WARN",
                "message": f"Tight lead time: {lead}",
                "evidence": {"lead_time": lead}, "input_refs": ["rfq"]}
    return None
