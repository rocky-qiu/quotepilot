"""Presentation-layer locale catalogue loader.

Design boundary: core/ business logic is language-agnostic. Engineer-facing
data (material grades, part numbers, GD&T notes, formulas) stays in the
original engineering English, exactly as it would arrive from an ERP/PLM.
Only the presentation layer translates UI chrome, stage labels and known
sample phrases. Unknown phrases are shown verbatim instead of being guessed.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "config.json"


def load() -> dict:
    """Return config + full locale catalogue as one JSON payload for /api/config."""
    cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
    source = ROOT / cfg.get("lang_source", "web/i18n.json")
    catalogue = json.loads(source.read_text(encoding="utf-8-sig"))

    override = os.getenv("QUOTEPILOT_LANG", "").strip()
    if override and override in catalogue.get("langs", {}):
        cfg["default_lang"] = override

    return {**cfg, **catalogue}
