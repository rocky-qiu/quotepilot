"""Production-shaped API layer (optional). Requires: pip install -r requirements.txt

    uvicorn app.main:app --reload --port 8765

Same API contract as scripts/serve.py. The business logic lives in core/ and
is identical in both servers; HITL uses interrupt/resume with thread_id.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from core import i18n, llm, store
from core.graph import builder
from core.schemas import StageEvent
from core.storage import idem

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="QuotePilot", version="0.2.0")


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


def _run_response(result: builder.RunResult, events: list[dict]) -> dict:
    state = result.state
    return {
        "thread_id": result.thread_id,
        "status": result.status,
        "interrupted": bool(result.interrupts),
        "pending": [q for iv in result.interrupts for q in iv.get("questions", [])],
        "draft": state.get("draft"),
        "report": state.get("report"),
        "events": events,
        "llm_mode": result.llm_mode,
    }


class RunIn(BaseModel):
    drawing: str = ""
    rfq: str = ""
    mode: str = "auto"        # auto (.env) | mock | live
    request_id: str = ""      # idempotency key


class AnswerIn(BaseModel):
    thread_id: str
    answers: dict = {}
    request_id: str = ""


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


@app.post("/api/upload")
async def upload(request: Request, kind: str, name: str = "upload"):
    """Raw-bytes upload (no multipart dependency), sha256-deduped."""
    if kind not in ("drawing", "rfq"):
        return {"error": "kind must be drawing|rfq"}
    body = await request.body()
    return idem.save_upload_deduped(kind, name, body)


@app.post("/api/run")
def run(body: RunIn | None = None):
    body = body or RunIn()
    seen = idem.request_seen(body.request_id)
    if seen is not None:
        seen["idempotent_replay"] = True
        return seen
    events: list[dict] = []
    result = builder.start(str(_safe_user_path(body.drawing) or "") or None,
                           str(_safe_user_path(body.rfq) or "") or None,
                           body.mode, request_id=body.request_id,
                           on_event=lambda e: events.append(
                               e.model_dump() if isinstance(e, StageEvent) else e))
    resp = _run_response(result, events)
    idem.request_save(body.request_id, result.thread_id, result.status, resp)
    return resp


@app.get("/api/pending")
def pending(thread_id: str):
    return {"thread_id": thread_id, "pending": builder.pending(thread_id)}


@app.post("/api/answer")
def answer(body: AnswerIn):
    events: list[dict] = []
    result = builder.resume(body.thread_id, body.answers,
                            on_event=lambda e: events.append(
                                e.model_dump() if isinstance(e, StageEvent) else e))
    resp = _run_response(result, events)
    if body.request_id:
        idem.request_save(body.request_id, body.thread_id, result.status, resp)
    return resp


@app.get("/api/draft")
def draft(id: str):
    row = store.get(id)
    return row or {"error": "not found"}


@app.post("/api/approve")
def approve(body: ApproveIn):
    """Legacy v1 approval on a stored draft (HITL3 inside the graph is /api/answer)."""
    return store.approve(body.quote_id, body.comment, body.unit_price,
                         body.part_number, body.description)
