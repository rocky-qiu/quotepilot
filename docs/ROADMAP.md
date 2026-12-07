# Roadmap — PrecisionMotion GmbH

> Assignment Part 5. Mirrors IndustrialMind's own land-and-expand motion:
> single module → department → enterprise platform. Every phase has measurable exit criteria.

## Phase 1 · 0–3 months — Quick wins & pilot

**Scope:** gearbox product line, Augsburg (DE) plant, RFQ → quotation chain only (this prototype is the seed).

| Workstream | Deliverable |
|---|---|
| Data readiness | 12–24 months of historical quotations, drawing archive, material price list; GDPR-compliant on-prem deployment |
| Model | Connect IM Foundation Model to real 2D drawings; calibrate feature extraction on gearbox shafts |
| Integration | Read-only SAP ERP connector for material prices; PLM read for drawing revisions |
| Workflow | HITL review panel (already in prototype); engineer corrections logged |
| Change mgmt | 2–3 quotation engineers as pilot champions; weekly feedback loop |

**Exit criteria (success gates)**
- Quote turnaround ≤ 1 day for pilot scope
- ≥ 70% of AI drafts approved with only minor edits
- ≥ 20% of RFQ volume covered
- Zero unreviewed drafts sent to customers

## Phase 2 · 3–9 months — Department rollout

**Scope:** all 4 product lines (gearboxes, servo motors, actuators, custom assemblies), engineering department (150 engineers), DE plant first, PL plant second.

- Add **Design Review Agent** (DFM checks, GD&T completeness, tolerance stack review)
- Add **Process Planning Agent** (routing / operation sequences / cycle-time estimates)
- Bidirectional PLM integration: ECR/ECN impact analysis, EBOM→MBOM
- MES/historian read: realized cycle times calibrate the cost model (closing the loop)
- Engineering Knowledge Agent: search across documents, past 8D/CAPA, FMEA, expert notes
- Role-based access control per plant; audit trail for every model call
- KPI dashboard: quote cycle time, first-pass approval rate, variance vs realized cost

**Exit criteria**
- ≥ 60% of all RFQs drafted by AI
- Engineering hours per RFQ ↓ ≥ 50%
- Quote-to-actual cost variance ↓ ≥ 30%

## Phase 3 · 9–24 months — Enterprise AI Engineering Platform

**Scope:** three plants (DE / PL / CN), full AI Engineer Platform.

- **AI for Quality**: RCA, 8D/CAPA drafts, FMEA update suggestions, defect knowledge base across plants
- **AI for Production**: SPC intelligence, anomaly detection, parameter optimization (connect MES / PLC / SCADA)
- Cross-plant engineering knowledge graph; multilingual (DE / PL / EN / ZH) retrieval
- China plant: local deployment for data residency; connection to local ERP instance
- AI Transformation workspace for management: opportunity discovery → roadmap → project portfolio with review gates
- Federated model improvement with plant-level data isolation

**Exit criteria**
- One connected engineering workspace across 3 plants
- 3-year ROI ≥ 100% realized; payback ≤ 18 months
- Knowledge base covers > 90% of historical quality events and quotations

## Risk register

| Risk | Mitigation |
|---|---|
| Drawing extraction errors on complex GD&T | HITL gate; confidence scores; engineer review before any external output |
| Engineer adoption / trust | Start with draft-only mode; show auditable formulas; champion program |
| Data residency (DE, GDPR / EU AI Act) | On-prem or EU-region deployment; no training on customer data without consent |
| ERP/PLM integration complexity | Read-only first; adapter layer outside core; idempotent writes keyed by quote_id |
| Cost model drift | MES realized-cost feedback + quarterly rate review with cost engineering |
| Hallucinated commercial text | Constrained schemas, JSON repair, template-based quotation body |

## Dependencies on IndustrialMind platform

IM Foundation Model (drawing intelligence) · AI Engineer Platform (agent runtime + knowledge layer) · AI Transformation for Enterprises (Phase 3 management workspace) · Use Case Intelligence (67+ published cases as starting points).
