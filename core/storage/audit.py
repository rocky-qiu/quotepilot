"""Append-only audit log (SPEC v2 / S6).

Every human decision leaves a row: HITL answers, policy overrides, price edits.
File: out/audit.jsonl - one JSON object per line, never rewritten.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
AUDIT = ROOT / "out" / "audit.jsonl"


def append(kind: str, actor: str, thread_id: str, quote_id: str = "",
           detail: dict | None = None) -> dict:
    row = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kind": kind,          # field_confirm | commercial_review | engineer_approval | price_edit | auto_resolve | llm_degraded
        "actor": actor,
        "thread_id": thread_id,
        "quote_id": quote_id,
        "detail": detail or {},
    }
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    return row


def load() -> list[dict[str, Any]]:
    if not AUDIT.exists():
        return []
    return [json.loads(x) for x in AUDIT.read_text(encoding="utf-8-sig").splitlines() if x.strip()]
