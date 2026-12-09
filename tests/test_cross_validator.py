"""Cross-validator: five outcomes, normalizers, no auto-arbitration (SPEC S2)."""
from __future__ import annotations

import unittest

from core.extract import cross_validator as cv


def _files(drawing=None, rfq=None):
    return {"drawing": drawing or {}, "rfq": rfq or {}}


class TestOutcomes(unittest.TestCase):
    def test_agree_exact(self):
        outcome, _ = cv.compare("part_number", "GB-2200", "gb-2200 ")
        self.assertEqual(outcome, "AGREE")

    def test_conflict_numeric(self):
        outcome, _ = cv.compare("quantity", 120, 1200)
        self.assertEqual(outcome, "CONFLICT")

    def test_amount_tolerance(self):
        self.assertEqual(cv.compare("target_price", 68.0, 68.005)[0], "AGREE")
        self.assertEqual(cv.compare("target_price", 68.0, 68.5)[0], "CONFLICT")

    def test_single_path_and_both_null(self):
        self.assertEqual(cv.compare("target_price", 68.0, None)[0], "SINGLE_PATH")
        self.assertEqual(cv.compare("target_price", None, None)[0], "BOTH_NULL")

    def test_material_alias(self):
        self.assertEqual(cv.compare("material", "42CrMo4", "42CrMo4 (AISI 4140)")[0], "AGREE")
        self.assertEqual(cv.compare("material", "42CrMo4", "CuSn12")[0], "CONFLICT")

    def test_fuzzy_part_name(self):
        outcome, sim = cv.compare("part_name", "Gearbox Output Shaft",
                                  "Gearbox Output Shaft / 齿轮箱输出轴")
        self.assertEqual(outcome, "AGREE")
        self.assertGreaterEqual(sim, 0.90)
        weak, _ = cv.compare("part_name", "Gearbox Output Shaft",
                             "Flange housing cover plate")
        self.assertIn(weak, ("LOW_CONFIDENCE", "CONFLICT"))


class TestValidateAndMerge(unittest.TestCase):
    def test_conflict_empties_critical_field(self):
        path_a = _files(drawing={"part_number": "GB-2200"}, rfq={"part_number": "GB-2202"})
        findings, merged = cv.validate(path_a, _files())
        pn = next(f for f in findings if f.field == "part_number")
        self.assertEqual(pn.outcome, "CONFLICT")
        self.assertIsNone(merged["part_number"])  # never auto-arbitrated
        qs = {q["id"]: q for q in cv.questions_for(findings)}
        # part_number conflicts -> question; absent critical fields ask too (BOTH_NULL)
        self.assertIn("field:part_number", qs)
        self.assertEqual(qs["field:part_number"]["outcome"], "CONFLICT")
        self.assertEqual(qs["field:part_number"]["suggested"], "GB-2200")  # drawing priority

    def test_human_answer_fills_merge(self):
        merged = {"part_number": None, "quantity": 120}
        out = cv.apply_answers(merged, {"field:part_number": {"value": "GB-2200"}})
        self.assertEqual(out["part_number"], "GB-2200")
        self.assertEqual(out["quantity"], 120)

    def test_clean_bundle_no_questions(self):
        fields = {"part_number": "GB-2200", "part_name": "Gearbox Output Shaft",
                  "material": "42CrMo4", "quantity": 120}
        path_a = _files(drawing=fields, rfq=dict(fields, target_price=68.0, lead_time="8 weeks"))
        findings, merged = cv.validate(path_a, dict(path_a))
        self.assertEqual(cv.questions_for(findings), [])
        self.assertEqual(merged["part_number"], "GB-2200")
        self.assertEqual(merged["target_price"], 68.0)


if __name__ == "__main__":
    unittest.main()
