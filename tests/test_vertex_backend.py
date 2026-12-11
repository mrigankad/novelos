"""Contract tests for the vertex provider (google-genai with vertexai=True), SDK mocked."""

import pytest

from google import genai

import llm_client
from llm_client import LLMClient, LLMError


class FakeModels:
    def __init__(self):
        self.calls = []

    def generate_content(self, **kw):
        self.calls.append(kw)
        return type("R", (), {"text": "Vertex says hi", "usage_metadata": None})


class FakeGenaiClient:
    last = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.models = FakeModels()
        FakeGenaiClient.last = self


@pytest.fixture
def vertex_env(monkeypatch):
    for k in ("GOOGLE_CLOUD_PROJECT", "VERTEX_PROJECT", "GOOGLE_CLOUD_LOCATION", "VERTEX_LOCATION"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(genai, "Client", FakeGenaiClient)
    return monkeypatch


def test_vertex_client_uses_project_and_location(vertex_env):
    vertex_env.setenv("GOOGLE_CLOUD_PROJECT", "proj-1")
    vertex_env.setenv("GOOGLE_CLOUD_LOCATION", "europe-west4")
    client = LLMClient(provider="vertex")
    kw = FakeGenaiClient.last.kwargs
    assert kw["vertexai"] is True
    assert kw["project"] == "proj-1" and kw["location"] == "europe-west4"
    assert "api_key" not in kw
    assert client.model == llm_client.DEFAULT_GEMINI_MODEL


def test_location_defaults_and_connection_base_url_is_project(vertex_env):
    LLMClient(provider="vertex", base_url="proj-from-connection", model="gemini-2.5-pro")
    kw = FakeGenaiClient.last.kwargs
    assert kw["project"] == "proj-from-connection"
    assert kw["location"] == "us-central1"


def test_missing_project_is_error(vertex_env):
    with pytest.raises(LLMError) as exc:
        LLMClient(provider="vertex")
    assert "GOOGLE_CLOUD_PROJECT" in str(exc.value)


def test_complete_sends_system_instruction(vertex_env):
    vertex_env.setenv("GOOGLE_CLOUD_PROJECT", "p")
    client = LLMClient(provider="vertex", model="gemini-2.5-flash")
    assert client.complete(system="be brief", user="hi") == "Vertex says hi"
    call = FakeGenaiClient.last.models.calls[0]
    assert call["model"] == "gemini-2.5-flash"
    assert call["contents"] == "hi"
    assert call["config"].system_instruction == "be brief"
