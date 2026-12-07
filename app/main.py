"""Production-shaped API layer (optional). Requires: pip install -r requirements.txt

    uvicorn app.main:app --reload --port 8765

Same API contract as scripts/serve.py, plus a real SSE stream at /api/stream.
The business logic lives in core/ and is identical in both servers.
"""
from __future__ import annotations

import json
import queue
import threading
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel

from core import i18n, llm, pipeline, store
from core.schemas import StageEvent, to_dict

ROOT = Path(__file__).resolve().parent.parent
UPLOADS = ROOT / "out" / "uploads"
app = FastAPI(title="QuotePilot", version="0.1.0")


def _safe_user_path(raw: str) -> Path | None:
    """User-supplied input path must resolve under ROOT (samples or uploads)."""
    if not raw:
        return None
    p = (ROOT / raw).resolve() if not Path(raw).is_absolute() else Path(raw).resolve()
    if ROOT not in p.parents and p != ROOT:
        return None
    if not p.exists() or p.suffix.lower() not in (".md", ".txt", ".pdf"):
        return None
    return p


class ApproveIn(BaseModel):
    quote_id: str
    comment: str = ""
    unit_price: float | None = None
    part_number: str = ""
    description: str = ""


@app.get("/", response_class=HTMLResponse)
def index():
    return HTMLResponse((ROOT / "web" / "index.html").read_text(encoding="utf-8-sig"),
                        headers={"Cache-Control": "no-store"})


@app.get("/api/config")
def config():
    return i18n.load()


@app.get("/api/health")
def health():
    return {"ok": True, "llm_mode": llm.mode(), "server": "fastapi"}


class RunIn(BaseModel):
    drawing: str = ""
    rfq: str = ""
    mode: str = "auto"  # auto (.env) | mock | live


@app.post("/api/upload")
async def upload(request: Request, kind: str, name: str = "upload"):
    """Raw-bytes upload (no multipart dependency). Saves under out/uploads/."""
    if kind not in ("drawing", "rfq"):
        return {"error": "kind must be drawing|rfq"}
    body = await request.body()
    safe = "".join(c if c.isalnum() or c in ".-_" else "_" for c in Path(name).name)[:80] or "upload"
    UPLOADS.mkdir(parents=True, exist_ok=True)
    dest = UPLOADS / f"{kind}-{safe}"
    dest.write_bytes(body)
    return {"path": str(dest.relative_to(ROOT)).replace("\\", "/"), "bytes": len(body)}


@app.post("/api/run")
def run(body: RunIn | None = None):
    events: list[dict] = []
    body = body or RunIn()
    with llm.use_mode(body.mode):
        draft = pipeline.run(_safe_user_path(body.drawing), _safe_user_path(body.rfq),
                             on_event=lambda e: events.append(to_dict(e)))
        used = llm.mode()
    return {"events": events, "draft": to_dict(draft), "llm_mode": used}


@app.get("/api/draft")
def draft(id: str):
    row = store.get(id)
    return row or {"error": "not found"}


@app.post("/api/approve")
def approve(body: ApproveIn):
    return store.approve(body.quote_id, body.comment, body.unit_price,
                         body.part_number, body.description)


@app.post("/api/stream")
def stream():
    """Real SSE: stage events are pushed as the pipeline runs."""
    q: queue.Queue[StageEvent | None] = queue.Queue()

    def worker():
        try:
            pipeline.run(on_event=lambda e: q.put(e))
        except Exception as exc:
            q.put(StageEvent("error", "error", str(exc)))
        finally:
            q.put(None)

    threading.Thread(target=worker, daemon=True).start()

    def gen():
        while True:
            ev = q.get()
            if ev is None:
                break
            yield "data: " + json.dumps(to_dict(ev), ensure_ascii=False, default=str) + "\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")
