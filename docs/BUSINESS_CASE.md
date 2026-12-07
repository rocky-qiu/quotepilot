# Business Case — PrecisionMotion GmbH

> Assignment Part 1 (Problem Analysis) + Part 4 (Business Case).
> **All assumptions are listed explicitly.** Conservative: only engineering labour is counted. Revenue upside, margin protection and knowledge retention are excluded.

## §1 Problem analysis

### Largest business pain points (ranked by engineering effort)

| Rank | Pain | Evidence from the brief | Consequence |
|---|---|---|---|
| 1 | Manual quotation engineering | 15,000 RFQs/yr, each requiring drawing review + BOM + routing + pricing | Long lead time, lost bids, senior engineers tied to low-value work |
| 2 | Drawing review & BOM creation | 50,000 drawings + 30,000 CAD models/yr | Repetitive work, transcription errors, inconsistent cost assumptions |
| 3 | Design review bottleneck | "depends on senior engineers" | Scarce expert capacity becomes the throughput ceiling |
| 4 | Fragmented engineering knowledge | "scattered across documents and employee experience" | Knowledge loss on attrition; no reuse across DE/PL/CN plants |
| 5 | Engineering change requests | thousands/yr, 5-day response SLA | Slow ECR cycles propagate into production delays |

### Where AI generates the highest ROI

**The quotation chain** — highest frequency (15,000/yr) × high manual effort × highly templated output × abundant historical data for grounding. It is also where IndustrialMind's published results are strongest (quote turnaround 10 days → 1 day, 2–3× RFQ throughput). Hence the prototype targets this chain first.

## §2 Assumptions

| # | Assumption | Value | Source / rationale |
|---|---|---|---|
| A1 | Annual RFQs | 15,000 | Given in brief |
| A2 | Engineering hours per RFQ (as-is) | 3.0 h | Industry estimate: drawing review + BOM + routing + pricing |
| A3 | Annual engineering hours on quotation | 45,000 h | A1 × A2 |
| A4 | Productive hours per engineer-year | 1,800 h | 225 working days × 8 h |
| A5 | FTE equivalent consumed by quotation | **25 FTE** | A3 ÷ A4 (of 150 engineers = 17%) |
| A6 | Fully loaded engineer cost (Germany) | €90,000 / yr | German mechanical engineering market rate + employer burden |
| A7 | Annual quotation labour cost | **€2.25M** | A5 × A6 |
| A8 | Engineering effort reduction after AI | 50–70% | AI drafts, engineer reviews only (IndustrialMind: 2–3× throughput) |
| A9 | Annual labour value released | **€1.13M – €1.58M** | A7 × A8 |
| A10 | Platform cost (license + implementation + run) | €600K / yr | Enterprise platform assumption; 3-yr total **€1.8M** |
| A11 | Quote lead time (as-is → to-be) | 5–10 days → ≤1 day | Published Tier-1 case |
| A12 | Quote variance reduction | 30–45% | Published product data |
| A13 | Margin leak from inaccurate quotes | 3–5% of revenue | Published benchmark — **excluded from ROI below** |
| A14 | Attrition / knowledge loss | not quantified | **excluded from ROI below** |

## §3 Results

| Metric | Value |
|---|---|
| Annual engineering hours released | 22,500 – 31,500 h (12.5 – 17.5 FTE) |
| Annual value (labour only) | €1.13M – €1.58M |
| 3-year benefit | €3.38M – €4.73M |
| 3-year cost | €1.80M |
| **3-year net benefit** | **€1.58M – €2.93M** |
| **3-year ROI** | **88% – 163%** |
| **Payback period** | **~12–18 months** |
| Quote lead time | 5–10 days → ≤1 day |
| Headcount | **No layoffs** — 25 FTE of capacity is reallocated to design review, ECR and customer engineering |

### Sensitivity (annual labour value vs effort reduction)

| Reduction | Annual value | 3-yr ROI | Payback |
|---|---|---|---|
| 40% (conservative) | €0.90M | 50% | ~24 months |
| 50% | €1.13M | 88% | ~19 months |
| 60% (base) | €1.35M | 125% | ~16 months |
| 70% (optimistic) | €1.58M | 163% | ~14 months |

## §4 Why the estimate is conservative

1. Only quotation labour is monetized. Drawing review for non-RFQ work, design review, ECR handling and knowledge reuse are excluded.
2. Revenue upside from faster quotes (more bids won) is excluded — IndustrialMind reports 2–3× RFQ throughput.
3. Margin protection (30–45% lower quote variance) is excluded despite a 3–5% revenue leak benchmark.
4. Knowledge retention across three plants is excluded because it is hard to price, though management typically values it most.

## §5 Headcount framing (important for the interview)

Do **not** pitch this as "cut 25 engineers". Pitch it as **capacity release**: 150 engineers currently spend ~17% of their time on repetitive quotation work; AI returns that capacity to higher-value engineering (design review, DFM, ECR, customer projects). This framing avoids works-council resistance in Germany and matches how manufacturing executives actually buy.
