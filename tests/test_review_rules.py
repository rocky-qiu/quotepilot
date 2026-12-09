"""Review rule engine: HARD fail-closed, POLICY confirmable (SPEC S3, §6)."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from core import store
from core.graph import builder

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "data" / "samples"


class TestHardRulesFailClosed(unittest.TestCase):
    def test_unknown_material_fails_before_any_side_effect(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            drawing = tmp / "drawing_bad.md"
            text = (SAMPLES / "drawing_GB-2200.md").read_text(encoding="utf-8")
            drawing.write_text(text.replace("Material: 42CrMo4", "Material: Unobtanium-X"),
                               encoding="utf-8")
            r = builder.start(str(drawing), str(SAMPLES / "rfq_PM-2026-0412.md"),
                              mode="mock")
            self.assertEqual(r.status, "failed")
            self.assertFalse(r.interrupts)
            hard = [f for f in r.state.get("findings", []) if f.get("layer") == "HARD"]
            self.assertTrue(any(f["rule_id"] == "MATERIAL_UNKNOWN" for f in hard))
            # fail-closed: no draft persisted
            self.assertIsNone(r.state.get("draft"))
            self.assertFalse(r.state.get("quote_id"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_quantity_missing_fails(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            rfq = tmp / "rfq_noqty.md"
            text = (SAMPLES / "rfq_PM-2026-0412.md").read_text(encoding="utf-8")
            rfq.write_text(text.replace("Quantity: 120", "Quantity: -"),
                           encoding="utf-8")
            drawing = tmp / "drawing_noqty.md"
            dtext = (SAMPLES / "drawing_GB-2200.md").read_text(encoding="utf-8")
            drawing.write_text(dtext.replace("Quantity: 120", "Quantity: -"),
                               encoding="utf-8")
            r = builder.start(str(drawing), str(rfq), mode="mock")
            kinds = [iv["kind"] for iv in r.interrupts]
            # BOTH_NULL quantity -> HITL1 asks; answer 0 -> HARD QUANTITY_MISSING
            if "field_confirm" in kinds:
                r = builder.resume(r.thread_id, {"field:quantity": {"value": 0}})
            self.assertEqual(r.status, "failed")
            self.assertTrue(any("QUANTITY" in f.get("rule_id", "")
                                for f in r.state.get("findings", [])))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestPolicyRules(unittest.TestCase):
    def test_margin_and_benchmark_pass_on_clean_sample(self):
        r = builder.start(mode="mock")
        findings = r.state.get("findings", [])
        self.assertFalse(any(f["rule_id"] == "MARGIN_BELOW_FLOOR" for f in findings))
        self.assertFalse(any(f["rule_id"] == "NO_SIMILAR_BENCHMARK" for f in findings))

    def test_facade_does_not_persist_approval(self):
        """v1 contract: facade stops at HITL3, draft stays 'draft'."""
        from core import pipeline
        d = pipeline.run(mode="mock")
        self.assertEqual(d.status, "draft")
        self.assertEqual(store.get(d.quote_id)["status"], "draft")


if __name__ == "__main__":
    unittest.main()
