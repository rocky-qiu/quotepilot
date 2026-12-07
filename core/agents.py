"""Three agents of the RFQ-to-Quote chain.

Agent boundaries follow the IndustrialMind platform's virtual engineer roles:
  Drawing Review  -> reads + validates the drawing (Cost/Process Engineer input)
  BOM Generation  -> structures parts and materials
  Quotation       -> drafts the commercial document (LLM explains, never prices)
"""
from __future__ import annotations

import re

from core import llm
from core.schemas import BOM, BOMItem, DrawingReview


REVIEW_SYSTEM = """You are a manufacturing drawing review engineer.
Extract part number, part name, material, quantity, features, tolerances,
heat treatment, surface finish, and flag missing dimensions or DFM risks.
Return ONLY JSON with keys: part_number, part_name, material, quantity,
features (list), tolerances (list), heat_treatment, surface_finish,
warnings (list), evidence (list of short source snippets)."""

BOM_SYSTEM = """You are a BOM engineer. Convert the reviewed drawing into a
structured bill of materials. Return ONLY JSON with key items: a list of
{item_no, part_number, description, material, quantity, unit_weight_kg, unit}.
Use conservative weight estimates and state them in description."""

QUOTE_SYSTEM = """You are a quotation engineer assistant. Given the reviewed
drawing, BOM, cost breakdown and historical benchmarks, write a short set
of commercial assumptions and customer-facing notes. Return ONLY JSON with
keys: assumptions (list of strings), notes (string). Do NOT compute prices."""


class DrawingReviewAgent:
    name = "DrawingReview"

    def run(self, combined_text: str) -> DrawingReview:
        raw = llm.chat_json(REVIEW_SYSTEM, combined_text)
        raw.pop("_extractor", None)
        review = DrawingReview(**{k: v for k, v in raw.items() if k in DrawingReview.__dataclass_fields__})

        # Deterministic guardrail: identity fields must match the source text.
        # Live LLMs can hallucinate a digit in a part number (observed GB-2200
        # -> GB-2202). Explicit "Part No:" in the document always wins.
        m = re.search(r"(?:Part\s*(?:No|Number)|件号|图号)\s*[:：]\s*([A-Za-z0-9\-_/]+)",
                      combined_text, flags=re.I)
        if m and review.part_number != m.group(1).strip():
            source_no = m.group(1).strip()
            review.warnings.append(
                f"LLM read '{review.part_number}'; corrected to '{source_no}' from drawing Part No (guardrail)")
            review.part_number = source_no
        return review


class BOMAgent:
    name = "BOMGeneration"

    def run(self, review: DrawingReview, drawing_text: str) -> BOM:
        # Try the LLM path first; mock mode returns no items -> deterministic fallback.
        raw = llm.chat_json(BOM_SYSTEM, drawing_text[:6000])
        items = []
        for i, it in enumerate(raw.get("items", []), start=1):
            items.append(
                BOMItem(
                    item_no=i,
                    part_number=it.get("part_number", review.part_number),
                    description=it.get("description", review.part_name),
                    material=it.get("material", review.material),
                    quantity=int(it.get("quantity", review.quantity)),
                    unit_weight_kg=float(it.get("unit_weight_kg", 0) or 0),
                )
            )
        if not items:
            items = [
                BOMItem(
                    item_no=1,
                    part_number=review.part_number,
                    description=review.part_name,
                    material=review.material,
                    quantity=review.quantity,
                    unit_weight_kg=_estimate_weight(drawing_text),
                )
            ]
        return BOM(items=items, source="drawing+review")


def _estimate_weight(text: str) -> float:
    import re

    m = re.search(r"(?:Weight|重量|Mass)\s*[:：]\s*([\d.]+)\s*kg", text, flags=re.I)
    return float(m.group(1)) if m else 2.85  # conservative default for a gearbox shaft


class QuotationAgent:
    name = "Quotation"

    def run(self, review: DrawingReview, bom: BOM, benchmarks, cost_lines) -> list[str]:
        ctx = (
            f"Part: {review.part_number} {review.part_name}\n"
            f"Material: {review.material}, Qty: {review.quantity}\n"
            f"Benchmarks: {[b.unit_price_eur for b in benchmarks]}\n"
            f"Cost lines: {[c.name + '=' + str(c.amount_eur) for c in cost_lines]}\n"
        )
        raw = llm.chat_json(QUOTE_SYSTEM, ctx)
        assumptions = raw.get("assumptions") or []
        if not assumptions:
            assumptions = [
                "Cost model: material price list + process hour rates (auditable, no LLM arithmetic).",
                "Benchmark unit prices retrieved from historical quotations of similar parts.",
                "AI output is a DRAFT; engineer review and approval are required before sending.",
            ]
        return assumptions
