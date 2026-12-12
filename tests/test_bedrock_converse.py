"""Contract tests for AWS Bedrock via the Converse / ConverseStream API (boto3 mocked)."""

from typing import ClassVar

import llm_client
import pytest
from llm_client import LLMClient, LLMError


class FakeRuntime:
    def __init__(self, stream_events=None, reply="Hello from Bedrock"):
        self.calls = []
        self.stream_events = stream_events or []
        self.reply = reply

    def converse(self, **kw):
        self.calls.append(("converse", kw))
        return {"output": {"message": {"role": "assistant", "content": [{"text": self.reply}]}},
                "usage": {"inputTokens": 11, "outputTokens": 5}}

    def converse_stream(self, **kw):
        self.calls.append(("converse_stream", kw))
        return {"stream": iter(self.stream_events)}


@pytest.fixture
def bedrock(monkeypatch):
    for k in ("AWS_REGION", "AWS_DEFAULT_REGION", "AWS_PROFILE", "NOVEL_OS_AWS_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    state = {"runtime": FakeRuntime(), "session": None}

    class FakeSession:
        def __init__(self, profile_name=None, region_name=None):
            state["session"] = {"profile": profile_name, "region": region_name}

        def client(self, service, config=None):
            state["service"] = service
            state["config"] = config
            return state["runtime"]

    import boto3
    monkeypatch.setattr(boto3, "Session", FakeSession)
    return monkeypatch, state


def test_converse_for_non_claude_model(bedrock):
    mp, state = bedrock
    mp.setenv("AWS_REGION", "eu-central-1")
    client = LLMClient(provider="bedrock", model="meta.llama3-3-70b-instruct-v1:0")
    assert client.complete(system="be terse", user="hi") == "Hello from Bedrock"
    assert state["service"] == "bedrock-runtime"
    assert state["session"]["region"] == "eu-central-1"
    _, kw = state["runtime"].calls[0]
    assert kw["modelId"] == "meta.llama3-3-70b-instruct-v1:0"
    assert kw["system"] == [{"text": "be terse"}]
    assert kw["messages"] == [{"role": "user", "content": [{"text": "hi"}]}]
    assert kw["inferenceConfig"]["maxTokens"] == client.max_tokens
    assert client.last_usage == {"input": 11, "output": 5}


def test_existing_claude_model_id_still_works(bedrock):
    _mp, state = bedrock
    client = LLMClient(provider="bedrock", model="us.anthropic.claude-sonnet-4-5-20250929-v1:0")
    client.complete(system="s", user="u")
    assert state["runtime"].calls[0][1]["modelId"] == "us.anthropic.claude-sonnet-4-5-20250929-v1:0"


def test_profile_and_region_from_env(bedrock):
    mp, state = bedrock
    mp.setenv("AWS_PROFILE", "work")
    mp.setenv("AWS_REGION", "ap-south-1")
    LLMClient(provider="bedrock", model="amazon.nova-pro-v1:0")
    assert state["session"] == {"profile": "work", "region": "ap-south-1"}


def test_novel_os_profile_wins(bedrock):
    mp, state = bedrock
    mp.setenv("AWS_PROFILE", "default")
    mp.setenv("NOVEL_OS_AWS_PROFILE", "studio")
    LLMClient(provider="bedrock", model="amazon.nova-pro-v1:0")
    assert state["session"]["profile"] == "studio"


def test_stream_yields_text_deltas_and_usage(bedrock):
    _mp, state = bedrock
    state["runtime"] = FakeRuntime(stream_events=[
        {"messageStart": {"role": "assistant"}},
        {"contentBlockDelta": {"delta": {"text": "Hel"}, "contentBlockIndex": 0}},
        {"contentBlockDelta": {"delta": {"text": "lo"}, "contentBlockIndex": 0}},
        {"metadata": {"usage": {"inputTokens": 4, "outputTokens": 2}}},
    ])
    client = LLMClient(provider="bedrock", model="mistral.mistral-large-2407-v1:0")
    assert list(client.complete_stream(system="s", user="u", max_tokens=99)) == ["Hel", "lo"]
    kind, kw = state["runtime"].calls[0]
    assert kind == "converse_stream" and kw["inferenceConfig"]["maxTokens"] == 99
    assert client.last_usage == {"input": 4, "output": 2}


def test_stream_error_event_raises(bedrock):
    _mp, state = bedrock
    state["runtime"] = FakeRuntime(stream_events=[
        {"throttlingException": {"message": "Too many requests"}},
    ])
    with pytest.raises(LLMError) as exc:
        list(LLMClient(provider="bedrock", model="m").complete_stream("s", "u"))
    assert "Too many requests" in str(exc.value)


def test_missing_model_is_error(bedrock):
    with pytest.raises(LLMError):
        LLMClient(provider="bedrock")


def test_throttling_is_retryable():
    class Err(Exception):
        response: ClassVar[dict] = {"Error": {"Code": "ThrottlingException"}, "ResponseMetadata": {"HTTPStatusCode": 400}}

    assert llm_client.is_retryable(Err())

    class Denied(Exception):
        response: ClassVar[dict] = {"Error": {"Code": "AccessDeniedException"}, "ResponseMetadata": {"HTTPStatusCode": 403}}

    assert not llm_client.is_retryable(Denied())
