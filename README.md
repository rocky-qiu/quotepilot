# QuotePilot — AI RFQ-to-Quote Pipeline

> Working prototype for the IndustrialMind.ai **Solution Design Challenge** (Option B — Vibe Coding Prototype).
> Customer case: **PrecisionMotion GmbH** (Germany, 2,500 employees, 150 engineers, plants in DE/PL/CN).

**One line:** upload an RFQ + engineering drawing → a **LangGraph state machine** with dual-path extraction, cross-validation, a fail-closed rule engine and three HITL interrupt gates produces a costed quotation **draft** → an engineer resolves conflicts, confirms policy exceptions and approves → the decision is audited and written back into the engineering knowledge base.

```
RFQ + Drawing
   -> parse                  text layer (md / PDF via PyMuPDF) + sha256
   -> extract_one x2         Send-parallel DUAL-PATH extraction (rules + LLM reader)
   -> cross-validate         per-field 5 outcomes; CONFLICT is never auto-arbitrated
   -> [HITL1] field confirm  engineer adjudicates identity/quantity conflicts
   -> BOM -> Knowledge Search (RAG) -> Cost Engine (NO LLM arithmetic)
   -> review                 HARD rules (block) + POLICY rules (confirmable)
   -> [HITL2] commercial     e.g. TARGET_BELOW_COST: confirm or drop BOM line
   -> draft report           findings + review reasons, fully auditable
   -> [HITL3] engineer gate  adjust price, comment, approve  (checkpoint-resumable)
   -> export                 quote JSON/MD + knowledge write-back + audit row
```

Every state transition is checkpointed (SQLite, `durability="sync"`): kill the process between gates, restart, resume by `thread_id`. Every HITL answer is an append-only row in `out/audit.jsonl`.

## Why this scope

The assignment allows "one or more" of five agents. This prototype deliberately covers **one end-to-end chain** instead of five shallow demos. It maps directly to PrecisionMotion's largest number (15,000 RFQs/year) and to IndustrialMind's flagship **AI for Engineering** workflow (drawing → BOM → cost → quotation, "10 days → under 1 day" case).

## Quick start

**Requires Python ≥ 3.10** (LangGraph minimum) and `pip install -r requirements.txt`. Use `-i https://mirrors.aliyun.com/pypi/simple/` if PyPI is slow.

**Windows one-click**: double-click `start.bat` in this folder. It picks a suitable interpreter (WorkBuddy 3.13 → PATH python → `py -3`), starts the web server and opens `http://127.0.0.1:8765` automatically. If the port is already in use, it just opens the browser. Ctrl+C stops the server.

```bash
cd quotepilot
pip install -r requirements.txt
python scripts/demo_cli.py                 # terminal: full graph run + out/*.json + out/*.md
python scripts/demo_cli.py --approve 63.50 --comment "Aligned with H-2026-0022"
python scripts/verify.py                   # acceptance: 3 samples x (md + pdf), pass/fail table
python -m unittest discover -s tests -v    # 47 tests: graph, cross-validation, HITL resume, rules, idempotency
python scripts/serve.py                    # web UI: http://127.0.0.1:8765
```

No API key is required — the whole graph runs offline in `mock` mode (demo safety net). Test runners never load `.env`: unit tests never make billable API calls.

### Sample data (fictional, PrecisionMotion-shaped)

Three part families matching the customer's product lines — gearbox, servo motor, actuator:

| Part | Drawing / RFQ | Qty | Material |
|---|---|---|---|
| GB-2200 | Gearbox output shaft | 120 | 42CrMo4 |
| SM-1100 | Servo motor mounting flange | 400 | C45 |
| AC-3050 | Actuator lead screw nut | 60 | CuSn12 |

Each exists as `.md` (zero-dependency path) and as a generated `.pdf` with a clean text layer. Regenerate the PDFs with:

```bash
pip install reportlab pymupdf   # optional, samples tooling only
python scripts/make_samples.py
python scripts/demo_cli.py --drawing data/samples/drawing_GB-2200.pdf --rfq data/samples/rfq_PM-2026-0412.pdf
```

`data/samples/web_reference/` holds a few public real-world RFQ/drawing PDFs (sources listed in its README) used as realism references and parsing smoke tests — they are not PrecisionMotion data.

## UI language — configurable (zh / en)

The web UI ships with **Simplified Chinese + English**. Localisation lives in the presentation layer only; `core/` stays language-agnostic.

| Priority | How to set | Example |
|---|---|---|
| 1 (highest) | URL query | `http://127.0.0.1:8765/?lang=en` |
| 2 | UI switch (top-right `中 / EN`), persisted in `localStorage` | click the button |
| 3 | Environment variable | `QUOTEPILOT_LANG=en python scripts/serve.py` |
| 4 (default) | `config.json` → `default_lang` | `"default_lang": "zh"` |

```jsonc
// config.json
{
  "default_lang": "zh",
  "fallback_lang": "en",
  "available_langs": ["zh", "en"],   // controls switch buttons + order
  "lang_source": "web/i18n.json"
}
```

`web/i18n.json` holds `langs` (labels), `ui` (all static strings), `stages` (timeline labels), `events` (localised stage messages with `{placeholders}`), `tables` (column headers) and `terms` (phrase overrides for agent output). Both servers expose it at `GET /api/config`; the browser switches language **without reloading** and re-renders the current result.

**To add a language:** clone a block under each of the five sections in `web/i18n.json`, register its label under `langs`, then append its code to `available_langs`. `tests/test_i18n.py` fails if any section has missing keys or mismatched placeholders.

Design boundary worth defending in the interview: engineering data (material grades like `42CrMo4`, part numbers, GD&T notes, cost formulas) stays in the original source language — that is what actually arrives from ERP/PLM. Only UI chrome and known sample phrases are translated; unknown phrases are shown verbatim rather than machine-guessed, which keeps the demo auditable. Interview-tip: open `?lang=en` when screen-sharing with the interviewer, `?lang=zh` when rehearsing alone.

## Optional: production-shaped API layer

```bash
uvicorn app.main:app --reload --port 8765    # same UI + same API contract as serve.py
```

Both servers expose the interrupt/resume HITL contract:

```
POST /api/run      {drawing?, rfq?, mode?, request_id?} -> {thread_id, status, interrupted, pending, draft?, events}
GET  /api/pending?thread_id=...                          -> open HITL questions (deterministic IDs)
POST /api/answer   {thread_id, answers}                  -> resume from the interrupt
```

`request_id` is idempotent: a repeated id returns the stored response instead of re-running the graph. Uploads are sha256-deduped. Checkpoints live in `out/checkpoints.sqlite` — kill the server between gates, restart, and `/api/answer` resumes exactly where it stopped.

## Optional: real LLM (live mode)

```bash
cp .env.example .env    # then fill LLM_API_KEY (keep .env.example empty!)
python scripts/demo_cli.py   # .env is auto-loaded at startup — no source needed
```

**Common mistake**: editing `.env.example` does nothing. Only `.env` is read (gitignored); `.env.example` is a template. restart the server after changing `.env` — a stale `serve.py` process keeps its old mode.

**Switch mode per run (no restart)** — three entry points share the same `auto | mock | live` selector:

```bash
python scripts/demo_cli.py --mode mock     # offline, deterministic
python scripts/demo_cli.py --mode live     # force real endpoint
python scripts/demo_cli.py                 # auto: follow .env
```

Web UI: header dropdown (`auto (.env)` / `offline mock` / `live model`) sends `{"mode": ...}` in `POST /api/run`; choice persists in browser localStorage. Both servers honor it; the badge shows the **effective** mode for that run. Test runners never load `.env` — unit tests stay offline.

Any OpenAI-compatible endpoint works (DashScope, OpenAI, local vLLM). In live mode the LLM extracts drawing fields, drafts BOM items and writes commercial assumptions. **It still never computes prices** — `core/costing.py` remains the only source of money. If the endpoint is unreachable or returns invalid JSON, the pipeline **automatically degrades to the offline extractor per call** and shows an amber warning in the timeline — a quoting run never crashes because the LLM is down (covered by `tests/test_live_degrade.py`).

## Architecture decisions (the part to defend in the interview)

| # | Decision | Reason |
|---|---|---|
| 1 | **Costs are computed by a rule engine, not an LLM** | Manufacturing customers can tolerate slow AI, not wrong money that cannot be explained. Every cost line carries a human-readable `formula`. |
| 2 | **Dual-path extraction with per-field cross-validation** | A rules engine and the LLM read the same documents independently; five outcomes per field (`AGREE/CONFLICT/LOW_CONFIDENCE/SINGLE_PATH/BOTH_NULL`). CONFLICT on a critical field empties it and asks the engineer — **never auto-arbitrated**. Catches LLM hallucinations like GB-2200→GB-2202 deterministically. |
| 3 | **Two-layer findings: HARD vs POLICY** | Engineering truth (part-number mismatch, unknown material) fails the run closed — no draft, no export. Commercial policy (target below cost) is confirmable by the engineer and rides as an overridden warning with a policy reference. |
| 4 | **HITL = explicit interrupts with checkpoints** | Three gates (field confirm / commercial review / engineer approval) are LangGraph `interrupt()` calls with deterministic question IDs, SQLite-backed and resumable after a process kill. The demo IS the production control flow, not a mock of it. |
| 5 | **Every human decision is audited append-only** | `out/audit.jsonl`: field adjudications, policy overrides (with reason), price edits (before/after). Approvals write back to the knowledge base — "engineering knowledge never leaves with people". |
| 6 | **Idempotency at two levels** | Upload bytes dedupe by sha256; `request_id` replays return the stored response. Safe retries are free. |
| 7 | **Retrieval is deterministic token-overlap in the prototype** | Production: hybrid BM25 + vector + rerank + parent-chunk backtracking (documented in docs/ARCHITECTURE.md). |

## Directory layout

```
quotepilot/
├── config.json           # default / fallback / available UI languages
├── core/                 # business logic (pydantic v2 models; Python >= 3.10)
│   ├── schemas.py        # typed contracts: DrawingReview/BOM/Draft/Finding/ExtractFinding
│   ├── parsing.py        # document parsing (PDF via PyMuPDF)
│   ├── llm.py            # OpenAI-compatible client + deterministic mock + JSON repair + .env loader
│   ├── agents.py         # BOM / Quotation LLM wrappers (extraction lives in extract/)
│   ├── extract/          # dual-path engines + cross_validator (5 outcomes, no auto-arbitration)
│   ├── review/           # HARD/POLICY rule registry + quoting rule catalog (fail-closed)
│   ├── storage/          # audit.jsonl (append-only) + idempotency (request_id, sha256 dedupe)
│   ├── graph/            # LangGraph: state / nodes / builder (Send fan-out, interrupts, checkpoints)
│   ├── knowledge.py      # RAG retrieval + write-back
│   ├── costing.py        # rule engine: material prices + process hour rates (LLM never prices)
│   ├── store.py          # SQLite drafts + legacy approval
│   ├── report.py         # customer-facing quote markdown renderer
│   ├── i18n.py           # locale catalogue loader (presentation layer)
│   └── pipeline.py       # facade: auto-resolves HITL1/2, stops at HITL3 (CLI/tests contract)
├── app/main.py           # optional FastAPI layer (same contract as serve.py)
├── scripts/
│   ├── demo_cli.py       # one-command terminal demo
│   ├── serve.py          # stdlib HTTP server (UI + upload + interrupt/answer API)
│   ├── make_samples.py   # regenerates sample PDFs from the .md masters (needs reportlab)
│   └── verify.py         # acceptance: all samples through the graph, pass/fail table
├── web/
│   ├── index.html        # UI + upload + HITL question panels + findings table (zh/en)
│   └── i18n.json         # zh/en strings, stage events, headers, term overrides
├── data/                 # material prices, process rules, samples (md+pdf x3 parts, 20 historical quotes)
├── docs/                 # ARCHITECTURE / BUSINESS_CASE / ROADMAP / DEMO_SCRIPT
├── tests/                # 47 unittests: pipeline, cross-validation, interrupt/resume, rules, idempotency, i18n
└── out/                  # generated drafts + SQLite db + checkpoints + audit.jsonl (gitignored)
```

## Sample run (verified)

```
[drawing_review] GB-2200 | 6 features | 1 warning  (datum scheme unconfirmed)
[bom]            1 line item, 2.85 kg x 120 pcs
[retrieve]       3 comparable quotes (H-2026-0022 @ 67.40, ...)
[cost]           Total 7,481.01 EUR
[draft]          QP-XXXXXXXX | 62.34 EUR/pc  (target 68.00, benchmarks 67-68)
[approve]        63.50 EUR/pc -> written back to knowledge base
```

## What is NOT in this prototype (honest boundaries)

- No real vision model on scanned drawings. Sample drawings are structured markdown; `parsing.py` supports PDF text via optional PyMuPDF. Production would use **IM Foundation Model**-class VLM for 2D/3D + GD&T.
- No real ERP/PLM/MES connectors — see `docs/ARCHITECTURE.md` for the integration contract (SAP ERP, Teamcenter PLM, MES historian).
- Cost rates are explicit **assumptions** listed in `docs/BUSINESS_CASE.md`, not PrecisionMotion's real data.
- All sample data is fictional. No employer data is used.

## Assignment coverage

| Part | Where |
|---|---|
| 1 Problem Analysis | `docs/BUSINESS_CASE.md` (§1) |
| 2 Solution Design | `README.md` + `core/agents.py` + `web/index.html` |
| 3 Technical Architecture | `docs/ARCHITECTURE.md` |
| 4 Business Case / 3-year ROI | `docs/BUSINESS_CASE.md` (§2) |
| 5 Roadmap | `docs/ROADMAP.md` |
| Demo | `docs/DEMO_SCRIPT.md` + `python scripts/serve.py` |
