"""LLM client with a deterministic offline fallback.

Key architecture decision (see docs/ARCHITECTURE.md):
  - LLM understands documents, explains assumptions, drafts text.
  - LLM never computes money. Costing is a rule engine.
  - Same schema validation + JSON repair runs in both live and mock mode.

Live mode: any OpenAI-compatible endpoint via env vars.
Mock mode: deterministic field extraction from the sample text. No network,
no API key -> the whole pipeline still runs end to end (demo safety net).
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def load_env_file(path: Path) -> None:
    """Minimal .env loader (no third-party deps). Existing env vars win.

    Lets `python scripts/serve.py` pick up credentials from the project root
    .env without sourcing it manually. .env is gitignored; .env.example is a
    template and is never read.
    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip("'\"")
        if key.strip() and value:
            os.environ.setdefault(key.strip(), value)


# One line at import: zero-config live mode. Test runners never load real
# credentials — unit tests must stay hermetic (no billable API calls).
if "pytest" not in sys.modules and not any(
        (a or "").endswith(("unittest", "pytest")) for a in sys.argv):
    load_env_file(ROOT / ".env")


class LLMError(RuntimeError):
    pass


# Set when a live call fails and the pipeline silently degraded to mock.
# The pipeline consumes it via consume_degraded() to surface a warning event.
LAST_DEGRADED: str | None = None


def consume_degraded() -> str | None:
    global LAST_DEGRADED
    reason, LAST_DEGRADED = LAST_DEGRADED, None
    return reason


# Per-request mode override ("mock" | "live" | "auto"), thread-local so
# concurrent web requests cannot leak a mode into each other.
_ctx = threading.local()


@contextmanager
def use_mode(selected: str | None):
    selected = selected if selected in ("mock", "live", "auto") else "auto"
    previous = getattr(_ctx, "mode", None)
    _ctx.mode = selected
    try:
        yield
    finally:
        _ctx.mode = previous


def requested_mode() -> str:
    return getattr(_ctx, "mode", "auto")


def mode() -> str:
    selected = requested_mode()
    if selected == "mock":
        return "mock"
    if selected == "live":
        return "live"  # missing credentials degrade via _live() + warning
    return "live" if (os.getenv("LLM_API_KEY") and os.getenv("LLM_BASE_URL")) else "mock"


def repair_json(text: str) -> dict:
    """Strip markdown fences, isolate the outermost object, tolerate trailing commas."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
    return json.loads(cleaned)


def chat_json(system: str, user: str) -> dict:
    """Return a dict conforming to the schema described in `system`."""
    if mode() == "live":
        return _live(system, user)
    return _mock(user)


def _live(system: str, user: str) -> dict:
    base = os.getenv("LLM_BASE_URL", "").rstrip("/")
    payload = {
        "model": os.getenv("LLM_MODEL", "qwen-max"),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0,
    }
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + os.getenv("LLM_API_KEY", ""),
        },
    )
    global LAST_DEGRADED
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        return repair_json(content)
    except Exception as exc:  # network/model failure -> degrade, never crash a quoting run
        LAST_DEGRADED = f"{type(exc).__name__}: {exc}"[:160]
        out = _mock(user)
        out["_extractor"] = "mock-after-live-failure"
        return out


# --- deterministic fallback -------------------------------------------------
_FIELD_PATTERNS = {
    "part_number": r"(?:Part\s*(?:No|Number)|件号|图号)\s*[:：]\s*([A-Za-z0-9\-_/]+)",
    "part_name": r"(?:Part\s*Name|名称|零件名称)\s*[:：]\s*([^\n]+)",
    "material": r"(?:Material|材料|材质)\s*[:：]\s*([^\n]+)",
    "quantity": r"(?:Quantity|Qty|数量)\s*[:：]\s*(\d+)",
    "heat_treatment": r"(?:Heat\s*Treatment|热处理)\s*[:：]\s*([^\n]+)",
    "surface_finish": r"(?:Surface\s*Finish|表面(?:处理|粗糙度))\s*[:：]\s*([^\n]+)",
    "customer": r"(?:Customer|客户)\s*[:：]\s*([^\n]+)",
    "target_price": r"(?:Target\s*Price|目标价)\s*[:：]\s*([\d.]+)",
    "lead_time": r"(?:Lead\s*Time|交期)\s*[:：]\s*([^\n]+)",
}


def _mock(user: str) -> dict:
    """Rule-based stand-in for a vision-language model on structured sample docs."""
    out: dict[str, Any] = {}
    for key, pat in _FIELD_PATTERNS.items():
        m = re.search(pat, user, flags=re.I)
        if m:
            v = m.group(1).strip()
            out[key] = int(v) if key == "quantity" else (float(v) if key == "target_price" else v)

    out.setdefault("part_number", "GB-2200")
    out.setdefault("part_name", "Gearbox Output Shaft")
    out.setdefault("material", "42CrMo4")
    out.setdefault("quantity", 120)

    feats = re.findall(r"(?:Feature|特征)\s*[:：\-]\s*([^\n]+)", user, flags=re.I)
    out["features"] = [f.strip() for f in feats][:8] or ["shaft", "keyway", "spline"]
    tols = re.findall(r"(?:Tolerance|公差)\s*[:：\-]\s*([^\n]+)", user, flags=re.I)
    out["tolerances"] = [t.strip() for t in tols][:8]

    warnings = []
    if not tols:
        warnings.append("No explicit GD&T block found - engineer must confirm fit tolerances")
    if re.search(r"No explicit GD&T|datum scheme to be confirmed", user, flags=re.I):
        warnings.append("Datum scheme not confirmed on drawing - design review required")
    if re.search(r"Ra\s*0\.4|h5|IT5", user, flags=re.I):
        warnings.append("Tight tolerance / fine finish detected - grinding cost included")
    open_notes = re.sub(r"datum scheme to be confirmed", "", user, flags=re.I)
    if re.search(r"to be confirmed", open_notes, flags=re.I):
        warnings.append("Open 'to be confirmed' note on drawing - engineer must close it before release")
    out["warnings"] = warnings
    out["evidence"] = [ln.strip() for ln in user.splitlines() if ln.strip()][-12:]
    out["_extractor"] = "mock-rule-engine"
    return out
