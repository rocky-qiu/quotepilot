# Architecture — QuotePilot

## High-level system

```
┌──────────────────────────── Web UI (web/index.html) ────────────────────────────┐
│  Run pipeline · stage timeline · BOM · benchmarks · cost lines · HITL panel        │
└──────────────────────────────┬───────────────────────────────────────────────────┘
                               │ POST /api/run (event replay)  |  POST /api/stream (SSE)
┌──────────────────────────────▼───────────────────────────────────────────────────┐
│            Delivery layer: scripts/serve.py (stdlib)  |  app/main.py (FastAPI)      │
└──────────────────────────────┬───────────────────────────────────────────────────┘
┌──────────────────────────────▼───────────────────────────────────────────────────┐
│                 core/pipeline.py — explicit 6-stage state machine                  │
│  parse → drawing_review → bom → retrieve → cost → draft → [HITL] → finalize       │
└───┬───────────────┬──────────────────┬───────────────────┬───────────────────────┘
    │               │                  │                   │
┌───▼────────┐ ┌────▼─────────┐ ┌──────▼──────────┐ ┌─────▼──────────────┐
│ parsing.py │ │ agents.py     │ │ knowledge.py    │ │ costing.py          │
│ PDF/text   │ │ 3 LLM agents  │ │ RAG + writeback │ │ rules + price tables│
└───────────┘ └────┬──────────┘ └──────┬──────────┘ └─────┬──────────────┘
                   │                   │                  │
            ┌──────▼──────┐     ┌──────▼──────┐    ┌──────▼──────┐
            │ llm.py       │     │ JSONL corpus│    │ CSV + JSON   │
            │ live | mock  │     │ 20 quotes   │    │ price/rules  │
            └─────────────┘     └─────────────┘    └──────────────┘
                                        │
                              ┌─────────▼─────────┐
                              │ store.py (SQLite)  │
                              │ drafts + approvals │
                              └───────────────────┘
```

## LLM and models

| Layer | Prototype | Production (IndustrialMind platform) |
|---|---|---|
| Drawing understanding | Structured markdown + deterministic field extractor | **IM Foundation Model (IM-3.1)** — hybrid object detection + VLM, 15 feature categories, GD&T, 89% extraction accuracy |
| Field extraction / drafting | OpenAI-compatible chat endpoint (`LLM_*` env), temperature 0, JSON mode + repair | Domain fine-tuned model, Pydantic constrained decoding |
| Vision fallback | PyMuPDF text layer (optional) | MinerU for scans/tables/formulas, OCR fallback, 3D CAD views |
| Costing | `core/costing.py` rules | Same: rules + ERP price tables; LLM never computes money |

Both live and mock paths return the **same JSON schema** and pass the same `repair_json()` validation. That is the contract that makes the demo safe.

## Knowledge base

- Prototype: JSONL corpus of 20 historical quotations; deterministic Jaccard token-overlap scoring, top-3 with similarity scores shown in the UI (explainable retrieval).
- Production: hybrid retrieval (BM25 + vector), re-ranking, **parent-chunk backtracking** to keep context complete, versioned documents, and access control per plant (DE/PL/CN).
- **Write-back loop**: `store.approve()` appends the engineer's corrected price to the corpus. Every human decision becomes future evidence. This is the mechanism behind "engineering knowledge never leaves with people".

## Agent orchestration

Prototype: an explicit state machine in `pipeline.py`; each stage emits `StageEvent` consumed by the UI (SSE in the FastAPI variant).

Production (LangGraph-style):

```
START -> parse -> review -> bom -> retrieve -> cost -> draft
                     |         |        |         |
                     +-> retry on schema validation failure
                                        |
                              HITL INTERRUPT (engineer review)
                                        |
                        approve -> finalize + write_back
                        reject  -> back to draft with comment
```

Guardrails: max retries, schema validation per agent, convergence conditions, audit log of every model call, per-tenant API key isolation, PII masking.

## Human-in-the-loop design

| Gate | Who | What |
|---|---|---|
| Drawing review | Manufacturing engineer | Confirm features/tolerances; resolve DFM warnings |
| Cost review | Cost engineer | Verify rates and assumptions; every line has a formula |
| Final approval | Quotation engineer | Adjust unit price, add comment, approve before send |

Status flow in SQLite: `draft → approved → sent`. No path from `draft` to `sent` bypassing the gate.

## Integration with ERP / PLM / MES (production contract)

| System | Direction | Data | Interface |
|---|---|---|---|
| **ERP (SAP)** | read | material prices, supplier lead times, cost centers, historical orders | OData / IDoc, nightly sync into price tables |
| **ERP** | write | approved quotation → sales document draft | OData, idempotent by quote_id |
| **PLM (Teamcenter)** | read | drawing revisions, EBOM/MBOM, ECR/ECN, GD&T | REST + webhook on revision release |
| **MES / historian** | read | realized cycle times, scrap, process parameters | OPC-UA / Kafka → feeds cost model calibration |
| **QMS** | read/write | 8D/CAPA, FMEA, inspection records | REST; ties into AI for Quality |
| **Identity** | — | SSO, per-plant data isolation, audit trail | OAuth2 / SCIM |

All connectors are **adapters outside `core/`** — business logic never depends on a specific customer system. On-premise deployment is supported for German data residency (GDPR / EU AI Act).

## Mapping to IndustrialMind's platform

| Platform capability | Prototype equivalent |
|---|---|
| AI Engineer Platform — 4 virtual engineers | DrawingReview + BOM + Quotation agents |
| Shared engineering knowledge | `knowledge.py` corpus + write-back |
| Human control | HITL approval gate |
| AI for Engineering (RFQ → quote) | the whole pipeline |
| AI Transformation workspace | `docs/ROADMAP.md` rollout phases |
