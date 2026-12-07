"""Typed data contracts shared by all agents.

Plain dataclasses -> zero dependency, and they mirror the JSON schema
that a production LLM would be constrained to emit (Pydantic in web layer).
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


def to_dict(obj: Any) -> dict:
    return asdict(obj)


@dataclass
class DrawingReview:
    part_number: str
    part_name: str
    material: str
    quantity: int
    features: list[str] = field(default_factory=list)
    tolerances: list[str] = field(default_factory=list)
    heat_treatment: str = ""
    surface_finish: str = ""
    warnings: list[str] = field(default_factory=list)  # missing dims / DFM risks
    evidence: list[str] = field(default_factory=list)  # source text snippets


@dataclass
class BOMItem:
    item_no: int
    part_number: str
    description: str
    material: str
    quantity: int
    unit_weight_kg: float
    unit: str = "pcs"


@dataclass
class BOM:
    items: list[BOMItem] = field(default_factory=list)
    source: str = "drawing"


@dataclass
class Benchmark:
    quote_id: str
    part_number: str
    description: str
    unit_price_eur: float
    similarity: float
    note: str = ""


@dataclass
class CostLine:
    name: str
    amount_eur: float
    formula: str  # auditable: how the number was computed


@dataclass
class QuotationDraft:
    quote_id: str
    customer: str
    part_number: str
    part_name: str
    quantity: int
    review: DrawingReview
    bom: BOM
    benchmarks: list[Benchmark]
    cost_lines: list[CostLine]
    total_eur: float
    unit_price_eur: float
    currency: str = "EUR"
    status: str = "draft"  # draft -> approved -> sent
    engineer_comment: str = ""
    assumptions: list[str] = field(default_factory=list)


@dataclass
class StageEvent:
    stage: str
    status: str  # running | done | warning
    message: str
    payload: dict = field(default_factory=dict)
