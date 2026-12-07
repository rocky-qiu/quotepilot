# SPEC — QuotePilot Refactor (FDE Solution Design Challenge, Option B)

> **中文摘要**：本次重构把现有 quotepilot demo 按解题报告「3 晚计划」压缩到 1 个下午完成。
> 核心差距 4 项：① 样例是 .md 文本，没有真实 PDF（Day1 验收要求"输入 PDF → 输出 JSON"）；
> ② 只有 1 份图纸样例，报告要求 2-3 份对口 PrecisionMotion 业务（齿轮箱/伺服电机/执行器）；
> ③ Web UI 不能上传文件，只能跑内置样例；④ 缺一条命令的端到端验收脚本。
> RAG / 成本引擎 / HITL / SSE / i18n / 文档均已存在，不推倒重写，只做补齐与加固。

- **Date**: 2026-12-06
- **Scope**: refactor existing `quotepilot/` demo in place (no rewrite)
- **Constraint**: one afternoon; `core/` stays stdlib-only; offline mock mode must always work

---

## 1. Goal & Acceptance (from the 3-night plan, compressed)

| Plan item | Acceptance criterion | Status today |
|---|---|---|
| Day1: sample data (drawing PDF, RFQ, 20 historical quotes) | CLI: input PDF → structured JSON out | ⚠️ 25 quotes exist ✓; samples are .md only, **no real PDF** ✗ |
| Day1: FastAPI skeleton + doc parsing + LLM extraction (Pydantic) | single drawing runs end to end | ✓ exists (`app/main.py`, `core/parsing.py`, `core/llm.py`) |
| Day2: RAG benchmarks + cost engine + quote draft; pipeline + SSE | one command: drawing → BOM → draft | ✓ exists; SSE only in FastAPI layer, `serve.py` needs verification |
| Day3: Web UI + HITL panel; README + recording + packaging | full browser demo | ⚠️ UI + HITL exist; **no file upload** ✗; recording pending (manual) |

## 2. Gap list (the actual refactor scope)

### P0 — Realistic sample data (blocks Day-1 acceptance)
- **G1**: No PDF samples. `parsing.py` supports PDF via optional PyMuPDF but nothing exercises it.
  - Add `scripts/make_samples.py` — generates realistic PDFs with `reportlab` (new optional dep, samples-generation only, `core/` stays stdlib):
    - `data/samples/drawing_GB-2200.pdf` — gearbox output shaft: title block (part no, material 42CrMo4, weight), dimensions/tolerance table, heat treatment, surface finish, one deliberate missing-datum note (drives the DFM warning).
    - `data/samples/rfq_PM-2026-0412.pdf` — RFQ: customer, qty 120, target price 68.00 EUR, lead time, delivery terms.
  - Keep existing `.md` samples as zero-dependency fallbacks.
- **G2**: Only one drawing. Report requires 2–3 samples matching PrecisionMotion lines.
  - Add `drawing_SM-1100.pdf/.md` (servo motor flange, C45, qty 400) + matching RFQ.
  - Add `drawing_AC-3050.pdf/.md` (actuator lead screw nut, CuSn12, qty 60) + matching RFQ.

### P1 — CLI end-to-end on PDF
- **G3**: `demo_cli.py --drawing <pdf> --rfq <pdf>` must produce `out/*.json + out/*.md` with the same schema as .md runs. Add `tests/test_pdf_pipeline.py` (skipped gracefully if PyMuPDF absent).

### P2 — Web upload + SSE parity
- **G4**: UI cannot upload files. Add `POST /api/upload` (multipart, drawing + RFQ, PDF/MD/TXT) to both `app/main.py` and `scripts/serve.py`; uploaded files stored under `out/uploads/`, pipeline runs on them. UI: two file inputs + run button; falls back to built-in samples when empty.
- **G5**: Verify `scripts/serve.py` SSE/progress endpoint matches FastAPI `/api/stream` event contract (`stage/status/message/payload`); align if diverged.

### P3 — Verification & packaging
- **G6**: `scripts/verify.py` — one command runs all 3 samples (md + pdf where available), prints pass/fail table: parse → review → BOM → benchmarks → cost → draft.
- **G7**: README: update Quick start (PDF samples, upload, verify command); add `pymupdf`/`reportlab` to `requirements.txt` as optional with comments.
- **G8**: `python -m unittest discover -s tests` all green (existing 6 + new).

## 3. Explicit non-goals (per report §8 anti-patterns)
- No new agents, no 5-agent sprawl.
- No UI polish beyond upload controls; no frontend framework.
- No LLM arithmetic anywhere; cost engine untouched except bug fixes.
- No LangGraph/framework migration (documented as production path only).
- No screen recording in this task — manual step, script in `docs/DEMO_SCRIPT.md`.

## 4. Risks & mitigations
| Risk | Mitigation |
|---|---|
| PyMuPDF/reportlab not installed in demo env | .md fallback keeps zero-dep path green; PDF deps are optional imports with clear error messages |
| PDF text extraction noisy | Generate PDFs with clean text layer (reportlab, not images); same regex/mock extractor must work on both .md and .pdf |
| Time overrun | P0+P1 are the must-ship (Day1+Day2 acceptance); P2/P3 can degrade to "CLI-only demo + screenshots" |

## 5. Definition of done (this afternoon)
1. `python scripts/make_samples.py` → 3 drawings + 3 RFQs as PDF (+ md twins).
2. `python scripts/demo_cli.py --drawing data/samples/drawing_GB-2200.pdf --rfq data/samples/rfq_PM-2026-0412.pdf` → structured JSON + MD draft.
3. `python scripts/verify.py` → 3-sample pass table.
4. Browser: upload PDF pair → streamed progress → HITL approve → write-back visible.
5. All unit tests green; README updated.
