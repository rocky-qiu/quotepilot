"""Locale catalogue integrity tests - keeps a configurable UI honest.

Adding a language or a UI string without its translation fails here, not on
the demo screen in front of the interviewer.
"""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from core import i18n

ROOT = Path(__file__).resolve().parent.parent


class TestI18N(unittest.TestCase):
    def setUp(self):
        self.cfg = i18n.load()

    def test_config_and_catalogue_merge(self):
        self.assertIn("default_lang", self.cfg)
        self.assertIn("langs", self.cfg)
        self.assertIn("ui", self.cfg)

    def test_available_langs_are_declared(self):
        for lang in self.cfg["available_langs"]:
            self.assertIn(lang, self.cfg["langs"], f"{lang} missing label")

    def test_default_and_fallback_are_available(self):
        langs = self.cfg["available_langs"]
        self.assertIn(self.cfg["default_lang"], langs)
        self.assertIn(self.cfg["fallback_lang"], langs)

    def test_every_section_has_same_keys_per_language(self):
        for section in ("ui", "stages", "events", "tables", "terms"):
            blocks = self.cfg[section]
            for lang in self.cfg["available_langs"]:
                self.assertIn(lang, blocks, f"{section}.{lang} missing")
            if section == "terms":
                continue  # terms are optional phrase overrides
            reference = set(blocks[self.cfg["fallback_lang"]].keys())
            for lang in self.cfg["available_langs"]:
                self.assertEqual(set(blocks[lang].keys()), reference,
                                 f"{section}.{lang} key mismatch")

    def test_no_empty_translations(self):
        for lang in self.cfg["available_langs"]:
            for key, value in self.cfg["ui"][lang].items():
                self.assertTrue(str(value).strip(), f"ui.{lang}.{key} empty")

    def test_table_headers_have_same_length(self):
        for lang in self.cfg["available_langs"]:
            for name, head in self.cfg["tables"][lang].items():
                self.assertIsInstance(head, list, f"tables.{lang}.{name}")
                self.assertEqual(len(head), len(self.cfg["tables"][self.cfg["fallback_lang"]][name]))

    def test_placeholder_parity(self):
        """A {token} in one language must exist in the other, else UI shows raw braces."""
        import re
        pat = re.compile(r"\{(\w+)\}")
        en, zh = self.cfg["ui"]["en"], self.cfg["ui"]["zh"]
        for key in en:
            self.assertEqual(set(pat.findall(en[key])), set(pat.findall(zh[key])),
                             f"ui placeholder mismatch: {key}")
        for key in self.cfg["events"]["en"]:
            self.assertEqual(set(pat.findall(self.cfg["events"]["en"][key])),
                             set(pat.findall(self.cfg["events"]["zh"][key])),
                             f"events placeholder mismatch: {key}")

    def test_env_override(self):
        with patch.dict(os.environ, {"QUOTEPILOT_LANG": "en"}):
            self.assertEqual(i18n.load()["default_lang"], "en")
        with patch.dict(os.environ, {"QUOTEPILOT_LANG": "xx-not-a-lang"}):
            self.assertEqual(i18n.load()["default_lang"], self.cfg["default_lang"])

    def test_files_are_valid_json(self):
        json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
        json.loads((ROOT / "web" / "i18n.json").read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
