"""Contract tests for the CLI-login backends (codex_cli, cursor_cli, gemini_cli).

Subprocess calls are mocked: no real CLI runs and no account is touched."""

import io
import json
import subprocess

import pytest

import llm_client
from llm_client import CLI_BINARIES, LLMClient, LLMError


@pytest.fixture
def cli_env(monkeypatch):
    for _, (_, _, key_env) in llm_client.OPENAI_COMPAT_ALIASES.items():
        monkeypatch.delenv(key_env, raising=False)
    monkeypatch.setattr(llm_client.shutil, "which", lambda name: f"/usr/bin/{name}")
    return monkeypatch


class FakeProc:
    """Stands in for subprocess.Popen: stdout is a canned JSONL stream."""

    def __init__(self, lines, returncode=0):
        self.stdin = io.StringIO()
        self.stdout = io.StringIO("".join(line + "\n" for line in lines))
        self.returncode = returncode

    def wait(self):
        return self.returncode

    def poll(self):
        return self.returncode

    def kill(self):
        pass


def _popen_factory(lines, returncode=0, stderr="", seen=None):
    def factory(cmd, stdin=None, stdout=None, stderr=None, text=None, encoding=None, env=None, **kw):
        if seen is not None:
            seen["cmd"] = cmd
        if stderr is not None and stderr is not subprocess.PIPE:
            stderr.write(stderr_text)
        return FakeProc(lines, returncode)

    stderr_text = stderr
    return factory


# --- resolution, binary and offers -----------------------------------------

@pytest.mark.parametrize("name", list(CLI_BINARIES))
def test_missing_binary_is_clear_error(cli_env, name):
    cli_env.setattr(llm_client.shutil, "which", lambda n: None)
    with pytest.raises(LLMError) as exc:
        LLMClient(provider=name)
    assert CLI_BINARIES[name][0] in str(exc.value)
    assert "not found" in str(exc.value)


@pytest.mark.parametrize("name", list(CLI_BINARIES))
def test_binary_located_on_path(cli_env, name):
    client = LLMClient(provider=name, model="m1")
    assert client.provider == name
    assert client._backend == f"/usr/bin/{CLI_BINARIES[name][0]}"
    assert client.model == "m1"


def test_cli_offers_only_when_binary_present(cli_env):
    from server.routers import settings as st
    cli_env.setattr(st.shutil, "which", lambda n: "/x" if n == "gemini" else None)
    assert st._has_cli("gemini_cli") is True
    assert st._has_cli("codex_cli") is False
    assert st._has_cli("cursor_cli") is False


# --- codex_cli -----------------------------------------------------------------

def test_codex_complete_reads_last_message_file(cli_env):
    seen = {}

    def fake_run(cmd, input=None, capture_output=None, text=None, encoding=None, timeout=None, env=None):
        seen["cmd"], seen["input"], seen["timeout"] = cmd, input, timeout
        out_path = cmd[cmd.index("--output-last-message") + 1]
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write("Hello from codex")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    cli_env.setattr(llm_client.subprocess, "run", fake_run)
    client = LLMClient(provider="codex_cli", model="gpt-5")
    assert client.complete(system="be brief", user="say hi") == "Hello from codex"
    cmd = seen["cmd"]
    assert cmd[1] == "exec" and "--skip-git-repo-check" in cmd and "--ephemeral" in cmd
    assert cmd[cmd.index("--sandbox") + 1] == "read-only"
    assert cmd[cmd.index("--model") + 1] == "gpt-5"
    assert cmd[-1] == "-"
    assert "be brief" in seen["input"] and "say hi" in seen["input"]
    assert seen["timeout"] == client.timeout


def test_codex_nonzero_exit_mentions_login(cli_env):
    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="not logged in")

    cli_env.setattr(llm_client.subprocess, "run", fake_run)
    with pytest.raises(LLMError) as exc:
        LLMClient(provider="codex_cli").complete(system="s", user="u")
    assert "codex login" in str(exc.value)
    assert "not logged in" in str(exc.value)


def test_codex_timeout_raises_timeout_error(cli_env):
    def fake_run(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)

    cli_env.setattr(llm_client.subprocess, "run", fake_run)
    with pytest.raises(TimeoutError):
        LLMClient(provider="codex_cli").complete(system="s", user="u")


def test_codex_stream_yields_agent_messages(cli_env):
    lines = [
        json.dumps({"type": "thread.started", "thread_id": "t"}),
        json.dumps({"type": "item.completed", "item": {"id": "1", "type": "agent_message", "text": "Part one. "}}),
        json.dumps({"type": "item.completed", "item": {"id": "2", "type": "agent_message", "text": "Part two."}}),
        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 12, "output_tokens": 7}}),
    ]
    seen = {}
    cli_env.setattr(llm_client.subprocess, "Popen", _popen_factory(lines, seen=seen))
    client = LLMClient(provider="codex_cli")
    assert list(client.complete_stream("s", "u")) == ["Part one. ", "Part two."]
    assert "--json" in seen["cmd"]
    assert client.last_usage == {"input": 12, "output": 7}


def test_codex_stream_turn_failed_raises(cli_env):
    lines = [json.dumps({"type": "turn.failed", "error": {"message": "quota exceeded"}})]
    cli_env.setattr(llm_client.subprocess, "Popen", _popen_factory(lines, returncode=1))
    with pytest.raises(LLMError) as exc:
        list(LLMClient(provider="codex_cli").complete_stream("s", "u"))
    assert "quota exceeded" in str(exc.value)


# --- cursor_cli ----------------------------------------------------------------

def test_cursor_complete_uses_text_output(cli_env):
    seen = {}

    def fake_run(cmd, input=None, **kw):
        seen["cmd"], seen["input"] = cmd, input
        return subprocess.CompletedProcess(cmd, 0, stdout="Cursor says hi\n", stderr="")

    cli_env.setattr(llm_client.subprocess, "run", fake_run)
    assert LLMClient(provider="cursor_cli", model="sonnet-4").complete(system="s", user="say hi") == "Cursor says hi"
    cmd = seen["cmd"]
    assert cmd[1] == "-p" and "--output-format" in cmd
    assert cmd[cmd.index("--output-format") + 1] == "text"
    assert cmd[cmd.index("--model") + 1] == "sonnet-4"
    assert "say hi" in cmd[-1]          # prompt is the positional argument
    assert seen["input"] == ""


def test_cursor_stream_json_text_blocks(cli_env):
    lines = [
        json.dumps({"type": "system", "subtype": "init"}),
        json.dumps({"type": "assistant", "message": {"role": "assistant",
                    "content": [{"type": "text", "text": "Chunk A"}]}}),
        json.dumps({"type": "assistant", "message": {"role": "assistant",
                    "content": [{"type": "text", "text": "Chunk B"}]}}),
        json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "Chunk AChunk B"}),
    ]
    seen = {}
    cli_env.setattr(llm_client.subprocess, "Popen", _popen_factory(lines, seen=seen))
    assert list(LLMClient(provider="cursor_cli").complete_stream("s", "u")) == ["Chunk A", "Chunk B"]
    assert "stream-json" in seen["cmd"]


def test_cursor_result_only_when_nothing_streamed(cli_env):
    lines = [json.dumps({"type": "result", "is_error": False, "result": "whole answer"})]
    cli_env.setattr(llm_client.subprocess, "Popen", _popen_factory(lines))
    assert list(LLMClient(provider="cursor_cli").complete_stream("s", "u")) == ["whole answer"]


def test_cursor_error_result_raises(cli_env):
    lines = [json.dumps({"type": "result", "is_error": True, "result": "auth required"})]
    cli_env.setattr(llm_client.subprocess, "Popen", _popen_factory(lines, returncode=1))
    with pytest.raises(LLMError) as exc:
        list(LLMClient(provider="cursor_cli").complete_stream("s", "u"))
    assert "auth required" in str(exc.value)


# --- gemini_cli ----------------------------------------------------------------

def test_gemini_complete_parses_json_response(cli_env):
    seen = {}

    def fake_run(cmd, input=None, **kw):
        seen["cmd"], seen["input"] = cmd, input
        payload = {"response": "Gemini answer", "stats": {"models": {"m": {"tokens": {"prompt": 30, "candidates": 4}}}}}
        return subprocess.CompletedProcess(cmd, 0, stdout="Loaded cached credentials.\n" + json.dumps(payload), stderr="")

    cli_env.setattr(llm_client.subprocess, "run", fake_run)
    client = LLMClient(provider="gemini_cli", model="gemini-2.5-pro")
    assert client.complete(system="s", user="u") == "Gemini answer"
    assert "--approval-mode" in seen["cmd"] and "plan" in seen["cmd"]
    assert seen["cmd"][seen["cmd"].index("--model") + 1] == "gemini-2.5-pro"
    assert "s" in seen["input"] and "u" in seen["input"]
    assert client.last_usage == {"input": 30, "output": 4}


def test_gemini_json_error_raises(cli_env):
    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"error": "quota"}), stderr="")

    cli_env.setattr(llm_client.subprocess, "run", fake_run)
    with pytest.raises(LLMError) as exc:
        LLMClient(provider="gemini_cli").complete(system="s", user="u")
    assert "quota" in str(exc.value)


def test_gemini_stream_messages_and_usage(cli_env):
    lines = [
        json.dumps({"type": "init", "session_id": "x"}),
        json.dumps({"type": "message", "role": "user", "content": "prompt"}),
        json.dumps({"type": "message", "role": "assistant", "content": "Hel", "delta": True}),
        json.dumps({"type": "message", "role": "assistant", "content": "lo", "delta": True}),
        json.dumps({"type": "result", "status": "success",
                    "stats": {"models": {"m": {"tokens": {"prompt": 9, "candidates": 2}}}}}),
    ]
    seen = {}
    cli_env.setattr(llm_client.subprocess, "Popen", _popen_factory(lines, seen=seen))
    client = LLMClient(provider="gemini_cli")
    assert list(client.complete_stream("s", "u")) == ["Hel", "lo"]
    assert "stream-json" in seen["cmd"]
    assert client.last_usage == {"input": 9, "output": 2}


def test_gemini_stream_error_status_raises(cli_env):
    lines = [json.dumps({"type": "result", "status": "error", "error": "model unavailable"})]
    cli_env.setattr(llm_client.subprocess, "Popen", _popen_factory(lines, returncode=1))
    with pytest.raises(LLMError) as exc:
        list(LLMClient(provider="gemini_cli").complete_stream("s", "u"))
    assert "model unavailable" in str(exc.value)


def test_stream_with_no_output_raises(cli_env):
    cli_env.setattr(llm_client.subprocess, "Popen", _popen_factory([]))
    with pytest.raises(LLMError):
        list(LLMClient(provider="gemini_cli").complete_stream("s", "u"))


# --- text-only CLIs (copilot, opencode, qwen, kimi, amp) ------------------------

TEXT_CLIS = {
    "copilot_cli": ("copilot", ["--prompt"]),
    "opencode_cli": ("opencode", ["run"]),
    "qwen_cli": ("qwen", ["-p"]),
    "kimi_cli": ("kimi", ["--print", "-p"]),
    "amp_cli": ("amp", ["-x"]),
}


@pytest.mark.parametrize("name", list(TEXT_CLIS))
def test_text_cli_completion_returns_stdout(cli_env, name):
    binary, flags = TEXT_CLIS[name]
    seen = {}

    def fake_run(cmd, input=None, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout="  A short answer.\n", stderr="")

    cli_env.setattr(llm_client.subprocess, "run", fake_run)
    assert LLMClient(provider=name).complete(system="s", user="u") == "A short answer."
    assert seen["cmd"][0] == f"/usr/bin/{binary}"
    assert seen["cmd"][1:1 + len(flags)] == flags
    assert "u" in seen["cmd"][-1]          # prompt is passed as the argument


@pytest.mark.parametrize("name", list(TEXT_CLIS))
def test_text_cli_stream_yields_whole_answer(cli_env, name):
    def fake_run(cmd, input=None, **kw):
        return subprocess.CompletedProcess(cmd, 0, stdout="Whole.", stderr="")

    cli_env.setattr(llm_client.subprocess, "run", fake_run)
    assert list(LLMClient(provider=name).complete_stream("s", "u")) == ["Whole."]


@pytest.mark.parametrize("name", list(TEXT_CLIS))
def test_text_cli_missing_binary_clear_error(cli_env, name):
    cli_env.setattr(llm_client.shutil, "which", lambda n: None)
    with pytest.raises(LLMError) as exc:
        LLMClient(provider=name)
    assert TEXT_CLIS[name][0] in str(exc.value)
