# SPEC — QuotePilot v2: LangGraph Orchestration Upgrade (port from ReimbursementAgent)

> **中文摘要**：v2 是一次重大架构升级——把手写 `pipeline.py` 状态机替换为 **LangGraph 显式状态机**，并从差旅报销 Agent（`D:\ReimbursementAgent`，2026-12-07 已通读其源码与架构文档）移植 8 个生产级设计点：
> ① 双路抽取 + 字段级交叉校验五态（CONFLICT 不自动仲裁 → 转人工）；② HARD/POLICY 两层可解释 Finding 规则引擎（fail-closed）；③ 三类 HITL 中断（字段确认 / 商务复核 / 工程师审批）+ checkpoint 断点恢复；④ 幂等（文件 sha256 查重 + request_id）；⑤ append-only 审计日志；⑥ Send 并行扇出 + add reducer 汇聚；⑦ GraphContext 依赖注入（运行依赖不进 checkpoint）；⑧ 显式 mock provider 纪律（缺凭据报错，不静默造假数据）。
> **代价**：`core/` 不再 stdlib-only；Python 最低版本升到 3.10+；schemas 从 dataclasses 迁到 pydantic v2。成本引擎、i18n、样例、模式配置全部保留。**先确认本 spec 再动代码。**

- **Date**: 2026-12-07
- **Status**: SHIPPED (2026-12-07) — all P0–P3 delivered, 47 tests green, verify.py PASS
- **Supersedes**: v1 spec (2026-12-06, all items DONE, kept as record in Appendix A)

---

## 1. Why now

The v1 spec explicitly deferred LangGraph as *"production path only"* (§3 non-goals). This upgrade **is that production step**, using ReimbursementAgent as the proven reference implementation (same DashScope LLM, same mock/live discipline, already reviewed in depth).

Interview narrative upgrade: v1 says *"spec-first, tests as guardrail"*; v2 adds *"explicit orchestration: interrupt/resume HITL, fail-closed rule engine, idempotency — the difference between a demo and a deployable agent"*.

## 2. Source design inventory → target mapping

| # | ReimbursementAgent design point | QuotePilot v2 equivalent | Priority |
|---|---|---|---|
| S1 | `StateGraph` + `Send` fan-out + `add`-reducer channels (`graph/builder.py`, `state.py`) | `core/graph/builder.py`: `extract_one` Send-parallel over drawing + RFQ files; results merge via reducer | P0 |
| S2 | Dual-path extraction + field-level cross-validation, 5 outcomes `AGREE/CONFLICT/LOW_CONFIDENCE/SINGLE_PATH/BOTH_NULL`, **no auto-arbitration** (`extract/cross_validator.py`) | Rule-based extractor (mock regex) **and** LLM extractor (live) run as two paths; critical fields compared per-field; CONFLICT empties the field and interrupts for human input | P0 |
| S3 | Two-layer Finding model: HARD (no override) vs POLICY (confirmable warning), registry decorators, fail-closed engine (`compliance/registry.py`, `schemas.Finding`) | `core/review/` rule registry: engineering-hard rules vs commercial-policy rules; engine exception → whole run FAILED before any side effect | P1 |
| S4 | Three HITL interrupts + `interrupt()/Command(resume=...)` + checkpoint durability="sync" + deterministic question IDs (`nodes.py`, `service.py`) | ① field confirm (extraction conflicts) ② commercial review (POLICY FAIL: drop BOM line or confirm-with-warning) ③ engineer approval (existing approve, upgraded to resumable interrupt) | P1 |
| S5 | Idempotency: file-level sha256 dedupe + request-level `(tenant, request_id)` + content hash | Upload dedupe by sha256; `POST /api/run` with `request_id` returns existing quote instead of re-running | P2 |
| S6 | Append-only `audit_log` (HITL answers, finance reviews, drops) | `out/audit.jsonl` append-only: every HITL answer, override, price edit with actor + before/after | P2 |
| S7 | `GraphContext(object_store, db)` — runtime deps injected per-call, never into checkpoint | `GraphContext(store, knowledge)`; checkpoint serde allowlist for domain models | P0 |
| S8 | Mock provider discipline: missing credentials → hard error, deterministic mock only when explicit | Already 80% present (llm.py mock/live/degrade); upgrade: degradation emits a Finding, not just a timeline warning | P0 |

## 3. Architecture decisions & trade-offs (must accept before coding)

| ID | Decision | Trade-off accepted |
|---|---|---|
| D1 | `langgraph` + `langgraph-checkpoint-sqlite` + `pydantic v2` become **real dependencies** | `core/` is no longer stdlib-only; README quick-start changes from "zero deps" to "pip install -r requirements.txt" |
| D2 | **Python ≥ 3.10** required (LangGraph minimum) | Drops the 3.8.6 compat verified in v1; user's `C:\Program Files\python` (3.8.6) can no longer run it — README must say so |
| D3 | `core/schemas.py` dataclasses → **pydantic v2 models** | Rewrite; money stays `Decimal`, serialized as str in checkpoints |
| D4 | Checkpoint = `AsyncSqliteSaver` (single instance) + `asyncio.Lock` thread lock | Postgres/Redis multi-instance documented only, not built |
| D5 | LLM boundary unchanged — **LLM never computes money**; `core/costing.py` untouched | — |
| D6 | Offline mock run must work with deps installed but **no network, no API key** | Demo safety preserved; live mode opt-in via `.env` as today |

## 4. Target graph

```
START → parse ──→ extract_one ×2 (Send: drawing, rfq) ──→ ask_field_confirm ──→ bom
                (format detect + sha dedupe)   (add-reducer merge)   (HITL① if CONFLICT/LOW_CONF/SINGLE_PATH)
  → benchmark → costing (fail-closed) → review (HARD → POLICY)
  → ask_commercial_review (HITL②, only if POLICY FAIL pending) → finalize
  → draft_report → ask_engineer_approval (HITL③, only if review_reasons non-empty)
  → export (quote JSON/MD + knowledge write-back) → END
```

Conditional edges mirror the reimbursement graph: fail-closed cost/review errors short-circuit to `draft_report` with status FAILED; no-POLICY-fail path skips HITL②; clean quotes skip HITL③.

## 5. Domain model changes

**New `Finding`** (ported verbatim semantics): `rule_id, layer(HARD|POLICY), verdict(PASS|WARN|FAIL), overridable, allowed_override_roles, policy_ref, message, evidence, remediation, input_refs, override_by/reason/overridden`.

**Dual-path extraction + cross-validation** (`core/extract/cross_validator.py`), per-field policy:

| Field | Mode | Critical | Normalizer |
|---|---|---|---|
| part_number | exact | yes | id |
| material | exact | yes | material alias |
| quantity | numeric | yes | int |
| target_price | numeric ±0.01 | yes | amount |
| delivery_date | exact | yes | date |
| part_name | fuzzy ≥0.90 | no | text |
| tolerances | fuzzy ≥0.85 | no | text |

**QuoteState** (TypedDict): input files; `extracted/extract_findings/errors` as `add` channels; `review/bom/benchmarks/cost_lines/draft` last-value; `dropped_items` custom merge reducer; `resolved_answers`, `manual_edits`; `policy_warnings`, `review_reasons`; `report`, `status`, `stage`.

## 6. Rule catalog (quoting domain)

**HARD (no override, blocks release):**
- `PART_NUMBER_MISMATCH` — drawing part no ≠ RFQ part no (extends the v1 GB-2202 guardrail)
- `MATERIAL_UNKNOWN` — material not in price table (current silent 3.20 fallback becomes a hard stop)
- `QUANTITY_MISSING` / `CRITICAL_DIMENSION_MISSING`
- `COST_ENGINE_ERROR` — fail-closed on costing exception

**POLICY (confirmable, rides as warning):**
- `TARGET_BELOW_COST` — customer target < computed unit price (the SM-1100 story, now a first-class rule)
- `MARGIN_BELOW_FLOOR`, `NO_SIMILAR_BENCHMARK`, `TIGHT_LEAD_TIME`, `MANUAL_EDIT`

`review_reasons` = confirmed policy warnings + warns + manual edits → drives HITL③.

## 7. Keep vs replace

| Keep (untouched) | Replace |
|---|---|
| `core/costing.py` deterministic engine | `core/pipeline.py` → `core/graph/{builder,state,nodes,schemas}.py` |
| `core/llm.py` mock/live/degrade | dataclasses `core/schemas.py` → pydantic v2 |
| i18n (`web/i18n.json`) | `core/agents.py` → node-internal extractors (dual-path) |
| samples (md + PDF), `make_samples.py` | `core/store.py` → `core/storage/` (audit + idempotency + dedupe) |
| mode config (auto/mock/live) | HITL approve endpoint → interrupt/resume with `thread_id` |
| 26 existing tests (must stay green) | SSE/event replay → graph `astream` updates/values |

## 8. Server/API changes

- `POST /api/run` → `{thread_id, status, interrupted, draft?}` (runs until first interrupt or END)
- `GET  /api/pending?thread_id=…` → open HITL questions (deterministic question IDs)
- `POST /api/answer` → resume with `Command(resume=…)`; validated against pending payload (role-less single-engineer demo, documented)
- Both `scripts/serve.py` and `app/main.py` keep identical contracts; upload endpoint unchanged.

## 9. Scope & acceptance

**P0 — graph core**: schemas/state/builder/nodes; dual-path extraction + cross-validator; SQLite checkpoint; fail-closed costing. *Tests*: cross-validation 5 outcomes; interrupt→resume round-trip; mock pipeline result equals v1 numbers (GB-2200 7,481.01 / SM-1100 29.50 / AC-3050 40.86).

**P1 — review engine + HITL②**: HARD/POLICY registry; findings rendered in draft JSON/MD + web review panel; commercial-review interrupt.

**P2 — idempotency + audit + API**: sha256 upload dedupe; request_id idempotency; `audit.jsonl`; pending/answer endpoints; UI pending list + answer form.

**P3 — packaging**: `verify.py` runs the new graph on all 3 samples; README/DEMO_SCRIPT updated (3.10+ requirement, new deps, HITL resume demo); all tests green (26 old + new).

## 10. Explicit non-goals

- No OCR/vision path (samples have clean text layers; documented as production Path-A).
- No Redis/Postgres multi-instance, no auth/roles (single-engineer demo), no A2A.
- No real ERP export (`export` = file output + knowledge write-back).
- No new LLM agents; LLM still only: extraction path B, BOM drafting fallback, assumption text.
- No frontend framework; UI only gains pending/answer controls.

## 11. Risks

| Risk | Mitigation |
|---|---|
| langgraph install slow in CN | aliyun mirror (proven in v1); pin versions in requirements |
| User's default python is 3.8.6 | README + start.bat prefer WorkBuddy 3.13; clear error on <3.10 |
| Checkpoint serde allowlist drift | test: full interrupt/resume round-trip on real models |
| Number regression vs v1 | acceptance pins exact EUR amounts for all 3 samples |
| Demo without network | D6 acceptance: mock run green with deps installed, `.env` absent |

## 12. Definition of done

1. `python scripts/verify.py` → 3 samples through LangGraph, amounts identical to v1.
2. Dual-path conflict demo: corrupt one field in a sample → HITL① interrupts → answer via API → run completes, audit row written.
3. POLICY FAIL (SM-1100 target 22.50 < cost 29.50) → HITL② → confirm-with-warning → HITL③ engineer approval → export + knowledge write-back.
4. Kill process between interrupts → restart → resume from checkpoint works.
5. All tests green on Python 3.13; README updated.

---

## Appendix A — v1 spec (2026-12-06, all DONE)

Refactor scope shipped 2026-12-06: PDF samples via reportlab (3 part families + RFQs), CLI PDF end-to-end, web upload + path-traversal guard, `verify.py`, evidence-based process selection, Python 3.8/3.13 dual-version tests, live-LLM degradation, extraction guardrail, mode selector, `start.bat`. GitHub: `rocky-qiu/quotepilot` @ 6df629b.
