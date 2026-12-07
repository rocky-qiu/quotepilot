"""Selectable LLM mode: request-level override beats .env, isolated per thread."""
from __future__ import annotations

import os
import threading
import unittest
from unittest import mock

from core import llm, pipeline

LIVE_ENV = {"LLM_API_KEY": "sk-test", "LLM_BASE_URL": "https://example.invalid/v1"}


class TestModeConfig(unittest.TestCase):
    def test_auto_follows_env(self):
        with mock.patch.dict(os.environ, LIVE_ENV):
            self.assertEqual(llm.mode(), "live")

    def test_explicit_mock_overrides_env(self):
        with mock.patch.dict(os.environ, LIVE_ENV):
            events = []
            draft = pipeline.run(mode="mock", on_event=lambda e: events.append(e))
            self.assertEqual(llm.mode(), "live")  # env untouched after request
            parse = next(e for e in events if e.stage == "parse" and e.status == "done")
            self.assertEqual(parse.payload["llm_mode"], "mock")
            self.assertEqual(draft.part_number, "GB-2200")
            self.assertAlmostEqual(draft.total_eur, 7481.01, places=2)

    def test_explicit_live_overrides_missing_key(self):
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "", "LLM_BASE_URL": ""}):
            with llm.use_mode("live"):
                self.assertEqual(llm.mode(), "live")

    def test_override_is_thread_local(self):
        with mock.patch.dict(os.environ, LIVE_ENV):
            seen = {}

            def worker(name, selected):
                with llm.use_mode(selected):
                    seen[name] = llm.mode()

            threads = [threading.Thread(target=worker, args=("a", "mock")),
                       threading.Thread(target=worker, args=("b", "auto"))]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(seen, {"a": "mock", "b": "live"})


if __name__ == "__main__":
    unittest.main()
