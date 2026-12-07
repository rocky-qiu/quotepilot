"""Zero-dependency demo server. Runs the full pipeline with no pip install.

    python scripts/serve.py     -> http://127.0.0.1:8765

API contract (same as app/main.py FastAPI version):
    GET  /                 -> web UI
    GET  /api/config       -> default language + full zh/en locale catalogue
    GET  /api/health       -> {ok, llm_mode}
    POST /api/run          -> {events: [...], draft: {...}}  (event replay)
                              optional body {"drawing": path, "rfq": path}
    GET  /api/draft?id=... -> stored draft
    POST /api/approve      -> {quote_id, comment, unit_price} -> approval
    POST /api/upload?kind=drawing|rfq&name=<file>  (raw bytes body)
                              -> saves to out/uploads/, returns {"path": ...}
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import i18n, llm, pipeline, store  # noqa: E402
from core.schemas import to_dict  # noqa: E402

WEB = ROOT / "web" / "index.html"
UPLOADS = ROOT / "out" / "uploads"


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


def _save_upload(kind: str, name: str, body: bytes) -> dict:
    safe = "".join(c if c.isalnum() or c in ".-_" else "_" for c in Path(name).name)[:80] or "upload"
    UPLOADS.mkdir(parents=True, exist_ok=True)
    dest = UPLOADS / f"{kind}-{safe}"
    dest.write_bytes(body)
    return {"path": str(dest.relative_to(ROOT)).replace("\\", "/"), "bytes": len(body)}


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
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            payload = {}
        if u.path == "/api/run":
            events = []
            drawing = _safe_user_path(payload.get("drawing", ""))
            rfq = _safe_user_path(payload.get("rfq", ""))
            with llm.use_mode(payload.get("mode")):
                draft = pipeline.run(drawing, rfq,
                                     on_event=lambda e: events.append(to_dict(e)),
                                     mode=payload.get("mode"))
                used_mode = llm.mode()
            self._json({"events": events, "draft": to_dict(draft), "llm_mode": used_mode})
        elif u.path == "/api/upload":
            q = parse_qs(u.query)
            kind = q.get("kind", [""])[0]
            if kind not in ("drawing", "rfq"):
                self._json({"error": "kind must be drawing|rfq"}, 400)
                return
            ctype = (self.headers.get("Content-Type") or "").lower()
            if "json" in ctype:
                self._json({"error": "send raw file bytes as the request body"}, 400)
                return
            self._json(_save_upload(kind, q.get("name", ["upload"])[0], raw))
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
