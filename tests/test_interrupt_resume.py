"""Interrupt/resume round-trip on the real graph (SPEC v2 DoD 2 + 4).

builder.start / builder.resume each open a FRESH AsyncSqliteSaver on the same
SQLite file, so a resume after a process kill is exactly what these tests do.
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from core import knowledge
from core.graph import builder

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "data" / "samples"


class TestInterruptResume(unittest.TestCase):
    def test_clean_run_interrupts_at_engineer_approval_then_completes(self):
        r = builder.start(mode="mock")
        self.assertEqual(r.status, "interrupted")
        kinds = [iv["kind"] for iv in r.interrupts]
        self.assertEqual(kinds, ["engineer_approval"])  # no conflicts on clean sample
        draft = r.state["draft"]
        self.assertEqual(draft["status"], "draft")
        self.assertAlmostEqual(draft["total_eur"], 7481.01, places=2)

        # fresh process equivalent: brand-new saver on the same checkpoint file
        r2 = builder.resume(r.thread_id, {"approval:engineer": {
            "approve": True, "unit_price": 63.50, "comment": "benchmark ok"}})
        self.assertEqual(r2.status, "completed")
        d = r2.state["draft"]
        self.assertEqual(d["status"], "approved")
        self.assertEqual(d["engineer_comment"], "benchmark ok")
        # export happened: files + knowledge write-back
        self.assertTrue((ROOT / "out" / f"{d['quote_id']}.json").exists())
        self.assertTrue(any(x.get("quote_id") == d["quote_id"] for x in knowledge.load()))

    def test_pending_questions_readable_from_checkpoint(self):
        r = builder.start(mode="mock")
        pending = builder.pending(r.thread_id)
        self.assertEqual([q["id"] for q in pending], ["approval:engineer"])

    def test_corrupted_rfq_part_number_triggers_hitl1(self):
        """DoD 2: drawing/RFQ identity conflict -> HITL1, never auto-arbitrated."""
        tmp = Path(tempfile.mkdtemp())
        try:
            drawing = SAMPLES / "drawing_GB-2200.md"
            rfq_text = (SAMPLES / "rfq_PM-2026-0412.md").read_text(encoding="utf-8")
            bad_rfq = tmp / "rfq_bad.md"
            bad_rfq.write_text(rfq_text.replace("Part No: GB-2200", "Part No: GB-2202"),
                               encoding="utf-8")
            r = builder.start(str(drawing), str(bad_rfq), mode="mock")
            self.assertEqual(r.status, "interrupted")
            q = [q for iv in r.interrupts for q in iv["questions"]]
            self.assertEqual([x["id"] for x in q], ["field:part_number"])
            self.assertEqual(q[0]["outcome"], "CONFLICT")
            self.assertEqual({q[0]["source_a"], q[0]["source_b"]}, {"drawing", "rfq"})

            # engineer adjudicates: drawing wins
            r2 = builder.resume(r.thread_id, {"field:part_number": {"value": "GB-2200"}})
            # next stop: engineer approval with the corrected identity
            kinds = [iv["kind"] for iv in r2.interrupts]
            self.assertEqual(kinds, ["engineer_approval"])
            self.assertEqual(r2.state["draft"]["part_number"], "GB-2200")
            self.assertAlmostEqual(r2.state["draft"]["total_eur"], 7481.01, places=2)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_sm1100_policy_fail_interrupts_at_commercial_review(self):
        """DoD 3: TARGET_BELOW_COST -> HITL2 -> confirm -> HITL3."""
        r = builder.start(str(SAMPLES / "drawing_SM-1100.md"),
                          str(SAMPLES / "rfq_PM-2026-0438.md"), mode="mock")
        kinds = [iv["kind"] for iv in r.interrupts]
        self.assertEqual(kinds, ["commercial_review"])
        q = r.interrupts[0]["questions"][0]
        self.assertEqual(q["id"], "policy:TARGET_BELOW_COST")
        self.assertIn("22.5", q["message"])

        r2 = builder.resume(r.thread_id, {"policy:TARGET_BELOW_COST": {
            "action": "confirm", "reason": "framework agreement entry price"}})
        self.assertEqual([iv["kind"] for iv in r2.interrupts], ["engineer_approval"])
        report = r2.state["report"]
        tbc = next(f for f in report["findings"] if f["rule_id"] == "TARGET_BELOW_COST")
        self.assertTrue(tbc["overridden"])
        self.assertEqual(tbc["override_reason"], "framework agreement entry price")


if __name__ == "__main__":
    unittest.main()
