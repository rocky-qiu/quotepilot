"""Field-level cross-validation between extraction paths (SPEC v2 / S2).

Five outcomes per field: AGREE / CONFLICT / LOW_CONFIDENCE / SINGLE_PATH /
BOTH_NULL. Ported semantics from ReimbursementAgent extract/cross_validator.py:
CONFLICT on a critical field is NEVER auto-arbitrated - the merged value is
emptied and a deterministic question is raised for the engineer (HITL1).

Two comparisons run per field:
  1. engine-level: rules-merged value vs LLM-merged value
  2. document-level (identity fields only): drawing value vs RFQ value
The field's final outcome is the worse of the applicable comparisons.
"""
from __future__ import annotations

import difflib
import re
from typing import Any

from core.schemas import ExtractFinding

# field -> (mode, critical)
FIELD_POLICY: dict[str, tuple[str, bool]] = {
    "part_number": ("exact", True),
    "material": ("exact", True),
    "quantity": ("numeric", True),
    "target_price": ("amount", True),
    "lead_time": ("exact", True),
    "part_name": ("fuzzy", False),
    "tolerances": ("fuzzy", False),
}

# Engineering fields prefer the drawing; commercial fields prefer the RFQ.
PREFERRED_SOURCE = {
    "part_number": "drawing", "part_name": "drawing", "material": "drawing",
    "features": "drawing", "tolerances": "drawing", "heat_treatment": "drawing",
    "surface_finish": "drawing",
    "customer": "rfq", "quantity": "rfq", "target_price": "rfq",
    "lead_time": "rfq", "rfq_no": "rfq",
}

# Fields that must match across the two source documents.
IDENTITY_FIELDS = ("part_number", "part_name", "quantity")

FUZZY_THRESHOLD = {"part_name": 0.90, "tolerances": 0.85}
LOW_CONF_FLOOR = 0.70  # agreement below threshold but above floor -> LOW_CONFIDENCE

_MAT_ALIAS = {
    "42CRMO4": {"42CRMO4", "AISI4140", "4140"},
    "C45": {"C45", "1.0503", "AISI1045", "1045"},
    "CUSN12": {"CUSN12", "BRONZE", "CC483K"},
    "1.4301": {"1.4301", "X5CRNI1810", "AISI304", "304"},
}


def _norm_id(v: Any) -> str:
    return str(v).strip().upper()


def _norm_material(v: Any) -> str:
    base = re.split(r"[\s(+/,]", str(v).strip().upper(), maxsplit=1)[0]
    return base


def _materials_match(a: Any, b: Any) -> bool:
    na, nb = _norm_material(a), _norm_material(b)
    if not na or not nb:
        return na == nb
    if na == nb or na.startswith(nb) or nb.startswith(na):
        return True
    for group in _MAT_ALIAS.values():
        if any(na.startswith(x) or x.startswith(na) for x in group) and \
           any(nb.startswith(x) or x.startswith(nb) for x in group):
            return True
    return False


def _norm_num(v: Any) -> float | None:
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _norm_text(v: Any) -> str:
    if isinstance(v, list):
        v = " | ".join(str(x) for x in v)
    return re.sub(r"\s+", " ", str(v)).strip().lower()


def _fuzzy(a: Any, b: Any) -> float:
    na, nb = _norm_text(a), _norm_text(b)
    sim = difflib.SequenceMatcher(None, na, nb).ratio()
    # bilingual names ("Shaft / 轴"): compare the latin parts too
    la = re.sub(r"[^\x00-\x7f]+", " ", na).strip(" /")
    lb = re.sub(r"[^\x00-\x7f]+", " ", nb).strip(" /")
    if la and lb:
        sim = max(sim, difflib.SequenceMatcher(None, la, lb).ratio())
        if la in lb or lb in la:  # one side is the latin prefix of the other
            sim = max(sim, 0.95)
    return sim


def compare(field: str, va: Any, vb: Any) -> tuple[str, float | None]:
    """Compare two path values for one field -> (outcome, similarity|None)."""
    mode, _critical = FIELD_POLICY[field]
    a_null = va is None or va == "" or va == []
    b_null = vb is None or vb == "" or vb == []
    if a_null and b_null:
        return "BOTH_NULL", None
    if a_null or b_null:
        return "SINGLE_PATH", None
    if mode == "numeric":
        na, nb = _norm_num(va), _norm_num(vb)
        return ("AGREE" if na == nb else "CONFLICT"), None
    if mode == "amount":
        na, nb = _norm_num(va), _norm_num(vb)
        if na is None or nb is None:
            return "CONFLICT", None
        return ("AGREE" if abs(na - nb) <= 0.01 else "CONFLICT"), None
    if mode == "exact":
        if field == "material":
            return ("AGREE" if _materials_match(va, vb) else "CONFLICT"), None
        return ("AGREE" if _norm_id(va) == _norm_id(vb) else "CONFLICT"), None
    # fuzzy
    sim = _fuzzy(va, vb)
    threshold = FUZZY_THRESHOLD.get(field, 0.85)
    if sim >= threshold:
        return "AGREE", round(sim, 3)
    if sim >= LOW_CONF_FLOOR:
        return "LOW_CONFIDENCE", round(sim, 3)
    return "CONFLICT", round(sim, 3)


def _priority_merge(per_file: dict[str, dict], field: str) -> tuple[Any, str]:
    """Merge one path's per-file values by source preference."""
    pref = PREFERRED_SOURCE.get(field, "drawing")
    for src in (pref, "drawing", "rfq"):
        v = per_file.get(src, {}).get(field)
        if v is not None and v != "" and v != []:
            return v, src
    return None, ""


def validate(path_a: dict[str, dict], path_b: dict[str, dict]) -> tuple[list[ExtractFinding], dict]:
    """path_a/path_b: {file_kind: extracted dict}. Returns (findings, merged).

    merged: field -> value (None where a critical CONFLICT awaits a human).
    """
    findings: list[ExtractFinding] = []
    merged: dict[str, Any] = {}

    for field, (_mode, critical) in FIELD_POLICY.items():
        va, src_a = _priority_merge(path_a, field)
        vb, src_b = _priority_merge(path_b, field)
        outcome, sim = compare(field, va, vb)
        note = ""
        # document-level identity check: drawing vs RFQ on the rules path
        if field in IDENTITY_FIELDS:
            da, db = path_a.get("drawing", {}).get(field), path_a.get("rfq", {}).get(field)
            if da is not None and db is not None:
                doc_outcome, doc_sim = compare(field, da, db)
                if _rank(doc_outcome) > _rank(outcome):
                    outcome, sim = doc_outcome, doc_sim
                    va, vb, src_a, src_b = da, db, "drawing", "rfq"
                    note = "drawing vs RFQ mismatch"
        findings.append(ExtractFinding(
            field=field, outcome=outcome, critical=critical,
            path_a=va, path_b=vb, source_a=src_a, source_b=src_b,
            similarity=sim, note=note,
        ))
        # merge policy: CONFLICT on critical -> emptied for human; else path A wins
        if outcome == "CONFLICT" and critical:
            merged[field] = None
        elif outcome == "BOTH_NULL":
            merged[field] = None
        else:
            merged[field] = va if va not in (None, "", []) else vb
    return findings, merged


def _rank(outcome: str) -> int:
    return {"AGREE": 0, "BOTH_NULL": 1, "SINGLE_PATH": 2,
            "LOW_CONFIDENCE": 3, "CONFLICT": 4}[outcome]


def questions_for(findings: list[ExtractFinding]) -> list[dict]:
    """Deterministic question IDs (SPEC S4): HITL1 asks on critical
    CONFLICT / SINGLE_PATH / BOTH_NULL / LOW_CONFIDENCE outcomes."""
    qs = []
    for f in findings:
        if not f.critical:
            continue
        if f.outcome in ("CONFLICT", "SINGLE_PATH", "BOTH_NULL", "LOW_CONFIDENCE"):
            qs.append({
                "id": f"field:{f.field}",
                "kind": "field_confirm",
                "field": f.field,
                "outcome": f.outcome,
                "path_a": f.path_a, "path_b": f.path_b,
                "source_a": f.source_a, "source_b": f.source_b,
                "suggested": f.path_a if f.path_a not in (None, "", []) else f.path_b,
                "note": f.note,
            })
    return qs


def apply_answers(merged: dict, answers: dict) -> dict:
    """Resume from HITL1: engineer answers override emptied/disputed fields."""
    out = dict(merged)
    for qid, ans in (answers or {}).items():
        if not qid.startswith("field:"):
            continue
        value = ans.get("value") if isinstance(ans, dict) else ans
        out[qid.split(":", 1)[1]] = value
    return out
