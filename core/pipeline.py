"""Pipeline orchestration: parse -> review -> BOM -> retrieve -> cost -> draft.

A simple explicit state machine (production: LangGraph with branches, retries
and a real HITL interrupt). Stage events feed the SSE progress stream.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from core import costing, llm, store
from core.agents import BOMAgent, DrawingReviewAgent, QuotationAgent
from core.knowledge import search
from core.parsing import normalize, parse_document
from core.schemas import QuotationDraft, StageEvent, to_dict

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "data" / "samples"


def run(drawing_path: str | Path | None = None,
        rfq_path: str | Path | None = None,
        on_event: Callable[[StageEvent], None] | None = None,
        mode: str | None = None) -> QuotationDraft:
    """`mode`: None/auto = follow .env; mock = offline; live = real endpoint."""
    with llm.use_mode(mode):
        return _run(drawing_path, rfq_path, on_event)


def _run(drawing_path: str | Path | None = None,
         rfq_path: str | Path | None = None,
         on_event: Callable[[StageEvent], None] | None = None) -> QuotationDraft:
    drawing_path = drawing_path or SAMPLES / "drawing_GB-2200.md"
    rfq_path = rfq_path or SAMPLES / "rfq_PM-2026-0412.md"

    def emit(stage: str, status: str, message: str, payload: dict | None = None):
        if on_event:
            on_event(StageEvent(stage, status, message, payload or {}))

    def warn_if_degraded(stage: str):
        """Surface live->mock degradation as a visible timeline warning."""
        reason = llm.consume_degraded()
        if reason:
            emit(stage, "warning", f"Live LLM unreachable, degraded to offline extraction ({reason})")

    emit("parse", "running", "Parsing RFQ and engineering drawing")
    drawing = normalize(parse_document(drawing_path))
    rfq = normalize(parse_document(rfq_path))
    combined = drawing + "\n" + rfq
    emit("parse", "done", f"Parsed {len(drawing)} + {len(rfq)} chars",
         {"llm_mode": llm.mode()})

    emit("drawing_review", "running", "Agent 1/3 Drawing Review: extracting features, GD&T, DFM risks")
    review = DrawingReviewAgent().run(combined)
    warn_if_degraded("drawing_review")
    emit("drawing_review", "done", f"{review.part_number} | {len(review.features)} features | "
         f"{len(review.warnings)} warnings", to_dict(review))

    emit("bom", "running", "Agent 2/3 BOM Generation: structuring materials")
    bom = BOMAgent().run(review, drawing)
    warn_if_degraded("bom")
    emit("bom", "done", f"{len(bom.items)} line items", to_dict(bom))

    emit("retrieve", "running", "Knowledge Search: retrieving historical quote benchmarks")
    benchmarks = search(f"{review.part_name} {review.material} " + " ".join(review.features))
    emit("retrieve", "done", f"{len(benchmarks)} comparable quotes", {"items": [to_dict(b) for b in benchmarks]})

    emit("cost", "running", "Rule engine: auditable cost breakdown (no LLM arithmetic)")
    lines = costing.compute(bom, review, review.quantity)
    total_eur = costing.total(lines)
    emit("cost", "done", f"Total {total_eur:,.2f} EUR", {"lines": [to_dict(c) for c in lines]})

    emit("draft", "running", "Agent 3/3 Quotation: drafting with assumptions")
    assumptions = QuotationAgent().run(review, bom, benchmarks, lines)
    warn_if_degraded("draft")
    draft = QuotationDraft(
        quote_id=store.new_id(),
        customer="PrecisionMotion GmbH",
        part_number=review.part_number,
        part_name=review.part_name,
        quantity=review.quantity,
        review=review,
        bom=bom,
        benchmarks=benchmarks,
        cost_lines=lines,
        total_eur=total_eur,
        unit_price_eur=round(total_eur / max(review.quantity, 1), 2),
        assumptions=assumptions,
    )
    store.save(draft)
    emit("draft", "done", f"Draft {draft.quote_id} awaiting engineer approval", to_dict(draft))
    return draft
