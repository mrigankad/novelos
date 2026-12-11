"""Model listing connects to the address it validated (no DNS rebinding window), and never follows redirects."""

import socket
import urllib.error

import httpx
import pytest

from core import model_catalog


def _fake_dns(monkeypatch, answers):
    """getaddrinfo returns the given answers in order, one list per call, and counts the calls."""
    calls = []

    def fake(host, port, *a, **kw):  # noqa: ANN001
        calls.append(host)
        ip = answers[min(len(calls), len(answers)) - 1]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 443))]

    monkeypatch.setattr(model_catalog.socket, "getaddrinfo", fake)
    return calls


def _recording_inner(monkeypatch, body=b'{"data": [{"id": "m1"}]}'):
    seen = []

    def handler(request):  # noqa: ANN001
        seen.append({"host": request.url.host, "header_host": request.headers.get("host"),
                     "sni": request.extensions.get("sni_hostname")})
        return httpx.Response(200, content=body, headers={"content-type": "application/json"})

    monkeypatch.setattr(httpx, "HTTPTransport", lambda **kw: httpx.MockTransport(handler))
    return seen


def test_connects_to_the_validated_address_with_the_original_host_name(monkeypatch):
    calls = _fake_dns(monkeypatch, ["93.184.216.34"])
    seen = _recording_inner(monkeypatch)
    out = model_catalog._http_json("https://llm.example.com/v1/models", {"Authorization": "Bearer k"})
    assert out == {"data": [{"id": "m1"}]}
    assert seen == [{"host": "93.184.216.34", "header_host": "llm.example.com", "sni": "llm.example.com"}]
    assert calls == ["llm.example.com"]  # resolved once, for the check and the connection alike


def test_a_rebinding_answer_is_never_asked_for(monkeypatch):
    """The first answer is public and the second would be private. Only one lookup happens, so the
    private answer is never used."""
    calls = _fake_dns(monkeypatch, ["93.184.216.34", "10.0.0.5"])
    seen = _recording_inner(monkeypatch)
    model_catalog._http_json("https://rebind.example.com/v1/models", {})
    assert len(calls) == 1
    assert seen[0]["host"] == "93.184.216.34"


def test_name_resolving_to_loopback_is_refused(monkeypatch):
    _fake_dns(monkeypatch, ["127.0.0.1"])
    with pytest.raises(urllib.error.URLError):
        model_catalog._http_json("https://llm.example.com/v1/models", {})


def test_name_resolving_to_private_address_is_refused_at_connect_time(monkeypatch):
    _fake_dns(monkeypatch, ["192.168.1.9"])
    with pytest.raises(urllib.error.URLError):
        model_catalog._http_json("https://llm.example.com/v1/models", {})


def test_unresolvable_name_is_a_url_error(monkeypatch):
    def nope(host, port, *a, **kw):  # noqa: ANN001
        raise socket.gaierror("no such host")

    monkeypatch.setattr(model_catalog.socket, "getaddrinfo", nope)
    with pytest.raises(urllib.error.URLError):
        model_catalog._http_json("https://nowhere.example.com/v1/models", {})


def test_redirect_is_refused_for_a_pinned_public_host(monkeypatch):
    _fake_dns(monkeypatch, ["93.184.216.34"])

    def handler(request):  # noqa: ANN001
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/"})

    monkeypatch.setattr(httpx, "HTTPTransport", lambda **kw: httpx.MockTransport(handler))
    with pytest.raises(urllib.error.HTTPError) as info:
        model_catalog._http_json("https://llm.example.com/v1/models", {"Authorization": "Bearer k"})
    assert info.value.code == 302


def test_loopback_endpoints_are_not_pinned(monkeypatch):
    """localhost may resolve to IPv6 and IPv4 both; it is connected to by name, as before."""
    def boom(*a, **kw):  # noqa: ANN002, ANN003
        raise AssertionError("loopback names are not resolved by the catalog")

    monkeypatch.setattr(model_catalog.socket, "getaddrinfo", boom)
    assert model_catalog._is_loopback_name("localhost")
    assert model_catalog._is_loopback_name("ollama.localhost")
    assert model_catalog._is_loopback_name("127.0.0.1")
    assert model_catalog._is_loopback_name("::1")
    assert not model_catalog._is_loopback_name("llm.example.com")


def test_check_base_url_refuses_a_public_name_that_resolves_to_loopback(monkeypatch):
    _fake_dns(monkeypatch, ["127.0.0.1"])
    with pytest.raises(ValueError):
        model_catalog.check_base_url("https://llm.example.com/v1")
