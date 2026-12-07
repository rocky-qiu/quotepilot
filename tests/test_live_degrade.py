"""Live-mode degradation: a broken LLM endpoint must never crash a quoting run.

With bogus LLM_BASE_URL/LLM_API_KEY set, the pipeline must complete via the
offline extractor, emit visible warning events, and produce the same money
as pure mock mode (costing is rule-based either way).
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from core import llm, pipeline


class TestLiveDegrade(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {
            "LLM_BASE_URL": "http://127.0.0.1:1/dead",  # nothing listens here
            "LLM_API_KEY": "bogus-key",
            "LLM_MODEL": "nonexistent",
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_mode_reports_live(self):
        self.assertEqual(llm.mode(), "live")

    def test_pipeline_completes_and_warns(self):
        events = []
        draft = pipeline.run(on_event=lambda e: events.append(e))
        warnings = [e for e in events if e.status == "warning"]
        self.assertTrue(warnings, "degradation must surface as warning events")
        self.assertIn("degraded", warnings[0].message)
        # money is identical to mock mode: costing never touches the LLM
        self.assertAlmostEqual(draft.total_eur, 7481.01, places=2)
        self.assertEqual(draft.part_number, "GB-2200")

    def test_degraded_flag_consumed(self):
        self.assertIsNone(llm.consume_degraded())  # pipeline consumed them all


if __name__ == "__main__":
    unittest.main()
