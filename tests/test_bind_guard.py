"""The API refuses a non-loopback address without NOVEL_OS_PASSWORD."""

from __future__ import annotations

import pytest

from server import auth


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ("NOVEL_OS_PASSWORD", auth.BIND_HOST_ENV, auth.PUBLISH_ENV):
        monkeypatch.delenv(k, raising=False)


def test_default_loopback_starts_without_password():
    auth.check_bind()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
def test_loopback_bind_starts_without_password(monkeypatch, host):
    monkeypatch.setenv(auth.BIND_HOST_ENV, host)
    auth.check_bind()


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.20", "::"])
def test_non_loopback_bind_refused_without_password(monkeypatch, host):
    monkeypatch.setenv(auth.BIND_HOST_ENV, host)
    with pytest.raises(RuntimeError, match="NOVEL_OS_PASSWORD"):
        auth.check_bind()


def test_non_loopback_bind_allowed_with_password(monkeypatch):
    monkeypatch.setenv(auth.BIND_HOST_ENV, "0.0.0.0")
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "correct horse battery")
    auth.check_bind()


def test_published_loopback_lets_a_container_bound_to_all_interfaces_start(monkeypatch):
    """Docker compose default: bound 0.0.0.0 inside the container, published on 127.0.0.1."""
    monkeypatch.setenv(auth.BIND_HOST_ENV, "0.0.0.0")
    monkeypatch.setenv(auth.PUBLISH_ENV, "127.0.0.1")
    auth.check_bind()


def test_published_all_interfaces_is_refused_without_password(monkeypatch):
    monkeypatch.setenv(auth.BIND_HOST_ENV, "0.0.0.0")
    monkeypatch.setenv(auth.PUBLISH_ENV, "0.0.0.0")
    with pytest.raises(RuntimeError):
        auth.check_bind()


def test_app_lifespan_refuses_to_start(monkeypatch):
    from fastapi.testclient import TestClient

    from server.main import create_app

    monkeypatch.setenv(auth.BIND_HOST_ENV, "0.0.0.0")
    with pytest.raises(RuntimeError, match="NOVEL_OS_PASSWORD"):
        with TestClient(create_app()):
            pass
