"""Material normalization: equivalent spellings must match the price table."""
import unittest

from core.materials import material_matches, normalize_material


class NormalizeMaterialTest(unittest.TestCase):
    def test_thickness_suffix_stripped(self):
        self.assertEqual(
            normalize_material("ALUMINIUM 6061-T6, 10 THK PLATE."), "al6061t6")

    def test_aluminium_alias(self):
        self.assertEqual(normalize_material("Al6061"), "al6061")

    def test_match_drawing_note_to_price_row(self):
        self.assertTrue(material_matches(
            "Al6061", "ALUMINIUM 6061-T6, 10 THK PLATE."))

    def test_match_steel_variants(self):
        self.assertTrue(material_matches("42CrMo4", "42CrMo4+QT"))
        self.assertTrue(material_matches("CuSn12", "CuSn12 (bronze)"))

    def test_no_false_positive(self):
        self.assertFalse(material_matches("Al6061", "C45 steel"))
        self.assertFalse(material_matches("", "C45"))
        self.assertFalse(material_matches("C45", ""))


if __name__ == "__main__":
    unittest.main()
