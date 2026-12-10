"""LLM request timeout and bounded retry (core/llm_client.py). No network."""

from __future__ import annotations

import pytest

import llm_client
from llm_client import LLMClient, LLMError, is_retryable, llm_timeout, with_retry


class _StatusError(Exception):
    def __init__(self, status: int):
        super().__init__(f"HTTP {status}")
        self.status_code = status


@pytest.fixture(autouse=True)
def fast_retry(monkeypatch):
    monkeypatch.setattr(llm_client, "LLM_RETRY_DELAYS", (0.0, 0.0))
    monkeypatch.delenv("NOVEL_OS_LLM_TIMEOUT", raising=False)


def test_default_timeout_is_120_seconds():
    assert llm_timeout() == 120.0


def test_timeout_env_override_and_bad_values(monkeypatch):
    monkeypatch.setenv("NOVEL_OS_LLM_TIMEOUT", "45")
    assert llm_timeout() == 45.0
    monkeypatch.setenv("NOVEL_OS_LLM_TIMEOUT", "soon")
    assert llm_timeout() == 120.0
    monkeypatch.setenv("NOVEL_OS_LLM_TIMEOUT", "0")
    assert llm_timeout() == 120.0


@pytest.mark.parametrize("exc", [_StatusError(429), _StatusError(500), _StatusError(503),
                                 TimeoutError("slow"), ConnectionError("reset")])
def test_retryable_failures(exc):
    assert is_retryable(exc)


@pytest.mark.parametrize("exc", [_StatusError(400), _StatusError(401), _StatusError(404),
                                 ValueError("bad"), LLMError("no key")])
def test_permanent_failures_are_not_retried(exc):
    assert not is_retryable(exc)


def test_retries_then_succeeds_with_backoff():
    sleeps: list[float] = []
    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise _StatusError(429)
        return "ok"

    assert with_retry(flaky, sleep=sleeps.append) == "ok"
    assert attempts["n"] == 3
    assert len(sleeps) == 2


def test_gives_up_after_three_tries():
    attempts = {"n": 0}

    def always_down():
        attempts["n"] += 1
        raise _StatusError(503)

    with pytest.raises(_StatusError):
        with_retry(always_down, sleep=lambda _s: None)
    assert attempts["n"] == 3


def test_permanent_error_is_raised_immediately():
    attempts = {"n": 0}

    def unauthorized():
        attempts["n"] += 1
        raise _StatusError(401)

    with pytest.raises(_StatusError):
        with_retry(unauthorized, sleep=lambda _s: None)
    assert attempts["n"] == 1


def test_complete_retries_transient_provider_error(monkeypatch):
    client = LLMClient(provider="openai", api_key="sk-test", model="gpt-x")
    calls = {"n": 0}

    def shape(system, user):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _StatusError(502)
        return "hello"

    monkeypatch.setattr(client, "_complete_openai_shape", shape)
    assert client.complete("sys", "user") == "hello"
    assert calls["n"] == 2


def test_openai_client_carries_explicit_timeout(monkeypatch):
    monkeypatch.setenv("NOVEL_OS_LLM_TIMEOUT", "30")
    client = LLMClient(provider="openai", api_key="sk-test", model="gpt-x")
    assert client.timeout == 30.0
    assert client._backend.timeout == 30.0
    assert client._backend.max_retries == 0  # retries are ours, not the SDK's


def test_anthropic_client_carries_explicit_timeout(monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.delenv("NOVEL_OS_LLM_TIMEOUT", raising=False)
    client = LLMClient(provider="anthropic", api_key="sk-ant-test")
    assert client._backend.timeout == 120.0
    assert client._backend.max_retries == 0


def test_unknown_provider_still_errors():
    with pytest.raises(LLMError):
        LLMClient(provider="nope-provider", api_key="x")
