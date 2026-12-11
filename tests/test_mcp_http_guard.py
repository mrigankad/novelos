"""MCP --http mode: bearer token required, Host and Origin must name this machine."""

from __future__ import annotations

import pytest
from starlette.responses import PlainTextResponse
from starlette.testclient import TestClient

from server import mcp_server

TOKEN = "t0k3n-for-tests"


async def _inner(scope, receive, send):  # noqa: ANN001 - stands in for the MCP app
    await PlainTextResponse("inner-ok")(scope, receive, send)


def _client(bind="127.0.0.1"):
    app = mcp_server.HttpAccessGuard(_inner, TOKEN, bind)
    return TestClient(app, base_url="http://127.0.0.1:8765")


def _auth(token=TOKEN):
    return {"Authorization": f"Bearer {token}"}


def test_missing_token_is_401():
    r = _client().get("/mcp")
    assert r.status_code == 401
    assert r.headers.get("www-authenticate") == "Bearer"


@pytest.mark.parametrize("header", ["Bearer wrong", "Basic abc", "Bearer ", TOKEN])
def test_wrong_or_malformed_credentials_are_401(header):
    r = _client().get("/mcp", headers={"Authorization": header})
    assert r.status_code == 401


def test_correct_bearer_reaches_the_app():
    r = _client().get("/mcp", headers=_auth())
    assert r.status_code == 200 and r.text == "inner-ok"


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8765", "attacker.localhost.evil.com"])
def test_foreign_host_is_refused_even_with_token(host):
    r = _client().get("/mcp", headers={**_auth(), "Host": host})
    assert r.status_code == 403


@pytest.mark.parametrize("host", ["localhost:8765", "127.0.0.1:8765", "[::1]:8765"])
def test_loopback_host_names_are_accepted(host):
    r = _client().get("/mcp", headers={**_auth(), "Host": host})
    assert r.status_code == 200


def test_foreign_origin_is_refused():
    r = _client().get("/mcp", headers={**_auth(), "Origin": "https://evil.example"})
    assert r.status_code == 403


def test_loopback_origin_is_accepted():
    r = _client().get("/mcp", headers={**_auth(), "Origin": "http://localhost:3000"})
    assert r.status_code == 200


def test_bound_address_is_an_allowed_host():
    client = _client(bind="192.168.1.20")
    r = client.get("/mcp", headers={**_auth(), "Host": "192.168.1.20:8765"})
    assert r.status_code == 200


def test_http_mode_refuses_to_start_without_token(monkeypatch):
    monkeypatch.delenv(mcp_server.TOKEN_ENV, raising=False)
    with pytest.raises(SystemExit):
        mcp_server.main(["--http", "--port", "8799"])
