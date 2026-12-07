"""Engineering knowledge base: retrieval + human-feedback write-back.

Prototype: stdlib token-overlap scoring over a JSONL corpus.
Production: hybrid BM25 + vector retrieval (ES / pgvector), re-ranking,
parent-chunk backtracking - see docs/ARCHITECTURE.md.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from core.schemas import Benchmark

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "data" / "samples" / "historical_quotes.jsonl"


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def load() -> list[dict]:
    if not CORPUS.exists():
        return []
    rows = []
    for line in CORPUS.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def search(query: str, top_k: int = 3) -> list[Benchmark]:
    q = _tokens(query)
    scored = []
    for row in load():
        blob = " ".join(str(row.get(k, "")) for k in ("part_number", "description", "material", "process"))
        t = _tokens(blob)
        if not t:
            continue
        score = len(q & t) / len(q | t)  # Jaccard, deterministic and explainable
        scored.append((score, row))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        Benchmark(
            quote_id=r["quote_id"],
            part_number=r["part_number"],
            description=r["description"],
            unit_price_eur=float(r["unit_price_eur"]),
            similarity=round(s, 3),
            note=r.get("note", ""),
        )
        for s, r in scored[:top_k]
        if s > 0
    ]


def write_back(record: dict) -> None:
    """HITL loop: every engineer correction becomes future retrieval evidence."""
    record.setdefault("origin", "engineer_approved")
    with CORPUS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
