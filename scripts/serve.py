"""Zero-extra-dependency demo server (LangGraph edition).

    python scripts/serve.py     -> http://127.0.0.1:8765

API contract (same as app/main.py FastAPI version):
    GET  /                 -> web UI
    GET  /api/config       -> default language + full zh/en locale catalogue
    GET  /api/health       -> {ok, llm_mode}
    POST /api/run          -> start a run; body {drawing?, rfq?, mode?, request_id?}
                              returns {thread_id, status, interrupted, pending,
                                       draft?, events, llm_mode}
                              request_id is idempotent: a repeated id returns
                              the stored response (SPEC v2 / S5)
    GET  /api/pending?thread_id=...  -> open HITL questions
    POST /api/answer       -> {thread_id, answers} -> resume from interrupt
    GET  /api/draft?id=... -> stored draft
    POST /api/approve      -> legacy v1 approval on a stored draft
    POST /api/upload?kind=drawing|rfq&name=<file>  (raw bytes body)
                              -> sha256-deduped save to out/uploads/
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

if sys.version_info < (3, 10):
    sys.exit("QuotePilot v2 requires Python >= 3.10 (LangGraph). "
             "Use start.bat - it picks a suitable interpreter automatically.")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import i18n, llm, store  # noqa: E402
from core.graph import builder  # noqa: E402
from core.schemas import StageEvent  # noqa: E402
from core.storage import idem  # noqa: E402

WEB = ROOT / "web" / "index.html"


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


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("[http] " + (fmt % args) + "\n")

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"), "application/json")

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            self._send(200, WEB.read_bytes(), "text/html")
        elif u.path == "/api/config":
            self._json(i18n.load())
        elif u.path == "/api/health":
            self._json({"ok": True, "llm_mode": llm.mode(), "server": "stdlib"})
        elif u.path == "/api/draft":
            q = parse_qs(u.query)
            row = store.get(q.get("id", [""])[0])
            self._json(row or {"error": "not found"}, 200 if row else 404)
        elif u.path == "/api/pending":
            q = parse_qs(u.query)
            self._json({"thread_id": q.get("thread_id", [""])[0],
                        "pending": builder.pending(q.get("thread_id", [""])[0])})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        if u.path == "/api/upload":
            q = parse_qs(u.query)
            kind = q.get("kind", [""])[0]
            if kind not in ("drawing", "rfq"):
                self._json({"error": "kind must be drawing|rfq"}, 400)
                return
            ctype = (self.headers.get("Content-Type") or "").lower()
            if "json" in ctype:
                self._json({"error": "send raw file bytes as the request body"}, 400)
                return
            self._json(idem.save_upload_deduped(kind, q.get("name", ["upload"])[0], raw))
            return
        try:
            payload = json.loads(raw or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            payload = {}
        if u.path == "/api/run":
            request_id = payload.get("request_id", "")
            seen = idem.request_seen(request_id)
            if seen is not None:
                seen["idempotent_replay"] = True
                self._json(seen)
                return
            events: list[dict] = []
            drawing = _safe_user_path(payload.get("drawing", ""))
            rfq = _safe_user_path(payload.get("rfq", ""))
            result = builder.start(str(drawing) if drawing else None,
                                   str(rfq) if rfq else None,
                                   payload.get("mode") or "auto",
                                   request_id=request_id,
                                   on_event=lambda e: events.append(
                                       e.model_dump() if isinstance(e, StageEvent) else e))
            resp = _run_response(result, events)
            idem.request_save(request_id, result.thread_id, result.status, resp)
            self._json(resp)
        elif u.path == "/api/answer":
            thread_id = payload.get("thread_id", "")
            answers = payload.get("answers", {})
            events = []
            result = builder.resume(thread_id, answers,
                                    on_event=lambda e: events.append(
                                        e.model_dump() if isinstance(e, StageEvent) else e))
            resp = _run_response(result, events)
            if payload.get("request_id"):
                idem.request_save(payload["request_id"], thread_id, result.status, resp)
            self._json(resp)
        elif u.path == "/api/approve":
            res = store.approve(
                payload.get("quote_id", ""),
                payload.get("comment", ""),
                float(payload.get("unit_price")) if payload.get("unit_price") else None,
                payload.get("part_number", ""),
                payload.get("description", ""),
            )
            self._json(res)
        else:
            self._json({"error": "not found"}, 404)


if __name__ == "__main__":
    import threading
    import time
    import webbrowser

    print("QuotePilot demo server: http://127.0.0.1:8765", flush=True)
    if "--open" in sys.argv[1:]:
        # Open only after the socket is bound; a plain `start` in the .bat
        # races the server and shows a connection-refused page.
        def _open_browser():
            time.sleep(0.8)
            webbrowser.open("http://127.0.0.1:8765")

        threading.Thread(target=_open_browser, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
