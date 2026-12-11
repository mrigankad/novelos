"""Research fetcher SSRF guard: private targets are refused, redirects are re-checked.

No network: DNS is faked with monkeypatch and HTTP goes through httpx.MockTransport.
"""

from __future__ import annotations

import socket

import httpx
import pytest

from server.research import browser

PUBLIC = "93.184.216.34"
HOSTS = {"example.com": [PUBLIC], "news.example.org": ["151.101.1.1"]}


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    calls: list[str] = []

    def fake_getaddrinfo(host, port, *a, **kw):  # noqa: ANN001
        calls.append(host)
        ips = HOSTS.get(host)
        if ips is None:
            raise socket.gaierror(f"no such host {host}")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]

    monkeypatch.setattr(browser.socket, "getaddrinfo", fake_getaddrinfo)
    browser.clear_cache()
    yield calls
    browser.clear_cache()


@pytest.fixture
def served(monkeypatch):
    """Install a MockTransport; returns the list of URLs the client actually requested."""
    seen: list[str] = []
    routes: dict[str, httpx.Response] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        # The pinned transport connects to the IP; rebuild the URL the caller asked for
        # from the Host header so assertions stay about host names.
        original = f"{request.url.scheme}://{request.headers['host']}{request.url.raw_path.decode()}"
        seen.append(original)
        resp = routes.get(original)
        if resp is None:
            return httpx.Response(404, text="not found")
        return resp

    monkeypatch.setattr(browser, "_transport", httpx.MockTransport(handler))
    return seen, routes


@pytest.mark.parametrize("ip", [
    "127.0.0.1", "127.8.9.10", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254",
    "0.0.0.0", "224.0.0.1", "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1", "::ffff:10.1.2.3",
    "100.64.0.1", "not-an-ip",
])
def test_private_and_reserved_addresses_are_refused(ip):
    assert browser.is_public_ip(ip) is False


@pytest.mark.parametrize("ip", [PUBLIC, "151.101.1.1", "2606:4700:4700::1111"])
def test_public_addresses_are_allowed(ip):
    assert browser.is_public_ip(ip) is True


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/admin",
    "http://169.254.169.254/latest/meta-data/",
    "http://[::1]:8080/",
    "http://10.0.0.7/",
    "file:///etc/passwd",
    "ftp://example.com/x",
])
def test_check_url_rejects_private_or_non_http(url):
    with pytest.raises(browser.FetchError):
        browser.check_url(url)


def test_check_url_rejects_host_resolving_to_private(fake_dns, monkeypatch):
    HOSTS["internal.example"] = ["10.1.1.1"]
    try:
        with pytest.raises(browser.FetchError):
            browser.check_url("https://internal.example/page")
    finally:
        HOSTS.pop("internal.example", None)


def test_check_url_rejects_when_any_resolved_address_is_private():
    HOSTS["mixed.example"] = [PUBLIC, "192.168.0.9"]
    try:
        with pytest.raises(browser.FetchError):
            browser.check_url("https://mixed.example/")
    finally:
        HOSTS.pop("mixed.example", None)


def test_check_url_accepts_public_host():
    browser.check_url("https://example.com/article")  # no exception


def test_fetch_refuses_private_target_before_any_request(served):
    seen, _ = served
    with pytest.raises(browser.FetchError):
        browser.fetch("http://127.0.0.1:8000/api/projects")
    assert seen == []


def test_redirect_to_private_address_is_refused(served):
    seen, routes = served
    routes["https://example.com/start"] = httpx.Response(
        302, headers={"location": "http://127.0.0.1:8000/api/projects"})
    with pytest.raises(browser.FetchError):
        browser._fetch_http("https://example.com/start")
    assert "http://127.0.0.1:8000/api/projects" not in seen


def test_redirect_to_metadata_address_is_refused(served):
    seen, routes = served
    routes["https://example.com/a"] = httpx.Response(
        307, headers={"location": "http://169.254.169.254/latest/meta-data/"})
    with pytest.raises(browser.FetchError):
        browser._fetch_http("https://example.com/a")
    assert all("169.254" not in u for u in seen)


def test_redirect_chain_is_capped(served):
    _, routes = served
    for i in range(browser.MAX_REDIRECTS + 2):
        routes[f"https://example.com/hop{i}"] = httpx.Response(
            302, headers={"location": f"https://example.com/hop{i + 1}"})
    with pytest.raises(browser.FetchError, match="Too many redirects"):
        browser._fetch_http("https://example.com/hop0")


def test_public_redirect_is_followed(served):
    _, routes = served
    routes["https://example.com/old"] = httpx.Response(301, headers={"location": "/new"})
    routes["https://example.com/new"] = httpx.Response(
        200, headers={"content-type": "text/html; charset=utf-8"},
        text="<html><title>New</title><body><p>Hello there.</p></body></html>")
    page = browser._fetch_http("https://example.com/old")
    assert page.title == "New"
    assert "Hello there." in page.text
    assert page.url == "https://example.com/new"


def test_robots_on_private_origin_disallows_everything(served):
    seen, _ = served
    assert browser.allowed("http://192.168.1.10/some/page") is False
    assert all("192.168" not in u for u in seen)


def test_robots_redirect_to_private_is_disallowed(served):
    _, routes = served
    routes["https://example.com/robots.txt"] = httpx.Response(
        302, headers={"location": "http://10.0.0.1/robots.txt"})
    assert browser.allowed("https://example.com/page") is False


class _FakeRoute:
    def __init__(self):
        self.outcome = None

    def abort(self):
        self.outcome = "abort"

    def fulfill(self, **kw):
        self.outcome = "fulfill"
        self.kw = kw


class _FakeRequest:
    def __init__(self, url, resource_type="document"):
        self.url = url
        self.resource_type = resource_type


def test_playwright_guard_blocks_non_document_requests():
    r = _FakeRoute()
    browser.route_guard(r, _FakeRequest("https://example.com/app.js", "script"))
    assert r.outcome == "abort"


def test_playwright_guard_blocks_private_document():
    r = _FakeRoute()
    browser.route_guard(r, _FakeRequest("http://127.0.0.1/", "document"))
    assert r.outcome == "abort"


def test_playwright_guard_allows_public_document(monkeypatch):
    monkeypatch.setattr(browser, "_transport", httpx.MockTransport(
        lambda req: httpx.Response(200, headers={"content-type": "text/html"}, text="<p>x</p>")))
    r = _FakeRoute()
    browser.route_guard(r, _FakeRequest("https://example.com/", "document"))
    assert r.outcome == "fulfill" and r.kw["status"] == 200


def test_connection_is_pinned_to_the_validated_address(monkeypatch):
    """The socket goes to the validated IP; Host and SNI keep the original name."""
    pinned: list[tuple[str, str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        pinned.append((request.url.host, request.headers["host"],
                       request.extensions.get("sni_hostname", "")))
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<p>hi</p>")

    monkeypatch.setattr(browser, "_transport", httpx.MockTransport(handler))
    browser._get_once("https://example.com/a", {})
    assert pinned == [(PUBLIC, "example.com", "example.com")]


def test_dns_rebinding_between_check_and_connect_is_not_possible(monkeypatch):
    """Resolution happens once per hop. A second answer that is private is never used."""
    answers = iter([[PUBLIC], ["127.0.0.1"], ["127.0.0.1"]])
    lookups: list[str] = []

    def rebinding_getaddrinfo(host, port, *a, **kw):  # noqa: ANN001
        lookups.append(host)
        ips = next(answers)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]

    seen_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(request.url.host)
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<p>ok</p>")

    monkeypatch.setattr(browser.socket, "getaddrinfo", rebinding_getaddrinfo)
    monkeypatch.setattr(browser, "_transport", httpx.MockTransport(handler))
    r = browser._get_checked("https://example.com/x", {})
    assert r.status == 200
    assert lookups == ["example.com"]
    assert seen_hosts == [PUBLIC]

