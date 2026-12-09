# 5-minute demo script (second-round interview)

> Run `python scripts/serve.py` first, open http://127.0.0.1:8765.
> **Language:** default is Chinese (`config.json` → `default_lang`). For the interviewer open `http://127.0.0.1:8765/?lang=en`, or click the `中 / EN` switch top-right — it re-renders instantly without a reload. Engineering strings (material grades, part numbers, formulas) deliberately stay in source language.
> Keep a screen recording as a fallback (docs/DEMO_SCRIPT.md references it).

## 0:00–0:40 · Frame the problem (say, don't click)

> "PrecisionMotion receives 15,000 RFQs a year. Each one costs roughly three engineering hours — that is about 25 of their 150 engineers spending their time on drawing review, BOM and quotation instead of design. I built the highest-ROI chain first: RFQ to quotation draft."

Point at the mode badge: **mock mode** — say explicitly: "The core runs offline by design; a recorded demo must never depend on an API being up. In live mode I swap in an OpenAI-compatible endpoint."

## 0:40–1:40 · Run the pipeline

Click **Run pipeline**. Let the stage timeline stream. Narrate the three agent boundaries:

> Optional stronger variant: pick `drawing_GB-2200.pdf` + `rfq_PM-2026-0412.pdf` in the two file inputs first — say "real PDFs in, not canned JSON" — then run. The pipeline parses the PDF text layer via PyMuPDF; the zero-dependency path uses the identical markdown masters.

1. Drawing Review → 6 features, GD&T, **1 DFM warning** (datum scheme unconfirmed)
2. BOM → 2.85 kg × 120 pcs of 42CrMo4
3. Knowledge Search → 3 comparable historical quotes (H-2026-0022 @ €67.40)
4. Cost engine → line-by-line **formulas** (pause here)
5. Quotation draft → €62.34/pc vs €68 target

**Key line:** "Costs are computed by a rule engine, never by an LLM. Every line carries its formula. Manufacturing customers can tolerate slow AI, not money they cannot audit."

## 1:40–2:40 · Show the HITL gate

In the review panel: change the price to **63.50**, add a comment, click **Approve**.

**Key line:** "The engineer's correction is written back into the knowledge base. That is IndustrialMind's core narrative — engineering knowledge stops leaving with people. The next quote will retrieve this decision."

Show `data/samples/historical_quotes.jsonl` tail to prove the write-back happened.

## 2:40–3:40 · Business case (use docs/BUSINESS_CASE.md)

> "Conservative case: 25 FTE-equivalent of capacity, €2.25M/year of engineering effort. AI releases 50–70% of it — €1.1–1.6M/year. Platform cost €600K/year. Three-year ROI 88–163%, payback 12–18 months. I excluded revenue upside, margin protection and knowledge retention from the calculation."

**Key line:** "Headcount is not cut — capacity is reallocated to design review and engineering changes. In Germany that framing matters."

## 3:40–4:30 · Architecture + roadmap (docs/ARCHITECTURE.md / ROADMAP.md)

> "Core is dependency-free business logic; the delivery layer is swappable (stdlib server today, FastAPI + SSE in production). Production replaces the mock extractor with IM Foundation Model for 2D/3D drawings and adds SAP ERP / Teamcenter PLM / MES adapters outside the core. Phase 1 pilot on the gearbox line, Phase 2 department rollout with Design Review and Process Planning agents, Phase 3 three-plant platform with AI for Quality and Production."

## 4:30–5:00 · Close with the vibe-coding proof

> "This prototype was built spec-first over a few evenings, then upgraded to an explicit LangGraph state machine: dual-path extraction with cross-validation, a fail-closed HARD/POLICY rule engine, three interrupt/resume HITL gates with SQLite checkpoints, idempotency and an append-only audit log. 47 tests pass (including kill-the-process-then-resume and conflict-interception), and `python scripts/verify.py` runs all three part families through md and PDF inputs with v1-identical money. That is what I understand by 'vibe coding real production-level product' — AI speed, spec discipline, tests as the guardrail."

## Fallback if live demo fails

1. Play the screen recording.
2. Run `python scripts/demo_cli.py --approve 63.50` in the terminal (zero dependency).
3. Open `out/<quote_id>.md` — the customer-facing draft is already generated.

## Questions to expect, with short answers

| Q | A |
|---|---|
| Why only one chain, not five agents? | Depth over breadth; the brief allows one or more; the quote chain has the highest ROI. |
| What if the LLM hallucinates a price? | It cannot — prices come from `costing.py`; LLM output is schema-constrained and never arithmetic. |
| How do you handle a scanned drawing? | `parsing.py` supports PyMuPDF text; production uses MinerU/OCR + IM Foundation Model VLM. |
| Is 20 historical quotes enough? | No — prototype scale only; production uses hybrid BM25+vector retrieval over the full corpus. |
| How would you deploy in Germany? | On-prem / EU region, read-only ERP first, per-plant access control, full audit trail. |
