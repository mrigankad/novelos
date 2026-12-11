"""Live smoke tests for the CLI-login backends. They call the real CLIs and spend
their quota, so they are skipped unless NOVEL_OS_LIVE=1 and the binary is on PATH.

Run with: NOVEL_OS_LIVE=1 python -m pytest -m live
"""

import os
import shutil

import pytest

from llm_client import LLMClient

live = pytest.mark.live
requires_live = pytest.mark.skipif(os.environ.get("NOVEL_OS_LIVE") != "1", reason="set NOVEL_OS_LIVE=1 to run")


@live
@requires_live
@pytest.mark.parametrize("provider, binary", [("codex_cli", "codex"), ("gemini_cli", "gemini")])
def test_cli_round_trip(provider, binary):
    if not shutil.which(binary):
        pytest.skip(f"{binary} is not on PATH")
    client = LLMClient(provider=provider, max_tokens=40)
    text = client.complete(system="You are terse.", user="Reply with the single word: pong")
    assert "pong" in text.lower()
