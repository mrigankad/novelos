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


# ---- NOVEL_OS_ALLOWED_HOSTS and wildcard binds ------------------------------------------

LAN = {"studio-box", "192.168.1.20"}


@pytest.fixture
def lan(monkeypatch):
    from server import auth

    monkeypatch.setattr(auth, "_machine_names", lambda: set(LAN))
    monkeypatch.delenv(auth.ALLOWED_HOSTS_ENV, raising=False)
    return auth


@pytest.mark.parametrize("host", ["192.168.1.20:8765", "studio-box:8765", "STUDIO-BOX"])
def test_wildcard_bind_accepts_the_machines_lan_names_and_addresses(lan, host):
    r = _client(bind="0.0.0.0").get("/mcp", headers={**_auth(), "Host": host})
    assert r.status_code == 200


def test_wildcard_bind_still_refuses_a_name_that_only_resolves_here(lan):
    r = _client(bind="0.0.0.0").get("/mcp", headers={**_auth(), "Host": "attacker.example:8765"})
    assert r.status_code == 403


def test_wildcard_bind_accepts_the_machines_lan_origin(lan):
    r = _client(bind="0.0.0.0").get("/mcp", headers={**_auth(), "Origin": "http://192.168.1.20:3000"})
    assert r.status_code == 200


def test_concrete_bind_does_not_take_the_machines_other_names(lan):
    r = _client(bind="192.168.1.20").get("/mcp", headers={**_auth(), "Host": "studio-box:8765"})
    assert r.status_code == 403


def test_allowed_hosts_env_adds_names_for_host_and_origin(lan, monkeypatch):
    monkeypatch.setenv(lan.ALLOWED_HOSTS_ENV, "lan-box.local, 10.0.0.7:8765, [fd00::5]")
    client = _client(bind="127.0.0.1")
    assert client.get("/mcp", headers={**_auth(), "Host": "lan-box.local:8765"}).status_code == 200
    assert client.get("/mcp", headers={**_auth(), "Host": "10.0.0.7:8765"}).status_code == 200
    assert client.get("/mcp", headers={**_auth(), "Host": "[fd00::5]:8765"}).status_code == 200
    assert client.get("/mcp", headers={**_auth(), "Origin": "http://lan-box.local:3000"}).status_code == 200
    assert client.get("/mcp", headers={**_auth(), "Host": "other.example"}).status_code == 403


def test_allowed_hosts_are_not_a_wildcard(lan, monkeypatch):
    monkeypatch.setenv(lan.ALLOWED_HOSTS_ENV, "*")
    r = _client(bind="127.0.0.1").get("/mcp", headers={**_auth(), "Host": "evil.example"})
    assert r.status_code == 403


def test_machine_names_are_found_on_this_computer():
    from server import auth

    names = auth._machine_names()
    assert names and all(n == n.lower() and n for n in names)


def test_allowed_hosts_for_wildcard_bind_includes_loopback(lan):
    hosts = lan.allowed_hosts("0.0.0.0")
    assert {"localhost", "127.0.0.1", "::1", "studio-box", "192.168.1.20"} <= hosts
    assert "0.0.0.0" not in hosts
