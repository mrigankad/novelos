"""Media URL import goes through the research SSRF guard and reveals nothing about failures.

No network: DNS is faked and HTTP goes through httpx.MockTransport.
"""

from __future__ import annotations

import socket

import httpx
import pytest

from server.publish import media
from server.research import browser

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
HOSTS = {"images.example.com": ["93.184.216.34"], "cdn.example.net": ["151.101.1.1"]}


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    def fake_getaddrinfo(host, port, *a, **kw):  # noqa: ANN001
        ips = HOSTS.get(host)
        if ips is None:
            raise socket.gaierror(f"no such host {host}")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]

    monkeypatch.setattr(browser.socket, "getaddrinfo", fake_getaddrinfo)


def _serve(monkeypatch, handler):
    seen: list[str] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        return handler(request)

    monkeypatch.setattr(browser, "_transport", httpx.MockTransport(wrapped))
    return seen


def _expect_generic(url):
    with pytest.raises(media.MediaError) as info:
        media.fetch_url(url)
    return str(info.value), info.value.status


def test_private_address_is_refused_before_any_request(monkeypatch):
    seen = _serve(monkeypatch, lambda req: httpx.Response(200, content=PNG,
                                                          headers={"content-type": "image/png"}))
    msg, status = _expect_generic("http://169.254.169.254/latest/meta-data/")
    assert status == 400 and msg == media.GENERIC_FETCH_ERROR
    assert seen == []


def test_redirect_to_metadata_is_refused_with_generic_message(monkeypatch):
    def handler(req):  # noqa: ANN001
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/"})

    _serve(monkeypatch, handler)
    msg, status = _expect_generic("https://images.example.com/a.png")
    assert (msg, status) == (media.GENERIC_FETCH_ERROR, 400)


def test_http_error_and_connect_error_give_the_same_message(monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(404, text="nope"))
    http_err = _expect_generic("https://images.example.com/missing.png")

    def boom(req):  # noqa: ANN001
        raise httpx.ConnectError("connection refused on port 9")

    _serve(monkeypatch, boom)
    connect_err = _expect_generic("https://images.example.com/down.png")
    assert http_err == connect_err == (media.GENERIC_FETCH_ERROR, 400)


def test_unresolvable_host_gets_the_generic_message(monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(200, content=PNG))
    assert _expect_generic("https://nowhere.invalid/a.png") == (media.GENERIC_FETCH_ERROR, 400)


def test_oversized_image_is_413(monkeypatch):
    big = b"\x89PNG\r\n\x1a\n" + b"0" * (media.MAX_BYTES + 10)
    _serve(monkeypatch, lambda req: httpx.Response(200, content=big,
                                                   headers={"content-type": "image/png"}))
    with pytest.raises(media.MediaError) as info:
        media.fetch_url("https://images.example.com/huge.png")
    assert info.value.status == 413


def test_non_image_content_is_415(monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(200, text="<html>",
                                                   headers={"content-type": "text/html"}))
    with pytest.raises(media.MediaError) as info:
        media.fetch_url("https://images.example.com/page")
    assert info.value.status == 415


def test_public_image_is_returned(monkeypatch):
    seen = _serve(monkeypatch, lambda req: httpx.Response(
        200, content=PNG, headers={"content-type": "image/png"}))
    data, ctype, name = media.fetch_url("https://cdn.example.net/pics/cover.png?v=2")
    assert data == PNG and ctype == "image/png" and name == "cover.png"
    assert seen == ["151.101.1.1"]
