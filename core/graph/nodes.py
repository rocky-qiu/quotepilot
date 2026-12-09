"""Graph nodes (SPEC v2 §4).

parse -> extract_one x2 (Send) -> validate (HITL1) -> bom -> benchmark
-> costing (fail-closed) -> review (HARD/POLICY) -> ask_commercial_review (HITL2)
-> finalize -> draft_report -> ask_engineer_approval (HITL3) -> export -> END

Every human decision is interrupt()/Command(resume=...) with deterministic
question IDs and an append-only audit row (SPEC S4, S6).

NOTE: no `from __future__ import annotations` here - LangGraph inspects node
signatures at build time and string annotations break Runtime injection.
"""

import hashlib
from pathlib import Path
from typing import Any

from langgraph.types import interrupt
from langgraph.runtime import Runtime

from core import costing, knowledge, llm, store
from core.agents import BOMAgent, QuotationAgent
from core.extract import cross_validator
from core.extract.engines import llm_extract, rules_extract
from core.graph.schemas import GraphContext, QuoteState
from core.parsing import normalize, parse_document
from core.review import registry
from core.review.registry import RuleContext, RuleEngineError
from core.schemas import (BOM, Benchmark, CostLine, DrawingReview, Finding,
                          QuotationDraft, StageEvent)
from core.storage import audit

ROOT = Path(__file__).resolve().parent.parent.parent
SAMPLES = ROOT / "data" / "samples"


# --------------------------------------------------------------------- helpers
def _emit(runtime: Runtime[GraphContext], stage: str, status: str, message: str,
          payload: dict | None = None) -> dict:
    ev = StageEvent(stage=stage, status=status, message=message, payload=payload or {})
    if runtime.context and runtime.context.emit:
        runtime.context.emit(ev)
    return {"events": [ev.model_dump()]}


def _audit(runtime: Runtime[GraphContext], state: QuoteState, kind: str, detail: dict):
    if runtime.context and runtime.context.audit_enabled:
        audit.append(kind, runtime.context.actor, state.get("thread_id", ""),
                     state.get("quote_id", ""), detail)


def _degradation_finding(reason: str) -> dict:
    return Finding(rule_id="LLM_DEGRADED", layer="POLICY", verdict="WARN",
                   overridable=False, policy_ref="OPS-LLM-01",
                   message=f"Live LLM unreachable, degraded to offline extraction ({reason})",
                   remediation="Check LLM_BASE_URL/LLM_API_KEY; offline results are deterministic.",
                   input_refs=["llm"]).model_dump()


def _consume_degraded(runtime: Runtime[GraphContext], stage: str) -> dict:
    """SPEC S8: live->mock degradation becomes a Finding AND a timeline warning."""
    reason = llm.consume_degraded()
    if not reason:
        return {}
    upd = _emit(runtime, stage, "warning",
                f"Live LLM unreachable, degraded to offline extraction ({reason})")
    upd["findings"] = [_degradation_finding(reason)]
    return upd


def _merge(*updates: dict) -> dict:
    out: dict[str, Any] = {}
    for u in updates:
        for k, v in u.items():
            if k in ("events", "findings"):
                out.setdefault(k, []).extend(v)
            else:
                out[k] = v
    return out


# ----------------------------------------------------------------------- nodes
def parse(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    drawing_path = Path(state.get("drawing_path") or SAMPLES / "drawing_GB-2200.md")
    rfq_path = Path(state.get("rfq_path") or SAMPLES / "rfq_PM-2026-0412.md")
    with llm.use_mode(state.get("mode")):
        used_mode = llm.mode()
        upd = _emit(runtime, "parse", "running", "Parsing RFQ and engineering drawing")
        texts, hashes = {}, {}
        for kind, p in (("drawing", drawing_path), ("rfq", rfq_path)):
            raw = parse_document(p)
            texts[kind] = normalize(raw)
            hashes[kind] = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        upd = _merge(upd, _emit(runtime, "parse", "done",
                                f"Parsed {len(texts['drawing'])} + {len(texts['rfq'])} chars",
                                {"llm_mode": used_mode}))
    upd.update({"texts": texts, "file_hashes": hashes, "stage": "parse",
                "status": "running"})
    return upd


def fanout(state: QuoteState):
    """SPEC S1: Send-parallel dual-path extraction, one node per input file."""
    from langgraph.types import Send
    return [Send("extract_one", {"kind": k, "text": t, "mode": state.get("mode", "auto")})
            for k, t in state["texts"].items()]


def extract_one(state: dict, runtime: Runtime[GraphContext]) -> dict:
    """Both engines read the same file; results merge via add-reducers."""
    kind, text = state["kind"], state["text"]
    upd = _emit(runtime, "extract", "running", f"Dual-path extraction on {kind}")
    a = rules_extract(text)
    with llm.use_mode(state.get("mode")):
        b = llm_extract(text)
        deg = _consume_degraded(runtime, "extract")
    n_a, n_b = len([k for k in a if not k.startswith("_")]), len([k for k in b if not k.startswith("_")])
    upd = _merge(upd, deg,
                 _emit(runtime, "extract", "done", f"{kind}: rules {n_a} fields | llm {n_b} fields"))
    upd["extracted_a"] = [{"kind": kind, "fields": a}]
    upd["extracted_b"] = [{"kind": kind, "fields": b}]
    return upd


def validate(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    """Cross-validate paths per field (SPEC S2). Questions are parked in state;
    ask_field_confirm owns the interrupt - no pre-interrupt emits there, so a
    resume never double-emits."""
    upd = _emit(runtime, "drawing_review", "running",
                "Cross-validating extraction paths (no auto-arbitration)")
    path_a = {e["kind"]: e["fields"] for e in state.get("extracted_a", [])}
    path_b = {e["kind"]: e["fields"] for e in state.get("extracted_b", [])}
    findings, merged = cross_validator.validate(path_a, path_b)
    questions = cross_validator.questions_for(findings)
    if questions:
        upd = _merge(upd, _emit(runtime, "drawing_review", "warning",
                                f"{len(questions)} extraction conflict(s) need engineer input"))
    upd.update({"extract_findings": [f.model_dump() for f in findings],
                "merged": merged, "field_questions": questions,
                "stage": "drawing_review"})
    return upd


def ask_field_confirm(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    """HITL1: critical CONFLICT / SINGLE_PATH / BOTH_NULL / LOW_CONFIDENCE fields
    are emptied and answered by the engineer. Pure interrupt node: no side
    effects before interrupt(), so re-execution on resume is idempotent."""
    questions = state.get("field_questions") or []
    if state.get("fields_confirmed"):
        return {}
    if not questions:
        return _assemble_review(state, runtime, state["merged"])
    answers = interrupt({"kind": "field_confirm", "questions": questions})
    merged = cross_validator.apply_answers(state["merged"], answers)
    _audit(runtime, state, "field_confirm",
           {"answers": answers, "questions": [q["id"] for q in questions]})
    upd = _emit(runtime, "drawing_review", "done",
                f"Engineer resolved {len(answers or {})} field(s)")
    upd["resolved_answers"] = [{"question_id": qid} for qid in (answers or {})]
    upd["fields_confirmed"] = True
    upd["field_questions"] = []
    upd.update(_assemble_review(state, runtime, merged, emit=False))
    return upd


def _assemble_review(state: QuoteState, runtime: Runtime[GraphContext],
                     merged: dict, emit: bool = True) -> dict:
    """Build DrawingReview + commercial dicts from the cross-validated merge."""
    path_a = {e["kind"]: e["fields"] for e in state.get("extracted_a", [])}
    path_b = {e["kind"]: e["fields"] for e in state.get("extracted_b", [])}
    a_drw, b_drw = path_a.get("drawing", {}), path_b.get("drawing", {})
    review = DrawingReview(
        part_number=str(merged.get("part_number") or ""),
        part_name=str(merged.get("part_name") or ""),
        material=str(merged.get("material") or ""),
        quantity=int(merged.get("quantity") or 0),
        features=b_drw.get("features") or a_drw.get("features") or [],
        tolerances=b_drw.get("tolerances") or a_drw.get("tolerances") or [],
        heat_treatment=str(a_drw.get("heat_treatment") or b_drw.get("heat_treatment") or ""),
        surface_finish=str(a_drw.get("surface_finish") or b_drw.get("surface_finish") or ""),
        warnings=list(b_drw.get("warnings") or []),
        evidence=list(b_drw.get("evidence") or []),
    )
    commercial = {
        "customer": merged.get("customer") or "PrecisionMotion GmbH",
        "target_price": merged.get("target_price"),
        "lead_time": merged.get("lead_time") or "",
        "rfq_no": merged.get("rfq_no") or "",
    }
    upd: dict[str, Any] = {"merged": merged, "review": review.model_dump(),
                           "commercial": commercial}
    if emit:
        conflicts = [f for f in state.get("extract_findings", []) if f.get("outcome") == "CONFLICT"]
        upd = _merge(upd, _emit(runtime, "drawing_review", "done",
                                f"{review.part_number or '?'} | {len(review.features)} features | "
                                f"{len(review.warnings)} warnings | {len(conflicts)} conflicts",
                                review.model_dump()))
    return upd


def bom(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    upd = _emit(runtime, "bom", "running", "Agent 2/3 BOM Generation: structuring materials")
    review = DrawingReview(**state["review"])
    with llm.use_mode(state.get("mode")):
        bom_obj = BOMAgent().run(review, state["texts"]["drawing"])
        deg = _consume_degraded(runtime, "bom")
    upd = _merge(upd, deg, _emit(runtime, "bom", "done",
                                 f"{len(bom_obj.items)} line items", bom_obj.model_dump()))
    upd["bom"] = bom_obj.model_dump()
    return upd


def benchmark(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    upd = _emit(runtime, "retrieve", "running",
                "Knowledge Search: retrieving historical quote benchmarks")
    review = state["review"]
    hits = knowledge.search(f"{review['part_name']} {review['material']} "
                            + " ".join(review["features"]))
    upd = _merge(upd, _emit(runtime, "retrieve", "done", f"{len(hits)} comparable quotes",
                            {"items": [h.model_dump() for h in hits]}))
    upd["benchmarks"] = [h.model_dump() for h in hits]
    return upd


def costing_node(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    """Fail-closed (SPEC S3): a costing exception fails the run BEFORE any side effect."""
    upd = _emit(runtime, "cost", "running", "Rule engine: auditable cost breakdown (no LLM arithmetic)")
    review = DrawingReview(**state["review"])
    bom_obj = BOM(**state["bom"])
    try:
        lines = costing.compute(bom_obj, review, review.quantity)
        total = costing.total(lines)
    except Exception as exc:
        finding = Finding(rule_id="COST_ENGINE_ERROR", layer="HARD", verdict="FAIL",
                          overridable=False, policy_ref="ENG-COST-01",
                          message=f"Cost engine failed: {type(exc).__name__}: {exc}",
                          remediation="Fix the rule/price data and re-run; nothing was saved.",
                          input_refs=["costing"]).model_dump()
        upd = _merge(upd, _emit(runtime, "cost", "error", f"Cost engine failed: {exc}"))
        upd.update({"status": "failed", "errors": [finding["message"]],
                    "findings": [finding]})
        return upd
    unit = round(total / max(review.quantity, 1), 2)
    upd = _merge(upd, _emit(runtime, "cost", "done", f"Total {total:,.2f} EUR",
                            {"lines": [c.model_dump() for c in lines]}))
    upd.update({"cost_lines": [c.model_dump() for c in lines],
                "total_eur": total, "unit_price_eur": unit})
    return upd


def review_node(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    """HARD/POLICY rule engine (SPEC S3). HARD FAIL -> run failed, no release."""
    upd = _emit(runtime, "review", "running", "Rule engine: engineering HARD rules + commercial POLICY rules")
    path_a = {e["kind"]: e["fields"] for e in state.get("extracted_a", [])}
    ctx = RuleContext(
        review=DrawingReview(**state["review"]),
        commercial=state.get("commercial", {}),
        doc_part_numbers={"drawing": path_a.get("drawing", {}).get("part_number"),
                          "rfq": path_a.get("rfq", {}).get("part_number")},
        bom=BOM(**state["bom"]),
        benchmarks=[Benchmark(**b) for b in state.get("benchmarks", [])],
        cost_lines=[CostLine(**c) for c in state.get("cost_lines", [])],
        total_eur=state.get("total_eur", 0.0),
        unit_price_eur=state.get("unit_price_eur", 0.0),
        manual_edits=state.get("manual_edits", []),
    )
    # A field confirmed by the engineer in HITL1 has human authority: the
    # identity-mismatch rule is satisfied by that adjudication.
    confirmed_pn = any(a.get("question_id") == "field:part_number"
                       for a in state.get("resolved_answers", []))
    try:
        found = registry.run(ctx)
    except RuleEngineError as exc:
        finding = Finding(rule_id="RULE_ENGINE_ERROR", layer="HARD", verdict="FAIL",
                          overridable=False, policy_ref="OPS-RE-01",
                          message=f"Review engine error (fail-closed): {exc}",
                          remediation="Fix the failing rule; nothing was saved.",
                          input_refs=["review"]).model_dump()
        upd = _merge(upd, _emit(runtime, "review", "error", f"Rule engine failed: {exc}"))
        upd.update({"status": "failed", "errors": [finding["message"]],
                    "findings": [finding]})
        return upd
    if confirmed_pn:
        found = [f for f in found if f.rule_id != "PART_NUMBER_MISMATCH"]
    hard_fails = [f for f in found if f.layer == "HARD" and f.verdict == "FAIL"]
    policy_hits = [f for f in found if f.layer == "POLICY"]
    status_msg = (f"{len(hard_fails)} hard fail(s), {len(policy_hits)} policy finding(s)")
    upd = _merge(upd, _emit(runtime, "review", "warning" if hard_fails else "done",
                            status_msg, {"findings": [f.model_dump() for f in found]}))
    upd["findings"] = [f.model_dump() for f in found]
    policy_questions = [{"id": f"policy:{f.rule_id}", "kind": "commercial_review",
                         "rule_id": f.rule_id, "message": f.message,
                         "evidence": f.evidence, "policy_ref": f.policy_ref,
                         "options": ["confirm", "drop_item"]}
                        for f in policy_hits if f.verdict == "FAIL"]
    upd["policy_questions"] = policy_questions
    if policy_questions:
        upd = _merge(upd, _emit(runtime, "review", "warning",
                                f"{len(policy_questions)} commercial policy issue(s) "
                                f"await engineer decision"))
    if hard_fails:
        upd["status"] = "failed"
        upd["errors"] = [f.message for f in hard_fails]
    return upd


def ask_commercial_review(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    """HITL2 (SPEC S4): pending POLICY FAILs need an explicit engineer decision.
    Pure interrupt node: the notification was emitted by the review node."""
    questions = state.get("policy_questions") or []
    if state.get("commercial_done") or not questions:
        return {"commercial_done": True}
    answers = interrupt({"kind": "commercial_review", "questions": questions})

    overrides, dropped, edits = [], [], []
    new_state_updates: dict[str, Any] = {}
    for q in questions:
        ans = (answers or {}).get(q["id"], {})
        action = ans.get("action", "confirm")
        reason = ans.get("reason", "")
        if action == "drop_item" and ans.get("item_no") is not None:
            item_no = int(ans["item_no"])
            bom_dict = state["bom"]
            kept = [it for it in bom_dict["items"] if it["item_no"] != item_no]
            dropped = [it for it in bom_dict["items"] if it["item_no"] == item_no]
            if dropped:
                bom_dict = dict(bom_dict, items=kept)
                review = DrawingReview(**state["review"])
                lines = costing.compute(BOM(**bom_dict), review, review.quantity)
                total = costing.total(lines)
                new_state_updates = {"bom": bom_dict,
                                     "cost_lines": [c.model_dump() for c in lines],
                                     "total_eur": total,
                                     "unit_price_eur": round(total / max(review.quantity, 1), 2)}
                edits.append({"item_no": item_no, "action": "drop_item",
                              "rule_id": q["rule_id"]})
        overrides.append({"rule_id": q["rule_id"], "action": action,
                          "by": (runtime.context.actor if runtime.context else "engineer"),
                          "reason": reason})
    _audit(runtime, state, "commercial_review", {"answers": answers})
    upd = _emit(runtime, "review", "done",
                f"Engineer decided on {len(overrides)} policy finding(s)")
    upd.update({"overrides": overrides, "commercial_done": True,
                "manual_edits": edits, "policy_questions": []})
    upd.update(new_state_updates)
    if dropped:
        upd["dropped_items"] = dropped
    return upd


def finalize(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    """Assemble + persist the draft. LLM writes assumptions, never prices (D5)."""
    upd = _emit(runtime, "draft", "running", "Agent 3/3 Quotation: drafting with assumptions")
    review = DrawingReview(**state["review"])
    bom_obj = BOM(**state["bom"])
    benchmarks = [Benchmark(**b) for b in state.get("benchmarks", [])]
    lines = [CostLine(**c) for c in state.get("cost_lines", [])]
    with llm.use_mode(state.get("mode")):
        assumptions = QuotationAgent().run(review, bom_obj, benchmarks, lines)
        deg = _consume_degraded(runtime, "draft")
    commercial = state.get("commercial", {})
    draft = QuotationDraft(
        quote_id=store.new_id(),
        customer=commercial.get("customer") or "PrecisionMotion GmbH",
        part_number=review.part_number,
        part_name=review.part_name,
        quantity=review.quantity,
        review=review,
        bom=bom_obj,
        benchmarks=benchmarks,
        cost_lines=lines,
        total_eur=state.get("total_eur", 0.0),
        unit_price_eur=state.get("unit_price_eur", 0.0),
        assumptions=assumptions,
    )
    store.save(draft)  # draft persisted before approval (v1 contract)
    upd = _merge(upd, deg, _emit(runtime, "draft", "done",
                                 f"Draft {draft.quote_id} awaiting engineer approval",
                                 draft.model_dump()))
    upd.update({"quote_id": draft.quote_id, "draft": draft.model_dump(),
                "assumptions": assumptions, "status": "awaiting_approval",
                "stage": "draft"})
    return upd


def draft_report(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    overridden = {o["rule_id"]: o for o in state.get("overrides", [])}
    findings = []
    for f in state.get("findings", []):
        f = dict(f)
        o = overridden.get(f.get("rule_id"))
        if o and f.get("layer") == "POLICY":
            f.update({"overridden": True, "override_by": o.get("by", ""),
                      "override_reason": o.get("reason", "")})
        findings.append(f)
    reasons: list[str] = []
    reasons.extend(state.get("review", {}).get("warnings", []))
    reasons.extend(f["message"] for f in findings
                   if f.get("layer") == "POLICY" and f.get("verdict") in ("WARN", "FAIL"))
    reasons.extend(f"manual edit: item {e.get('item_no')} {e.get('action')}"
                   for e in state.get("manual_edits", []))
    report = {"quote_id": state.get("quote_id", ""), "status": state.get("status", ""),
              "findings": findings, "review_reasons": reasons,
              "file_hashes": state.get("file_hashes", {})}
    upd: dict[str, Any] = {"report": report, "review_reasons": reasons,
                           "stage": "report"}
    if state.get("status") != "failed" and reasons:
        upd = _merge(upd, _emit(runtime, "approve", "running",
                                f"Awaiting engineer approval for "
                                f"{state.get('quote_id', '')} ({len(reasons)} review reason(s))"))
    return upd


def ask_engineer_approval(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    """HITL3: the accountable engineer signs off (or rejects) the draft.
    Pure interrupt node: draft_report already emitted the awaiting event."""
    draft = dict(state["draft"])
    question = {"id": "approval:engineer", "kind": "engineer_approval",
                "quote_id": draft["quote_id"],
                "unit_price_eur": draft["unit_price_eur"],
                "total_eur": draft["total_eur"],
                "review_reasons": state.get("review_reasons", [])}
    answers = interrupt({"kind": "engineer_approval", "questions": [question]})
    payload = (answers or {}).get("approval:engineer", answers or {})
    approved = bool(payload.get("approve", True))
    comment = payload.get("comment", "")
    price = payload.get("unit_price")

    edits = []
    if approved and price is not None and float(price) != draft["unit_price_eur"]:
        edits.append({"field": "unit_price_eur", "before": draft["unit_price_eur"],
                      "after": float(price)})
        _audit(runtime, state, "price_edit",
               {"before": draft["unit_price_eur"], "after": float(price)})
    draft["status"] = "approved" if approved else "rejected"
    draft["engineer_comment"] = comment
    _audit(runtime, state, "engineer_approval",
           {"approved": approved, "unit_price": price, "comment": comment})
    upd = _emit(runtime, "approve", "done",
                f"Engineer {'approved' if approved else 'rejected'} "
                f"{draft['quote_id']}")
    upd.update({"draft": draft, "manual_edits": edits,
                "status": "approved" if approved else "rejected"})
    return upd


def export(state: QuoteState, runtime: Runtime[GraphContext]) -> dict:
    """Persist outputs + knowledge write-back (SPEC: no real ERP export)."""
    from core.report import render_md
    import json

    draft = dict(state["draft"])
    quote_id = draft["quote_id"]
    store.save_dict(draft)
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    payload = dict(draft)
    payload["findings"] = state.get("report", {}).get("findings", state.get("findings", []))
    (out / f"{quote_id}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (out / f"{quote_id}.md").write_text(render_md(payload), encoding="utf-8")

    if draft.get("status") == "approved":
        edits = state.get("manual_edits", [])
        price = next((e["after"] for e in edits if e.get("field") == "unit_price_eur"),
                     draft["unit_price_eur"])
        knowledge.write_back({
            "quote_id": quote_id,
            "part_number": draft["part_number"],
            "description": draft["part_name"],
            "material": draft["review"]["material"],
            "process": " ".join(costing.select_processes(DrawingReview(**state["review"]))),
            "unit_price_eur": float(price),
            "note": draft.get("engineer_comment") or "approved in HITL review panel",
            "origin": "engineer_approved",
        })
    _audit(runtime, state, "run_completed", {"status": draft.get("status")})
    upd = _emit(runtime, "export", "done",
                f"Exported out/{quote_id}.json + .md"
                + (" | knowledge write-back" if draft.get("status") == "approved" else ""))
    upd.update({"status": "completed", "stage": "export"})
    return upd
