"""CLI backends: minimal environment, guarded argv prompts, stdin fed off-thread, and a
Claude stream that times out and cleans up like the other CLI streams.

Subprocess calls are faked: no CLI runs and no account is touched."""

from __future__ import annotations

import io
import json
import subprocess
import threading

import pytest

import llm_client
from llm_client import LLMClient, LLMError


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(llm_client.shutil, "which", lambda name: f"/usr/bin/{name}")
    for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AWS_SECRET_ACCESS_KEY", "GITHUB_SECRET_TOKEN"):
        monkeypatch.setenv(k, "leaked-secret")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("HOME", "/home/writer")
    monkeypatch.setenv("CODEX_HOME", "/home/writer/.codex")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/home/writer/.claude")
    return monkeypatch


# --- environment ---------------------------------------------------------------

def test_cli_env_is_an_allowlist(env):
    got = llm_client._cli_env("codex_cli")
    assert got["PATH"] == "/usr/bin:/bin" and got["HOME"] == "/home/writer"
    assert got["CODEX_HOME"] == "/home/writer/.codex"
    for leaked in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AWS_SECRET_ACCESS_KEY", "GITHUB_SECRET_TOKEN"):
        assert leaked not in got


def test_each_cli_gets_only_its_own_auth(env):
    env.setenv("GEMINI_API_KEY", "gem")
    assert llm_client._cli_env("gemini_cli")["GEMINI_API_KEY"] == "gem"
    assert "GEMINI_API_KEY" not in llm_client._cli_env("codex_cli")
    claude = llm_client._cli_env("claude")
    assert claude["CLAUDE_CONFIG_DIR"] == "/home/writer/.claude"
    assert "ANTHROPIC_API_KEY" not in claude  # subscription login, not the paid key


def test_non_stream_cli_subprocess_receives_the_allowlisted_env(env):
    seen = {}

    def fake_run(cmd, input=None, **kw):  # noqa: ANN001
        seen["env"] = kw.get("env")
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    env.setattr(llm_client.subprocess, "run", fake_run)
    LLMClient(provider="cursor_cli").complete(system="s", user="u")
    assert seen["env"] is not None and "OPENAI_API_KEY" not in seen["env"]


# --- argv prompts ----------------------------------------------------------------

def test_overlong_argv_prompt_is_a_clear_error(env):
    client = LLMClient(provider="cursor_cli")
    with pytest.raises(LLMError, match="too long"):
        client._cli_invocation("cursor_cli", "s", "x" * (llm_client._ARGV_PROMPT_LIMIT + 10), stream=False)


def test_prompt_starting_with_dash_cannot_be_read_as_a_flag(env):
    client = LLMClient(provider="copilot_cli")
    cmd, _ = client._cli_invocation("copilot_cli", "", "--allow-all everything", stream=False)
    assert cmd[-1].startswith("\n--allow-all")


def test_stdin_capable_cli_is_not_limited_by_argv(env):
    client = LLMClient(provider="codex_cli")
    big = "x" * (llm_client._ARGV_PROMPT_LIMIT * 3)
    cmd, stdin_text = client._cli_invocation("codex_cli", "", big, stream=True)
    assert stdin_text.endswith(big) and big not in cmd


# --- streaming ---------------------------------------------------------------------

class _Sink:
    def __init__(self):
        self.text = ""
        self.closed = False
        self.thread = None

    def write(self, s):
        self.thread = threading.current_thread().name
        self.text += s

    def close(self):
        self.closed = True


class _Proc:
    def __init__(self, lines, returncode=0):
        self.stdin = _Sink()
        self.stdout = io.StringIO("".join(line + "\n" for line in lines))
        self.returncode = returncode
        self.killed = False

    def wait(self):
        return self.returncode

    def poll(self):
        return self.returncode

    def kill(self):
        self.killed = True


def _claude_lines():
    return [
        json.dumps({"type": "stream_event", "event": {"type": "content_block_delta",
                                                       "delta": {"type": "text_delta", "text": "Hi."}}}),
        json.dumps({"type": "result", "usage": {"input_tokens": 3, "output_tokens": 1}}),
    ]


def test_claude_stream_feeds_prompt_off_thread_and_yields(env):
    procs = []

    def popen(cmd, stdin=None, stdout=None, stderr=None, text=None, encoding=None, env=None, **kw):  # noqa: ANN001
        p = _Proc(_claude_lines())
        procs.append((p, env))
        return p

    env.setattr(llm_client.subprocess, "Popen", popen)
    c = LLMClient.__new__(LLMClient)
    c._backend, c.model, c.timeout, c.last_usage = "/usr/bin/claude", None, 30.0, None
    out = list(c._stream_claude_cli("system", "write the scene"))
    assert out == ["Hi."]
    proc, used_env = procs[0]
    assert "write the scene" in proc.stdin.text and proc.stdin.closed
    assert proc.stdin.thread != "MainThread"
    assert used_env is not None and "ANTHROPIC_API_KEY" not in used_env


def test_claude_stream_timeout_kills_and_raises(env):
    created = []

    def popen(cmd, stdin=None, stdout=None, stderr=None, text=None, encoding=None, env=None, **kw):  # noqa: ANN001
        p = _Proc([], returncode=-9)
        created.append(p)
        return p

    class ImmediateTimer:
        """Fires the expiry callback at once, so the timeout path runs without waiting."""

        def __init__(self, interval, fn):  # noqa: ANN001
            self.fn = fn
            self.daemon = False

        def start(self):
            self.fn()

        def cancel(self):
            pass

    env.setattr(llm_client.subprocess, "Popen", popen)
    env.setattr(llm_client.threading, "Timer", ImmediateTimer)
    c = LLMClient.__new__(LLMClient)
    c._backend, c.model, c.timeout, c.last_usage = "/usr/bin/claude", None, 30.0, None
    with pytest.raises(TimeoutError):
        list(c._stream_claude_cli("s", "u"))
    assert created[0].killed is True
