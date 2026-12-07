"""Run: python -m unittest discover -s tests -v   (stdlib only)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import costing, knowledge, pipeline, store  # noqa: E402


class TestPipeline(unittest.TestCase):
    def test_end_to_end_draft(self):
        events = []
        d = pipeline.run(on_event=lambda e: events.append(e.stage))
        self.assertTrue(d.quote_id.startswith("QP-"))
        self.assertEqual(d.customer, "PrecisionMotion GmbH")
        self.assertEqual(d.status, "draft")
        self.assertGreater(d.total_eur, 0)
        self.assertEqual(d.unit_price_eur, round(d.total_eur / d.quantity, 2))
        self.assertIn("draft", events)
        self.assertTrue(any(e == "retrieve" for e in events))
        self.assertGreater(len(store.get(d.quote_id)["payload"]["cost_lines"]), 3)

    def test_deterministic_costing(self):
        """Same input must always produce the same money - no LLM arithmetic."""
        d1 = pipeline.run()
        d2 = pipeline.run()
        self.assertEqual(d1.total_eur, d2.total_eur)
        self.assertEqual([c.amount_eur for c in d1.cost_lines],
                         [c.amount_eur for c in d2.cost_lines])

    def test_benchmark_retrieval(self):
        b = knowledge.search("gearbox output shaft 42CrMo4 spline grinding")
        self.assertGreater(len(b), 0)
        self.assertGreater(b[0].unit_price_eur, 0)
        self.assertLessEqual(b[0].similarity, 1.0)

    def test_hitl_approval_writes_back(self):
        d = pipeline.run()
        before = len(knowledge.load())
        res = store.approve(d.quote_id, "benchmark check", 63.50, d.part_number, d.part_name)
        self.assertEqual(res["status"], "approved")
        self.assertEqual(res["unit_price_eur"], 63.50)
        self.assertEqual(store.get(d.quote_id)["status"], "approved")
        self.assertEqual(len(knowledge.load()), before + 1)


class TestCosting(unittest.TestCase):
    def test_every_line_has_auditable_formula(self):
        d = pipeline.run()
        for c in d.cost_lines:
            self.assertTrue(c.formula, f"{c.name} missing formula")

    def test_total_is_sum_of_lines(self):
        d = pipeline.run()
        self.assertEqual(d.total_eur, costing.total(d.cost_lines))


if __name__ == "__main__":
    unittest.main(verbosity=2)
