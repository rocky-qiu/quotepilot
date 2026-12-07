"""Test suite must stay hermetic: never call a live LLM from unit tests.

The project-root .env is auto-loaded by core.llm. Force an empty key here so
mock mode wins; tests that exercise live paths patch os.environ explicitly.
"""
import os

os.environ["LLM_API_KEY"] = ""
