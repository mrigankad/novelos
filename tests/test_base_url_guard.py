"""Connection base_url rules: https, or http only to loopback; no link-local or metadata hosts."""

from __future__ import annotations

import urllib.error

import pytest

from core.model_catalog import check_base_url


@pytest.mark.parametrize("url", [
    "https://api.openai.com/v1",
    "https://example-resource.openai.azure.com",
    "http://localhost:11434",
    "http://127.0.0.1:1234/v1",
    "http://[::1]:8080/v1",
    "http://ollama.localhost:11434",
    "us-east-1",           # Bedrock region: not a URL, passed through
    "",
])
def test_allowed_base_urls(url):
    assert check_base_url(url) == url.strip()


@pytest.mark.parametrize("url", [
    "http://api.example.com/v1",          # plaintext to a remote host
    "http://192.168.1.5:11434",           # plaintext to the LAN
    "ftp://example.com",
    "file:///etc/passwd",
    "https://",                           # no host
    "http://169.254.169.254/latest/meta-data/",
    "https://169.254.169.254/",
    "http://169.254.10.10/",
    "http://[fe80::1]/",
    "https://[fd00:ec2::254]/latest/",
    "http://100.100.100.200/latest/meta-data/",
    "http://metadata.google.internal/computeMetadata/v1/",
    "http://metadata/",
])
def test_refused_base_urls(url):
    with pytest.raises(ValueError):
        check_base_url(url)


@pytest.mark.parametrize("url", [
    "https://10.0.0.5/v1",
    "https://192.168.1.1/v1",
    "https://[fd12:3456::1]/v1",
    "https://[::ffff:10.1.2.3]/v1",
])
def test_private_literal_addresses_are_refused(url):
    with pytest.raises(ValueError):
        check_base_url(url)


def test_host_that_resolves_to_private_is_refused(monkeypatch):
    import socket

    from core import model_catalog

    def fake_getaddrinfo(host, port, *a, **kw):  # noqa: ANN001
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.1.1", 443))]

    monkeypatch.setattr(model_catalog.socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(ValueError):
        check_base_url("https://llm.internal.example/v1")


def test_host_that_resolves_to_public_is_allowed(monkeypatch):
    import socket

    from core import model_catalog

    def fake_getaddrinfo(host, port, *a, **kw):  # noqa: ANN001
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    monkeypatch.setattr(model_catalog.socket, "getaddrinfo", fake_getaddrinfo)
    assert check_base_url("https://llm.example.com/v1") == "https://llm.example.com/v1"


def test_model_listing_does_not_follow_redirects():
    """A redirect would carry the Bearer key to wherever it points, so it is refused."""
    import http.server
    import threading

    from core import model_catalog

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:9/elsewhere")
            self.end_headers()

        def log_message(self, *a):  # noqa: ANN002
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/models"
        with pytest.raises(urllib.error.HTTPError) as info:
            model_catalog._http_json(url, {"Authorization": "Bearer secret"})
        assert info.value.code == 302
    finally:
        server.shutdown()
        server.server_close()
