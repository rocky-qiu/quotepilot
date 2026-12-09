"""Idempotency (SPEC v2 / S5).

Two levels, both deterministic:
  - upload-level: sha256 of file bytes -> same content reuses the stored file
  - request-level: request_id -> a completed run returns its stored response
    instead of re-running the graph (safe retries from the web UI).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DB = ROOT / "out" / "quotepilot.db"
UPLOADS = ROOT / "out" / "uploads"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save_upload_deduped(kind: str, name: str, body: bytes) -> dict:
    """Store upload under a content-addressed name; identical bytes dedupe."""
    digest = sha256_bytes(body)[:16]
    safe = "".join(c if c.isalnum() or c in ".-_" else "_" for c in Path(name).name)[:60] or "upload"
    UPLOADS.mkdir(parents=True, exist_ok=True)
    dest = UPLOADS / f"{kind}-{digest}-{safe}"
    deduped = dest.exists() and dest.read_bytes() == body
    if not deduped:
        dest.write_bytes(body)
    return {"path": str(dest.relative_to(ROOT)).replace("\\", "/"),
            "bytes": len(body), "sha256": digest, "deduped": deduped}


def _conn() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS requests (
        request_id TEXT PRIMARY KEY,
        thread_id TEXT NOT NULL,
        status TEXT NOT NULL,
        response TEXT NOT NULL,
        created_at TEXT DEFAULT (datetime('now'))
    )""")
    return c


def request_seen(request_id: str) -> dict | None:
    if not request_id:
        return None
    with _conn() as c:
        row = c.execute("SELECT response FROM requests WHERE request_id=?",
                        (request_id,)).fetchone()
    return json.loads(row[0]) if row else None


def request_save(request_id: str, thread_id: str, status: str, response: dict) -> None:
    if not request_id:
        return
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO requests(request_id,thread_id,status,response) "
                  "VALUES(?,?,?,?)",
                  (request_id, thread_id, status,
                   json.dumps(response, ensure_ascii=False, default=str)))
