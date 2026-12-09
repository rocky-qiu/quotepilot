"""Idempotency: request-level replay + upload sha256 dedupe (SPEC v2 / S5)."""
from __future__ import annotations

import unittest

from core.storage import idem


class TestRequestIdempotency(unittest.TestCase):
    def test_request_roundtrip(self):
        rid = "test-req-001"
        idem.request_save(rid, "qt-abc", "completed", {"status": "completed", "x": 1})
        seen = idem.request_seen(rid)
        self.assertEqual(seen["x"], 1)
        # absent id -> None
        self.assertIsNone(idem.request_seen("test-req-absent"))

    def test_empty_request_id_never_saved(self):
        idem.request_save("", "qt-x", "completed", {})
        self.assertIsNone(idem.request_seen(""))


class TestUploadDedupe(unittest.TestCase):
    def test_same_bytes_reuse_path(self):
        import uuid
        body = f"Part No: GB-2200\nQuantity: {uuid.uuid4().hex}\n".encode()
        r1 = idem.save_upload_deduped("drawing", "a.md", body)
        r2 = idem.save_upload_deduped("drawing", "a.md", body)
        self.assertEqual(r1["path"], r2["path"])
        self.assertFalse(r1["deduped"])
        self.assertTrue(r2["deduped"])
        self.assertEqual(r1["sha256"], r2["sha256"])

    def test_different_bytes_different_path(self):
        r1 = idem.save_upload_deduped("drawing", "a.md", b"v1")
        r2 = idem.save_upload_deduped("drawing", "a.md", b"v2-different")
        self.assertNotEqual(r1["path"], r2["path"])


if __name__ == "__main__":
    unittest.main()
