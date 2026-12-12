"""The first-run model picker is skipped when the environment already names a model."""
from fastapi.testclient import TestClient


def test_env_model_true_under_fake(monkeypatch, client: TestClient):
    monkeypatch.setenv("NOVEL_OS_LLM", "fake")
    assert client.get("/api/settings/connections").json()["env_model"] is True


def test_env_model_false_with_nothing_configured(monkeypatch, client: TestClient):
    monkeypatch.delenv("NOVEL_OS_LLM", raising=False)
    import server.routers.settings as st
    monkeypatch.setattr(st, "_env_model", lambda: False)
    assert client.get("/api/settings/connections").json()["env_model"] is False


def test_env_model_ignores_bare_claude_cli(monkeypatch):
    monkeypatch.delenv("NOVEL_OS_LLM", raising=False)
    import server.routers.settings as st
    from core.llm_client import LLMClient
    monkeypatch.setattr(LLMClient, "_resolve_provider", staticmethod(lambda: "claude_cli"))
    assert st._env_model() is False
    monkeypatch.setattr(LLMClient, "_resolve_provider", staticmethod(lambda: "openrouter"))
    assert st._env_model() is True
