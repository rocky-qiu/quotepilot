"""Material name normalization - shared by review rules and costing.

Drawings write the same alloy in many equivalent ways:
"ALUMINIUM 6061-T6, 10 THK PLATE." == "Al6061" == "aluminum 6061".
Both the MATERIAL_UNKNOWN hard rule and the cost engine must agree on
one canonical form, otherwise a known material is rejected (fail-closed
fires on a false negative) or silently priced with the wrong row.
"""
from __future__ import annotations

import re

_ALIAS = (
    (r"aluminium", "al"),
    (r"aluminum", "al"),
    (r"stainless\s*steel", "ss"),
)


def normalize_material(name: str) -> str:
    """Canonical form: strip thickness/plate suffixes, apply aliases,
    lowercase, keep only [a-z0-9]. 'ALUMINIUM 6061-T6, 10 THK PLATE.'
    -> 'al6061t6'."""
    s = (name or "").split(",")[0]  # drop ', 10 THK PLATE' style suffixes
    s = s.strip().lower()
    s = re.sub(r"\b\d+\s*(thk|mm\s*thk|thick)\b.*$", "", s)
    for pat, repl in _ALIAS:
        s = re.sub(pat, repl, s)
    return re.sub(r"[^a-z0-9]", "", s)


def material_matches(known: str, extracted: str) -> bool:
    """Substring match on canonical forms, both directions covered by
    caller iterating the price-table rows (shortest known name wins)."""
    kn, ex = normalize_material(known), normalize_material(extracted)
    return bool(kn) and bool(ex) and kn in ex
