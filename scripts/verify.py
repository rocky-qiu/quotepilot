"""One-command acceptance: run every sample through the full pipeline.

    python scripts/verify.py

Prints a pass/fail table. MD samples always run (zero-dependency);
PDF twins run when PyMuPDF is installed and must produce identical totals.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import pipeline  # noqa: E402

SAMPLES = ROOT / "data" / "samples"
PARTS = ["GB-2200", "SM-1100", "AC-3050"]

try:
    import fitz  # noqa: F401
    HAVE_PDF = True
except ImportError:
    HAVE_PDF = False


def check(part: str, ext: str, expect_total: float | None) -> tuple[str, str]:
    drawing = SAMPLES / f"drawing_{part}.{ext}"
    rfq = SAMPLES / f"rfq_PM-2026-04{ {'GB-2200':'12','SM-1100':'38','AC-3050':'51'}[part] }.{ext}"
    if not drawing.exists():
        return "SKIP", f"{drawing.name} missing (run scripts/make_samples.py)"
    try:
        d = pipeline.run(drawing, rfq if rfq.exists() else None)
    except Exception as exc:
        return "FAIL", f"{type(exc).__name__}: {exc}"
    problems = []
    if d.part_number != part:
        problems.append(f"part_number={d.part_number}")
    if d.total_eur <= 0:
        problems.append("total<=0")
    if len(d.cost_lines) <= 3:
        problems.append("cost_lines<=3")
    if not d.benchmarks:
        problems.append("no benchmarks")
    if expect_total is not None and d.total_eur != expect_total:
        problems.append(f"pdf total {d.total_eur} != md total {expect_total}")
    if problems:
        return "FAIL", "; ".join(problems)
    return "PASS", f"{d.quote_id} | {d.quantity} pcs | {d.total_eur:,.2f} EUR | {d.unit_price_eur:.2f} EUR/pc | {len(d.benchmarks)} benchmarks"


def main() -> int:
    print(f"QuotePilot acceptance run | PDF support: {'yes' if HAVE_PDF else 'no (pip install pymupdf)'}")
    print("-" * 88)
    worst = 0
    for part in PARTS:
        status, detail = check(part, "md", None)
        print(f"[{status:>4}] {part:<8} md   {detail}")
        worst = max(worst, {"PASS": 0, "SKIP": 1, "FAIL": 2}[status])
        if HAVE_PDF and status == "PASS":
            md_total = float(detail.split("|")[2].strip().split(" ")[0].replace(",", ""))
            status, detail = check(part, "pdf", md_total)
            print(f"[{status:>4}] {part:<8} pdf  {detail}")
            worst = max(worst, {"PASS": 0, "SKIP": 1, "FAIL": 2}[status])
    print("-" * 88)
    print("RESULT:", "FAIL" if worst == 2 else ("PASS (pdf skipped)" if worst == 1 else "PASS"))
    return worst


if __name__ == "__main__":
    sys.exit(main())
