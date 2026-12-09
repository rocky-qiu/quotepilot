"""Typed data contracts shared by all nodes (pydantic v2, SPEC v2 / D3).

Money note: v2 keeps float for amounts to honour SPEC D5 (core/costing.py is
untouched) and to keep the v1-pinned sample totals exact. A production build
would move to Decimal; the rounding discipline (round(x, 2) at every edge)
lives in costing.py either way.

State channels carry model_dump() dicts (plain JSON) so checkpoint serde never
depends on the model registry.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


def to_dict(obj: Any) -> dict:
    if isinstance(obj, BaseModel):
        return obj.model_dump()
    if isinstance(obj, dict):
        return obj
    raise TypeError(f"to_dict: unsupported {type(obj)!r}")


# ---------------------------------------------------------------- extraction
class DrawingReview(BaseModel):
    part_number: str = ""
    part_name: str = ""
    material: str = ""
    quantity: int = 0
    features: list[str] = Field(default_factory=list)
    tolerances: list[str] = Field(default_factory=list)
    heat_treatment: str = ""
    surface_finish: str = ""
    warnings: list[str] = Field(default_factory=list)   # missing dims / DFM risks
    evidence: list[str] = Field(default_factory=list)   # source text snippets


class BOMItem(BaseModel):
    item_no: int
    part_number: str
    description: str
    material: str
    quantity: int
    unit_weight_kg: float
    unit: str = "pcs"


class BOM(BaseModel):
    items: list[BOMItem] = Field(default_factory=list)
    source: str = "drawing"


class Benchmark(BaseModel):
    quote_id: str
    part_number: str
    description: str
    unit_price_eur: float
    similarity: float
    note: str = ""


class CostLine(BaseModel):
    name: str
    amount_eur: float
    formula: str  # auditable: how the number was computed


class QuotationDraft(BaseModel):
    quote_id: str
    customer: str
    part_number: str
    part_name: str
    quantity: int
    review: DrawingReview
    bom: BOM
    benchmarks: list[Benchmark] = Field(default_factory=list)
    cost_lines: list[CostLine] = Field(default_factory=list)
    total_eur: float
    unit_price_eur: float
    currency: str = "EUR"
    status: str = "draft"  # draft -> approved -> sent | failed
    engineer_comment: str = ""
    assumptions: list[str] = Field(default_factory=list)


class StageEvent(BaseModel):
    stage: str
    status: str  # running | done | warning | error
    message: str
    payload: dict = Field(default_factory=dict)


# ------------------------------------------------- cross-validation (SPEC §5)
Outcome = Literal["AGREE", "CONFLICT", "LOW_CONFIDENCE", "SINGLE_PATH", "BOTH_NULL"]


class ExtractFinding(BaseModel):
    """One field-level cross-validation result. CONFLICT is never auto-arbitrated."""
    field: str
    outcome: Outcome
    critical: bool
    path_a: Any = None          # rules-engine value
    path_b: Any = None          # LLM-reader value
    source_a: str = ""          # which document path A read it from
    source_b: str = ""
    similarity: float | None = None
    note: str = ""


# ------------------------------------------------------------ findings (SPEC §5)
Layer = Literal["HARD", "POLICY"]
Verdict = Literal["PASS", "WARN", "FAIL"]


class Finding(BaseModel):
    """Review-engine output. HARD FAIL blocks release, no override.
    POLICY FAIL is confirmable by the engineer (rides as warning)."""
    rule_id: str
    layer: Layer
    verdict: Verdict
    overridable: bool = False
    allowed_override_roles: list[str] = Field(default_factory=list)
    policy_ref: str = ""
    message: str
    evidence: dict = Field(default_factory=dict)
    remediation: str = ""
    input_refs: list[str] = Field(default_factory=list)
    overridden: bool = False
    override_by: str = ""
    override_reason: str = ""
