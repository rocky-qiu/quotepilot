"""Two-layer review rule registry (SPEC v2 / S3, ported from ReimbursementAgent).

HARD rules: engineering truth - FAIL blocks release, never overridable.
POLICY rules: commercial guardrails - FAIL is confirmable by the engineer
(rides as a warning after HITL2 confirmation).

Fail-closed: any exception inside a rule aborts the whole run BEFORE any side
effect (no draft is saved, nothing is exported).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from core.schemas import Finding

HARD_RULES: dict[str, tuple[Callable, dict]] = {}
POLICY_RULES: dict[str, tuple[Callable, dict]] = {}


class RuleEngineError(RuntimeError):
    pass


@dataclass
class RuleContext:
    """Everything a rule may inspect. All plain data (already cross-validated)."""
    review: Any                 # DrawingReview
    commercial: dict            # customer / target_price / lead_time / rfq_no
    doc_part_numbers: dict      # {"drawing": ..., "rfq": ...} pre-HITL1 values
    bom: Any                    # BOM
    benchmarks: list            # list[Benchmark]
    cost_lines: list            # list[CostLine]
    total_eur: float
    unit_price_eur: float
    manual_edits: list          # engineer price edits so far


def hard_rule(rule_id: str, **meta):
    def deco(fn):
        HARD_RULES[rule_id] = (fn, meta)
        return fn
    return deco


def policy_rule(rule_id: str, **meta):
    def deco(fn):
        POLICY_RULES[rule_id] = (fn, meta)
        return fn
    return deco


def _wrap(rule_id: str, layer: str, meta: dict, partial: dict | None) -> Finding:
    base = dict(
        rule_id=rule_id, layer=layer,
        overridable=(layer == "POLICY"),
        allowed_override_roles=["engineer"] if layer == "POLICY" else [],
        policy_ref=meta.get("policy_ref", ""),
        remediation=meta.get("remediation", ""),
    )
    return Finding(**(base | (partial or {"verdict": "PASS", "message": "ok"})))


def run(ctx: RuleContext) -> list[Finding]:
    """Evaluate all rules. Non-PASS findings only. Fail-closed on exceptions."""
    findings: list[Finding] = []
    for layer, table in (("HARD", HARD_RULES), ("POLICY", POLICY_RULES)):
        for rule_id, (fn, meta) in table.items():
            try:
                partial = fn(ctx)  # None => PASS
            except Exception as exc:
                raise RuleEngineError(f"{rule_id}: {type(exc).__name__}: {exc}") from exc
            if partial:
                findings.append(_wrap(rule_id, layer, meta, partial))
    return findings


# Register the quoting-domain catalog (SPEC §6).
import core.review.rules  # noqa: E402,F401
