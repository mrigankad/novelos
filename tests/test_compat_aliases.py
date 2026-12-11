"""Contract test for every OpenAI-compatible alias: base URL, bearer auth, request shape,
streaming chunks and catalogue consistency. The OpenAI SDK call is mocked."""

import pytest

import llm_client
from llm_client import OPENAI_COMPAT_ALIASES, LLMClient
from server.routers import settings as st

ALIAS_IDS = sorted(OPENAI_COMPAT_ALIASES)


@pytest.mark.parametrize("name", ALIAS_IDS)
def test_alias_request_shape_and_auth(name, monkeypatch):
    base, default_model, key_env = OPENAI_COMPAT_ALIASES[name]
    for _, (_, _, env) in OPENAI_COMPAT_ALIASES.items():
        monkeypatch.delenv(env, raising=False)
    monkeypatch.delenv("NOVEL_OS_API_KEY", raising=False)
    monkeypatch.delenv(f"{name.upper()}_BASE_URL", raising=False)
    monkeypatch.setenv(key_env, "key-for-" + name)
    client = LLMClient(provider=name)
    assert client.model == default_model
    sdk = client._backend
    expected = llm_client.ollama_local_base() + "/v1" if name == "ollama" else base
    # the SDK normalises the host to lower case
    assert str(sdk.base_url).rstrip("/").lower() == expected.rstrip("/").lower()
    assert sdk.api_key == "key-for-" + name

    seen = {}

    class Completions:
        def create(self, **kw):
            seen.update(kw)
            if kw.get("stream"):
                def chunks():
                    for text in ("Hi ", "there"):
                        delta = type("D", (), {"content": text})
                        yield type("E", (), {"choices": [type("C", (), {"delta": delta})]})
                return chunks()
            msg = type("M", (), {"content": "Hi there"})
            return type("R", (), {"choices": [type("C", (), {"message": msg})], "usage": None})

    client._backend = type("B", (), {"chat": type("Ch", (), {"completions": Completions()})})
    assert client.complete(system="sys", user="usr") == "Hi there"
    assert seen["model"] == default_model
    assert seen["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "usr"}]
    assert list(client.complete_stream("sys", "usr")) == ["Hi ", "there"]
    assert seen["stream"] is True


@pytest.mark.parametrize("name", sorted(st.COMPAT_META))
def test_catalogue_matches_alias(name):
    entry = next(p for p in st.PROVIDERS if p["id"] == name)
    base, model, _ = OPENAI_COMPAT_ALIASES[name]
    assert entry["default_base_url"] == base and entry["default_model"] == model
    assert entry["group"] in {"CLI logins", "Model makers", "Clouds", "Inference hosts", "Gateways",
                              "Enterprise clouds", "Local runtimes"}
    assert entry["label"] and entry["description"] and entry["help_url"].startswith("https://")
    assert ("api_key" in entry["fields"]) == entry["needs_key"] or name in st._NEEDS_BASE


def test_every_provider_has_a_group():
    assert all(p.get("group") for p in st.PROVIDERS)
    assert len({p["id"] for p in st.PROVIDERS}) == len(st.PROVIDERS)
