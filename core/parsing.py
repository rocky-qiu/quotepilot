"""Document parsing layer.

Production: MinerU / PyMuPDF for scans, CAD views, OCR fallback.
Prototype: reads utf-8 text/markdown; if PyMuPDF is installed, PDF text is extracted.
The rest of the pipeline never sees the difference.
"""
from __future__ import annotations

import re
from pathlib import Path


def parse_document(path: str | Path) -> str:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"sample not found: {p}")
    if p.suffix.lower() == ".pdf":
        try:
            try:
                import pymupdf as fitz  # current package name
            except ImportError:
                import fitz  # legacy name, PyMuPDF < 2.x
            with fitz.open(p) as doc:
                return "\n".join(page.get_text() for page in doc)
        except ImportError:
            raise RuntimeError(
                "PDF input requires: pip install pymupdf  "
                "(or use the provided .md samples, which need no dependencies)"
            )
    return p.read_text(encoding="utf-8-sig")


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()
