"""Contract tests for azure_foundry: endpoint, api-key header, api-version, Entra fallback."""

import pytest

import llm_client
from llm_client import LLMClient, LLMError


@pytest.fixture
def foundry_env(monkeypatch):
    for k in ("AZURE_AI_FOUNDRY_API_KEY", "AZURE_OPENAI_API_KEY", "AZURE_AI_FOUNDRY_ENDPOINT", "AZURE_AI_FOUNDRY_API_VERSION"):
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


def test_key_sends_api_key_header_and_version(foundry_env):
    foundry_env.setenv("AZURE_AI_FOUNDRY_API_KEY", "fk-test-1234")
    client = LLMClient(provider="azure_foundry", model="DeepSeek-V3",
                       base_url="https://res.services.ai.azure.com/models/")
    sdk = client._backend
    assert str(sdk.base_url).rstrip("/") == "https://res.services.ai.azure.com/models"
    assert sdk.default_headers["api-key"] == "fk-test-1234"
    assert sdk.default_query == {"api-version": "2024-05-01-preview"}
    assert client.model == "DeepSeek-V3"


def test_endpoint_from_env_and_version_override(foundry_env):
    foundry_env.setenv("AZURE_AI_FOUNDRY_ENDPOINT", "https://env.services.ai.azure.com/models")
    foundry_env.setenv("AZURE_AI_FOUNDRY_API_KEY", "k")
    foundry_env.setenv("AZURE_AI_FOUNDRY_API_VERSION", "2025-01-01-preview")
    client = LLMClient(provider="azure_foundry", model="Llama-4")
    assert str(client._backend.base_url).startswith("https://env.services.ai.azure.com/models")
    assert client._backend.default_query == {"api-version": "2025-01-01-preview"}


def test_missing_endpoint_is_error(foundry_env):
    with pytest.raises(LLMError) as exc:
        LLMClient(provider="azure_foundry", model="m")
    assert "endpoint" in str(exc.value)


def test_missing_deployment_is_error(foundry_env):
    with pytest.raises(LLMError):
        LLMClient(provider="azure_foundry", base_url="https://r.services.ai.azure.com/models")


def test_no_key_uses_entra_token(foundry_env):
    foundry_env.setattr(LLMClient, "_entra_token", staticmethod(lambda: "entra-token-xyz"))
    client = LLMClient(provider="azure_foundry", model="Phi-4",
                       base_url="https://r.services.ai.azure.com/models")
    assert client._backend.api_key == "entra-token-xyz"
    assert "api-key" not in client._backend.default_headers


def test_entra_without_azure_identity_is_clear_error(foundry_env, monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **kw):
        if name.startswith("azure.identity"):
            raise ImportError("no azure-identity")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(LLMError) as exc:
        LLMClient(provider="azure_foundry", model="m", base_url="https://r.services.ai.azure.com/models")
    assert "azure-identity" in str(exc.value)


def test_completion_posts_to_chat_completions(foundry_env):
    foundry_env.setenv("AZURE_AI_FOUNDRY_API_KEY", "k")
    client = LLMClient(provider="azure_foundry", model="Mistral-large",
                       base_url="https://r.services.ai.azure.com/models")
    calls = {}

    class Completions:
        def create(self, **kw):
            calls.update(kw)
            msg = type("M", (), {"content": "bonjour"})
            choice = type("C", (), {"message": msg})
            return type("R", (), {"choices": [choice], "usage": None})

    client._backend = type("B", (), {"chat": type("Ch", (), {"completions": Completions()})})
    assert client.complete(system="s", user="u") == "bonjour"
    assert calls["model"] == "Mistral-large"
