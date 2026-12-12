"""CLI subprocesses get a minimal environment: their own documented auth variables, never another vendor's key."""

import pytest

from core import llm_client

FOREIGN = {
    "ANTHROPIC_API_KEY": "sk-ant-secret",
    "OPENAI_API_KEY": "sk-openai-secret",
    "AZURE_OPENAI_API_KEY": "azure-secret",
    "NOVEL_OS_API_KEY": "novel-secret",
    "AWS_SECRET_ACCESS_KEY": "aws-secret",
    "DATABASE_URL": "postgres://secret",
}
BASE = {"PATH": "/bin", "HOME": "/home/u", "USERPROFILE": "C:/Users/u", "APPDATA": "C:/Users/u/AppData/Roaming",
        "LOCALAPPDATA": "C:/Users/u/AppData/Local", "TEMP": "C:/Temp"}


@pytest.fixture
def environ(monkeypatch):
    def set_env(extra):
        for k in list(FOREIGN) + list(BASE) + ["CLAUDE_CONFIG_DIR", "CURSOR_API_KEY", "GH_TOKEN", "KIMI_API_KEY"]:
            monkeypatch.delenv(k, raising=False)
        for k, v in {**BASE, **FOREIGN, **extra}.items():
            monkeypatch.setenv(k, v)
    return set_env


def test_claude_keeps_its_subscription_login_variables(environ):
    environ({"CLAUDE_CONFIG_DIR": "C:/Users/u/.claude-work", "CLAUDE_CODE_OAUTH_TOKEN": "oauth-token"})
    env = llm_client._cli_env("claude")
    for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PATH", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN"):
        assert k in env, k
    assert env["CLAUDE_CONFIG_DIR"] == "C:/Users/u/.claude-work"


def test_claude_is_not_given_the_api_key_that_would_replace_the_subscription(environ):
    environ({})
    assert "ANTHROPIC_API_KEY" not in llm_client._cli_env("claude")


# qwen documents OPENAI_API_KEY as its runtime key for OpenAI-compatible mode (see docs/PROVIDERS.md).
DOCUMENTED_RUNTIME = {("qwen_cli", "OPENAI_API_KEY")}


@pytest.mark.parametrize("name", [*sorted(llm_client.CLI_BINARIES), "claude"])
def test_no_cli_receives_foreign_secrets(environ, name):
    environ({})
    env = llm_client._cli_env(name)
    for secret in FOREIGN:
        if (name, secret) in DOCUMENTED_RUNTIME:
            continue
        assert secret not in env, f"{name} was given {secret}"


@pytest.mark.parametrize("name", [*sorted(llm_client.CLI_BINARIES), "claude"])
def test_every_cli_gets_the_base_variables(environ, name):
    environ({})
    env = llm_client._cli_env(name)
    assert env["PATH"] == "/bin" and env["HOME"] == "/home/u"


@pytest.mark.parametrize("name,var", [
    ("cursor_cli", "CURSOR_API_KEY"),
    ("codex_cli", "CODEX_HOME"),
    ("copilot_cli", "GH_TOKEN"),
    ("gemini_cli", "GEMINI_API_KEY"),
    ("kimi_cli", "KIMI_CODE_HOME"),
    ("amp_cli", "AMP_API_KEY"),
    ("opencode_cli", "OPENCODE_CONFIG"),
    ("qwen_cli", "DASHSCOPE_API_KEY"),
])
def test_documented_auth_variable_reaches_its_own_cli(environ, name, var):
    environ({var: "value-for-" + name})
    assert llm_client._cli_env(name)[var] == "value-for-" + name


def test_another_clis_variable_does_not_leak(environ):
    environ({"CURSOR_API_KEY": "cursor-only"})
    assert "CURSOR_API_KEY" not in llm_client._cli_env("gemini_cli")
    assert "CURSOR_API_KEY" not in llm_client._cli_env("claude")


def test_every_cli_has_an_allowlist_entry():
    assert set(llm_client.CLI_BINARIES) <= set(llm_client._CLI_AUTH_ENV)
