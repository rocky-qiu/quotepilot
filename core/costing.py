"""Deterministic costing engine - THE key architecture decision.

Money is computed by rules + price tables, never by an LLM.
Every line carries a human-readable formula for audit.
Processes are selected from drawing evidence (rules in process_rules.json),
so a flange is never charged gear hobbing and a bronze nut is never charged
heat treatment it does not need.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from core.materials import material_matches
from core.schemas import BOM, CostLine, DrawingReview

ROOT = Path(__file__).resolve().parent.parent
PRICE_CSV = ROOT / "data" / "material_prices.csv"
RULES_JSON = ROOT / "data" / "process_rules.json"


def _material_price(material: str) -> float:
    with PRICE_CSV.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if material_matches(row["material"], material):
                return float(row["eur_per_kg"])
    return 3.20  # fallback: alloy steel


def _rules() -> dict:
    return json.loads(RULES_JSON.read_text(encoding="utf-8-sig"))


def select_processes(review: DrawingReview) -> list[str]:
    """Pick applicable processes from drawing evidence. Order = routing order."""
    text = " ".join(review.features + review.tolerances).lower()
    procs = ["turning"]
    if re.search(r"flats|flange|pocket", text):
        procs.append("milling")
    if re.search(r"\d+\s*x\s*m\d+|pcd|through holes", text):
        procs.append("drilling")
    if re.search(r"spline|gear", text):
        procs.append("hobbing")
    ht = (review.heat_treatment or "").strip().lower()
    if ht and not ht.startswith("none"):
        procs.append("heat_treatment")
    if re.search(r"h6|it6|ra\s*0\.[0-8]", text):
        procs.append("grinding")
    return procs


def compute(bom: BOM, review: DrawingReview, qty: int) -> list[CostLine]:
    r = _rules()
    lines: list[CostLine] = []
    total_kg = sum(it.unit_weight_kg * it.quantity for it in bom.items)

    price = _material_price(review.material)
    mat = total_kg * price
    lines.append(CostLine(name="Material", amount_eur=round(mat, 2), formula= f"{total_kg:.2f} kg x {price:.2f} EUR/kg"))

    process_sum = 0.0
    for proc in select_processes(review):
        cfg = r["processes"][proc]
        if "hours_per_kg" in cfg:
            hours = total_kg * cfg["hours_per_kg"]
        else:
            hours = qty * cfg["hours_per_piece"]
        amount = hours * cfg["eur_per_hour"]
        process_sum += amount
        lines.append(CostLine(name=proc.replace("_", " ").title(), amount_eur=round(amount, 2), formula=f"{hours:.2f} h x {cfg['eur_per_hour']:.2f} EUR/h"))

    overhead = (mat + process_sum) * r["overhead_rate"]
    lines.append(CostLine(name="Overhead", amount_eur=round(overhead, 2), formula=
                          f"({mat:.2f} + {process_sum:.2f}) x {r['overhead_rate']:.0%}"))

    tooling = r["tooling_eur"]
    lines.append(CostLine(name="Tooling (amortized)", amount_eur=round(tooling, 2), formula= "one-time fixture / amortized"))

    subtotal = sum(c.amount_eur for c in lines)
    margin = subtotal * r["margin_rate"]
    lines.append(CostLine(name="Margin", amount_eur=round(margin, 2), formula= f"{subtotal:.2f} x {r['margin_rate']:.0%}"))
    return lines


def total(lines: list[CostLine]) -> float:
    return round(sum(c.amount_eur for c in lines), 2)
