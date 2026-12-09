"""Dual-path extraction (SPEC v2 / S2).

Path A = deterministic rules engine (regex per labelled field).
Path B = LLM reader (live: real endpoint; mock: deterministic regex stand-in
that simulates the LLM's whole-document reading).

Both engines run on every input file (Send fan-out, one node per file).
The cross-validator then compares A vs B per field AND shared identity fields
across documents (drawing vs RFQ). CONFLICT is never auto-arbitrated.
"""
from __future__ import annotations

import re
from typing import Any

from core import llm

FIELD_PATTERNS = {
    "part_number": r"(?:Part\s*(?:No|Number)|件号|图号)\s*[:：]\s*([A-Za-z0-9\-_/]+)",
    "part_name": r"(?:Part\s*Name|名称|零件名称)\s*[:：]\s*([^\n]+)",
    "material": r"(?:Material|材料|材质)\s*[:：]\s*([^\n]+)",
    "quantity": r"(?:Quantity|Qty|数量)\s*[:：]\s*(\d+)",
    "heat_treatment": r"(?:Heat\s*Treatment|热处理)\s*[:：]\s*([^\n]+)",
    "surface_finish": r"(?:Surface\s*Finish|表面(?:处理|粗糙度))\s*[:：]\s*([^\n]+)",
    "customer": r"(?:Customer|客户)\s*[:：]\s*([^\n]+)",
    "target_price": r"(?:Target\s*Price|目标价)\s*[:：]\s*([\d.]+)",
    "lead_time": r"(?:Lead\s*Time|交期)\s*[:：]\s*([^\n]+)",
    "rfq_no": r"(?:RFQ\s*No|询价编号)\s*[:：]\s*([A-Za-z0-9\-_/]+)",
}

NUMERIC_FIELDS = {"quantity": int, "target_price": float}

EXTRACT_SYSTEM = """You are a manufacturing RFQ/drawing extraction engine.
Extract from the document: part_number, part_name, material, quantity,
features (list), tolerances (list), heat_treatment, surface_finish,
customer, target_price, lead_time, rfq_no, warnings (list of DFM/missing-info
risks), evidence (list of short source snippets).
Return ONLY JSON with those keys; use null for fields not present."""


def _coerce(key: str, value: str) -> Any:
    value = value.strip()
    if key in NUMERIC_FIELDS:
        try:
            return NUMERIC_FIELDS[key](float(value))
        except ValueError:
            return None
    return value


def rules_extract(text: str) -> dict:
    """Path A: deterministic labelled-field regex. Only returns what is explicit."""
    out: dict[str, Any] = {}
    for key, pat in FIELD_PATTERNS.items():
        m = re.search(pat, text, flags=re.I)
        if m:
            v = _coerce(key, m.group(1))
            if v is not None:
                out[key] = v
    feats = re.findall(r"(?:Feature|特征)\s*[:：\-]\s*([^\n]+)", text, flags=re.I)
    if feats:
        out["features"] = [f.strip() for f in feats][:8]
    tols = re.findall(r"(?:Tolerance|公差)\s*[:：\-]\s*([^\n]+)", text, flags=re.I)
    if tols:
        out["tolerances"] = [t.strip() for t in tols][:8]
    out["_engine"] = "rules"
    return out


def llm_extract(text: str) -> dict:
    """Path B: LLM structured extraction (mock mode = deterministic stand-in)."""
    raw = llm.chat_json(EXTRACT_SYSTEM, text[:8000])
    raw["_engine"] = raw.pop("_extractor", "llm")
    return raw
