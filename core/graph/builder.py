"""Graph builder + run/resume entry points (SPEC v2 §4, D4).

Checkpoint: AsyncSqliteSaver on out/checkpoints.sqlite, single instance,
serialized by a process-wide lock (demo scope; Postgres/Redis multi-instance
is documented as the production path, not built).

Sync callers (CLI, stdlib server, tests) use start()/resume(); each drives
asyncio.run() internally, so a killed process loses nothing: the checkpoint
is durable="sync" at every step boundary.
"""
from __future__ import annotations

import asyncio
import threading
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from core.graph import nodes
from core.graph.schemas import GraphContext, QuoteState
from core.schemas import StageEvent

ROOT = Path(__file__).resolve().parent.parent.parent
CHECKPOINT_DB = ROOT / "out" / "checkpoints.sqlite"

_lock = threading.Lock()  # SPEC D4: single-instance serialization


def build() -> StateGraph:
    g = StateGraph(QuoteState, context_schema=GraphContext)
    g.add_node("parse", nodes.parse)
    g.add_node("extract_one", nodes.extract_one)
    g.add_node("validate", nodes.validate)
    g.add_node("ask_field_confirm", nodes.ask_field_confirm)
    g.add_node("bom", nodes.bom)
    g.add_node("benchmark", nodes.benchmark)
    g.add_node("costing", nodes.costing_node)
    g.add_node("review", nodes.review_node)
    g.add_node("ask_commercial_review", nodes.ask_commercial_review)
    g.add_node("finalize", nodes.finalize)
    g.add_node("draft_report", nodes.draft_report)
    g.add_node("ask_engineer_approval", nodes.ask_engineer_approval)
    g.add_node("export", nodes.export)

    g.add_edge(START, "parse")
    g.add_conditional_edges("parse", nodes.fanout, ["extract_one"])
    g.add_edge("extract_one", "validate")
    g.add_edge("validate", "ask_field_confirm")
    g.add_edge("ask_field_confirm", "bom")
    g.add_edge("bom", "benchmark")
    g.add_edge("benchmark", "costing")
    g.add_conditional_edges("costing", _failed_or("review"), ["review", "draft_report"])
    g.add_conditional_edges("review", _failed_or("ask_commercial_review"),
                            ["ask_commercial_review", "draft_report"])
    g.add_edge("ask_commercial_review", "finalize")
    g.add_edge("finalize", "draft_report")
    g.add_conditional_edges("draft_report", _after_report,
                            ["ask_engineer_approval", "export", END])
    g.add_edge("ask_engineer_approval", "export")
    g.add_edge("export", END)
    return g


def _failed_or(next_ok: str) -> Callable[[QuoteState], str]:
    def route(state: QuoteState) -> str:
        return "draft_report" if state.get("status") == "failed" else next_ok
    return route


def _after_report(state: QuoteState) -> str:
    if state.get("status") == "failed":
        return END
    return "ask_engineer_approval" if state.get("review_reasons") else "export"


@asynccontextmanager
async def open_graph():
    """Fresh saver per invocation; the SQLite FILE is the durable state."""
    CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(CHECKPOINT_DB)) as saver:
        yield build().compile(checkpointer=saver)


@dataclass
class RunResult:
    thread_id: str
    state: dict
    interrupts: list[dict] = field(default_factory=list)  # interrupt payloads
    status: str = "running"       # interrupted | completed | failed
    llm_mode: str = "mock"


def _cfg(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def _interrupts_of(result: dict) -> list[dict]:
    raw = result.get("__interrupt__") or []
    return [getattr(i, "value", i) for i in raw]


def _status_of(state: dict, interrupts: list[dict]) -> str:
    if interrupts:
        return "interrupted"
    return state.get("status") or "completed"


def _llm_mode_of(state: dict) -> str:
    for ev in state.get("events", []):
        if ev.get("stage") == "parse" and ev.get("status") == "done":
            return ev.get("payload", {}).get("llm_mode", "mock")
    return "mock"


async def _astart(drawing_path: str | None, rfq_path: str | None, mode: str,
                  thread_id: str, request_id: str,
                  on_event: Callable[[StageEvent], None] | None) -> RunResult:
    inputs: dict[str, Any] = {
        "drawing_path": drawing_path or "",
        "rfq_path": rfq_path or "",
        "mode": mode or "auto",
        "thread_id": thread_id,
        "request_id": request_id or "",
        "status": "running",
    }
    ctx = GraphContext(emit=on_event)
    async with open_graph() as g:
        result = await g.ainvoke(inputs, _cfg(thread_id), context=ctx,
                                 durability="sync")
    interrupts = _interrupts_of(result)
    return RunResult(thread_id, result, interrupts,
                     _status_of(result, interrupts), _llm_mode_of(result))


async def _aresume(thread_id: str, answers: dict,
                   on_event: Callable[[StageEvent], None] | None) -> RunResult:
    ctx = GraphContext(emit=on_event)
    async with open_graph() as g:
        result = await g.ainvoke(Command(resume=answers), _cfg(thread_id),
                                 context=ctx, durability="sync")
    interrupts = _interrupts_of(result)
    return RunResult(thread_id, result, interrupts,
                     _status_of(result, interrupts), _llm_mode_of(result))


async def _apending(thread_id: str) -> list[dict]:
    async with open_graph() as g:
        snap = await g.aget_state(_cfg(thread_id))
    out: list[dict] = []
    for task in snap.tasks:
        for iv in task.interrupts:
            payload = getattr(iv, "value", iv)
            if isinstance(payload, dict):
                out.extend(payload.get("questions", []))
    return out


def start(drawing_path: str | None = None, rfq_path: str | None = None,
          mode: str = "auto", thread_id: str | None = None, request_id: str = "",
          on_event: Callable[[StageEvent], None] | None = None) -> RunResult:
    thread_id = thread_id or "qt-" + uuid.uuid4().hex[:12]
    with _lock:
        return asyncio.run(_astart(drawing_path, rfq_path, mode, thread_id,
                                   request_id, on_event))


def resume(thread_id: str, answers: dict,
           on_event: Callable[[StageEvent], None] | None = None) -> RunResult:
    with _lock:
        return asyncio.run(_aresume(thread_id, answers, on_event))


def pending(thread_id: str) -> list[dict]:
    with _lock:
        return asyncio.run(_apending(thread_id))
