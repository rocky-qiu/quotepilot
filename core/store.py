"""Draft persistence + Human-in-the-loop gate (stdlib sqlite3).

Status flow: draft -> approved -> sent.
Approval writes the corrected unit price back into the knowledge corpus,
implementing the 'engineering knowledge never leaves with people' loop.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path

from core import knowledge
from core.schemas import QuotationDraft, to_dict

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "out" / "quotepilot.db"


def _conn() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS quotations (
        quote_id TEXT PRIMARY KEY,
        status TEXT NOT NULL,
        payload TEXT NOT NULL,
        engineer_comment TEXT DEFAULT '',
        approved_at TEXT
    )""")
    return c


def new_id() -> str:
    return "QP-" + uuid.uuid4().hex[:8].upper()


def save(draft: QuotationDraft) -> None:
    save_dict(to_dict(draft))


def save_dict(draft: dict) -> None:
    with _conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO quotations(quote_id,status,payload,engineer_comment) VALUES(?,?,?,?)",
            (draft["quote_id"], draft.get("status", "draft"),
             json.dumps(draft, ensure_ascii=False, default=str),
             draft.get("engineer_comment", "")),
        )


def get(quote_id: str) -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT quote_id,status,payload,engineer_comment FROM quotations WHERE quote_id=?",
                        (quote_id,)).fetchone()
    if not row:
        return None
    return {"quote_id": row[0], "status": row[1], "payload": json.loads(row[2]),
            "engineer_comment": row[3]}


def approve(quote_id: str, comment: str, adjusted_unit_price: float | None = None,
            part_number: str = "", description: str = "") -> dict:
    row = get(quote_id)
    if not row:
        raise KeyError(quote_id)
    with _conn() as c:
        c.execute("UPDATE quotations SET status='approved', engineer_comment=?, approved_at=datetime('now') "
                  "WHERE quote_id=?", (comment, quote_id))
    price = adjusted_unit_price if adjusted_unit_price is not None else row["payload"].get("unit_price_eur")
    knowledge.write_back({
        "quote_id": quote_id,
        "part_number": part_number or row["payload"].get("part_number", ""),
        "description": description or "Engineer-approved quotation (human corrected)",
        "material": "42CrMo4",
        "process": "turning hobbing heat treatment grinding",
        "unit_price_eur": float(price),
        "note": comment or "approved in HITL review panel",
        "origin": "engineer_approved",
    })
    return {"quote_id": quote_id, "status": "approved", "unit_price_eur": price}
