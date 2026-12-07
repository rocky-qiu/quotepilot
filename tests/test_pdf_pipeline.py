"""PDF input acceptance: Day-1 criterion 'input PDF -> structured JSON'.

Skipped gracefully when PyMuPDF is not installed (zero-dependency path
still covered by test_pipeline.py).
Run: python -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import pipeline  # noqa: E402

SAMPLES = ROOT / "data" / "samples"

try:
    import fitz  # noqa: F401
    HAVE_PDF = True
except ImportError:
    HAVE_PDF = False


@unittest.skipUnless(HAVE_PDF, "PyMuPDF not installed - PDF path is optional")
class TestPdfPipeline(unittest.TestCase):
    def _pdf(self, name: str) -> Path:
        p = SAMPLES / name
        if not p.exists():
            self.skipTest(f"{name} not generated yet - run scripts/make_samples.py")
        return p

    def test_pdf_drawing_matches_md_extraction(self):
        """Same content as PDF and as markdown must yield the same money."""
        d_md = pipeline.run(SAMPLES / "drawing_GB-2200.md", SAMPLES / "rfq_PM-2026-0412.md")
        d_pdf = pipeline.run(self._pdf("drawing_GB-2200.pdf"), self._pdf("rfq_PM-2026-0412.pdf"))
        self.assertEqual(d_pdf.part_number, "GB-2200")
        self.assertEqual(d_pdf.quantity, 120)
        self.assertEqual(d_pdf.review.material, d_md.review.material)
        self.assertEqual(d_pdf.total_eur, d_md.total_eur)

    def test_all_samples_parse_from_pdf(self):
        for part in ("GB-2200", "SM-1100", "AC-3050"):
            d = pipeline.run(self._pdf(f"drawing_{part}.pdf"))
            self.assertEqual(d.part_number, part)
            self.assertGreater(d.total_eur, 0)
            self.assertGreater(len(d.cost_lines), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
