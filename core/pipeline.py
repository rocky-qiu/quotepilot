"""Facade over the LangGraph orchestration (SPEC v2 §7).

Keeps the v1 contract for CLI/tests: run() drives the graph, auto-resolving
extraction conflicts (path-A suggestion) and commercial policy questions
(confirm) - and STOPS at the engineer-approval interrupt, returning the draft
with status "draft". The interactive HITL3 flow lives in the web/API layer
(POST /api/run -> /api/answer), which is the same graph without auto-resolve.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from core.graph import builder
from core.schemas import QuotationDraft, StageEvent
from core.storage import audit

ROOT = Path(__file__).resolve().parent.parent


def _auto_answers(interrupts: list[dict]) -> dict | None:
    """Deterministic non-interactive answers; None means 'stop for a human'."""
    answers: dict = {}
    for payload in interrupts:
        kind = payload.get("kind")
        for q in payload.get("questions", []):
            if kind == "field_confirm":
                answers[q["id"]] = {"value": q.get("suggested")}
            elif kind == "commercial_review":
                answers[q["id"]] = {"action": "confirm",
                                    "reason": "auto-accepted (non-interactive facade)"}
            elif kind == "engineer_approval":
                return None  # v1 contract: return the draft awaiting approval
    return answers


def run(drawing_path: str | Path | None = None,
        rfq_path: str | Path | None = None,
        on_event: Callable[[StageEvent], None] | None = None,
        mode: str | None = None) -> QuotationDraft:
    result = builder.start(str(drawing_path) if drawing_path else None,
                           str(rfq_path) if rfq_path else None,
                           mode or "auto", on_event=on_event)
    while result.interrupts:
        answers = _auto_answers(result.interrupts)
        if answers is None:
            break  # engineer approval pending -> return draft
        audit.append("auto_resolve", "facade", result.thread_id, "",
                     {"answers": answers})
        result = builder.resume(result.thread_id, answers, on_event=on_event)

    state = result.state
    if state.get("status") == "failed":
        raise RuntimeError("quoting run failed (fail-closed): "
                           + "; ".join(state.get("errors", [])))
    if not state.get("draft"):
        raise RuntimeError("graph ended without a draft and without a failure")
    return QuotationDraft(**state["draft"])
