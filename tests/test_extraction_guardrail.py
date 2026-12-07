"""Identity-field guardrail: explicit Part No in the source wins over LLM output."""
from __future__ import annotations

import unittest
from unittest import mock

from core.agents import DrawingReviewAgent
from core.schemas import DrawingReview


class TestExtractionGuardrail(unittest.TestCase):
    def test_hallucinated_part_number_is_corrected(self):
        source = "Part No: GB-2200\nMaterial: 42CrMo4\nQuantity: 120\n"
        bad = {"part_number": "GB-2202", "part_name": "Shaft", "material": "42CrMo4",
               "quantity": 120, "warnings": []}
        with mock.patch("core.agents.llm.chat_json", return_value=bad):
            review = DrawingReviewAgent().run(source)
        self.assertEqual(review.part_number, "GB-2200")
        self.assertTrue(any("corrected" in w for w in review.warnings))

    def test_matching_part_number_passes(self):
        source = "Part No: GB-2200\nMaterial: 42CrMo4\nQuantity: 120\n"
        good = {"part_number": "GB-2200", "part_name": "Shaft", "material": "42CrMo4",
                "quantity": 120, "warnings": []}
        with mock.patch("core.agents.llm.chat_json", return_value=good):
            review = DrawingReviewAgent().run(source)
        self.assertEqual(review.part_number, "GB-2200")
        self.assertEqual(review.warnings, [])


if __name__ == "__main__":
    unittest.main()
