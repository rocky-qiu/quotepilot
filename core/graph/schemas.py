"""Graph state + runtime context (SPEC v2 §5, S7).

QuoteState channels carry plain JSON (model_dump() dicts, lists, scalars) so
the SQLite checkpoint serde never depends on the pydantic model registry.

GraphContext holds runtime dependencies (event sink, audit switch, actor).
It is passed per-invocation via context= and is NEVER written into the
checkpoint - same discipline as ReimbursementAgent's GraphContext.
"""
from __future__ import annotations

import operator
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict


def merge_dropped(left: list[dict], right: list[dict]) -> list[dict]:
    """Custom reducer for dropped BOM items: dedupe by item_no, right wins."""
    seen = {d.get("item_no"): d for d in (left or [])}
    for d in (right or []):
        seen[d.get("item_no")] = d
    return list(seen.values())


class QuoteState(TypedDict, total=False):
    # ---- inputs
    drawing_path: str
    rfq_path: str
    mode: str                    # auto | mock | live
    request_id: str
    thread_id: str
    # ---- parse
    texts: dict[str, str]        # kind -> normalized text
    file_hashes: dict[str, str]
    # ---- dual-path extraction (add-reducer channels, Send fan-out)
    extracted_a: Annotated[list[dict], operator.add]   # rules engine, per file
    extracted_b: Annotated[list[dict], operator.add]   # LLM reader, per file
    extract_findings: list[dict]                       # ExtractFinding dumps
    merged: dict                                       # cross-validated fields
    review: dict                                       # DrawingReview dump
    commercial: dict                                   # customer/target/lead/rfq_no
    fields_confirmed: bool
    resolved_answers: Annotated[list[dict], operator.add]  # answered question IDs
    field_questions: list[dict]          # parked HITL1 questions (deterministic IDs)
    # ---- downstream
    bom: dict
    benchmarks: list[dict]
    cost_lines: list[dict]
    total_eur: float
    unit_price_eur: float
    findings: Annotated[list[dict], operator.add]      # Finding dumps
    overrides: Annotated[list[dict], operator.add]     # HITL2 policy decisions
    policy_questions: list[dict]                       # parked HITL2 questions
    dropped_items: Annotated[list[dict], merge_dropped]
    commercial_done: bool
    assumptions: list[str]
    manual_edits: Annotated[list[dict], operator.add]
    review_reasons: Annotated[list[str], operator.add]
    # ---- outputs
    quote_id: str
    draft: dict
    report: dict
    status: str                  # running | awaiting_approval | completed | failed
    stage: str
    events: Annotated[list[dict], operator.add]        # StageEvent dumps
    errors: Annotated[list[str], operator.add]


@dataclass
class GraphContext:
    """Runtime deps injected per call, never checkpointed (SPEC S7)."""
    emit: Callable[[Any], None] | None = None   # StageEvent sink
    actor: str = "engineer"
    audit_enabled: bool = True
