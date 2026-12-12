"""Studio access control: local-only by default, password when exposed, reader links always public."""

from server import auth


def test_local_only_by_default(client, project, monkeypatch):
    monkeypatch.setenv("NOVEL_OS_LOCAL_ONLY", "1")
    r = client.get("/api/projects")  # TestClient's peer is not loopback, like a remote device
    assert r.status_code == 403 and "NOVEL_OS_PASSWORD" in r.json()["detail"]
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/read/not-a-real-token").status_code in (404, 410)  # public route, not 403


def test_forwarded_client_decides_behind_the_proxy():
    assert auth.client_is_local("127.0.0.1", None)
    assert auth.client_is_local("127.0.0.1", "::1")
    assert not auth.client_is_local("127.0.0.1", "203.0.113.9")  # a phone on the internet via Next
    assert not auth.client_is_local("192.168.1.20", None)


def test_password_mode_requires_sign_in(client, project, monkeypatch):
    monkeypatch.setenv("NOVEL_OS_LOCAL_ONLY", "1")
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "orchard")
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/auth/status").json() == {"password_required": True, "signed_in": False}
    assert client.post("/api/auth/login", json={"password": "wrong"}).status_code == 401
    r = client.post("/api/auth/login", json={"password": "orchard"})
    assert r.status_code == 200 and auth.COOKIE in r.cookies
    assert client.get("/api/projects").status_code == 200
    assert client.get("/api/auth/status").json()["signed_in"] is True
    client.post("/api/auth/logout")
    client.cookies.clear()
    assert client.get("/api/projects").status_code == 401


def test_tampered_or_expired_sessions_fail(monkeypatch):
    token = auth.issue()
    assert auth.valid(token)
    v, exp, ver, sig = token.split(".")
    assert not auth.valid(f"{v}.{int(exp) + 999}.{ver}.{sig}")
    assert not auth.valid(f"{v}.{exp}.{ver}.{'0' * len(sig)}")
    assert not auth.valid("garbage")
    assert not auth.valid(f"v1.{exp}.{sig}")  # old format, issued before the version field


def test_changing_the_password_ends_existing_sessions(monkeypatch):
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "orchard")
    token = auth.issue()
    assert auth.valid(token)
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "a-new-password")
    assert not auth.valid(token)


def test_bumping_the_session_version_ends_existing_sessions(monkeypatch):
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "orchard")
    token = auth.issue()
    assert auth.valid(token)
    auth.bump_session_version()
    assert not auth.valid(token)
    assert auth.valid(auth.issue())


def test_logout_all_signs_out_every_device(client, project, monkeypatch):
    from server.routers import auth as auth_router
    auth_router._attempts.clear()
    monkeypatch.setenv("NOVEL_OS_LOCAL_ONLY", "1")
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "orchard")
    assert client.post("/api/auth/login", json={"password": "orchard"}).status_code == 200
    other_device = auth.issue()  # a cookie from another browser, issued before the logout
    assert client.get("/api/projects").status_code == 200
    assert client.post("/api/auth/logout-all").status_code == 200
    client.cookies.clear()
    assert client.get("/api/projects").status_code == 401
    assert not auth.valid(other_device)


def test_login_rate_limit_drops_expired_buckets(monkeypatch):
    from server.routers import auth as auth_router
    auth_router._attempts.clear()
    auth_router._attempts["stale.example"] = [1.0, 2.0]  # long expired
    auth_router._count_attempt("fresh.example", 10_000.0)
    assert "stale.example" not in auth_router._attempts
    assert auth_router._attempts == {"fresh.example": [10_000.0]}


def test_login_is_rate_limited(client, monkeypatch):
    from server.routers import auth as auth_router
    auth_router._attempts.clear()
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "orchard")
    codes = [client.post("/api/auth/login", json={"password": "nope"}).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[-1] == 429


def test_spoofed_first_forwarded_hop_does_not_grant_local_access():
    # A remote caller sends "X-Forwarded-For: 127.0.0.1"; Next appends the real address.
    assert not auth.client_is_local("127.0.0.1", "127.0.0.1, 203.0.113.9")
    assert not auth.client_is_local("127.0.0.1", "10.0.0.1, 203.0.113.9")
    assert auth.client_ip("127.0.0.1", "127.0.0.1, 203.0.113.9") == "203.0.113.9"


def test_last_forwarded_hop_from_loopback_proxy_is_trusted():
    assert auth.client_is_local("127.0.0.1", "203.0.113.9, 127.0.0.1")


def test_forwarded_header_from_direct_remote_peer_is_ignored():
    assert not auth.client_is_local("203.0.113.50", "127.0.0.1")
    assert auth.client_ip("203.0.113.50", "127.0.0.1") == "203.0.113.50"


def test_spoofed_header_cannot_dodge_password_gate(monkeypatch):
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "orchard")
    ok, code, _ = auth.allowed("/api/projects", "127.0.0.1", "127.0.0.1, 203.0.113.9", None)
    assert not ok and code == 401
    monkeypatch.delenv("NOVEL_OS_PASSWORD")
    monkeypatch.setenv("NOVEL_OS_LOCAL_ONLY", "1")
    ok, code, _ = auth.allowed("/api/projects", "127.0.0.1", "127.0.0.1, 203.0.113.9", None)
    assert not ok and code == 403

def test_login_rate_limit_keys_on_trusted_ip(client, monkeypatch):
    from server.routers import auth as auth_router
    auth_router._attempts.clear()
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "orchard")
    monkeypatch.setenv("NOVEL_OS_LOCAL_ONLY", "1")
    # Rotating the spoofed first hop must not reset the counter for the real client.
    codes = []
    for i in range(12):
        r = client.post("/api/auth/login", json={"password": "nope"},
                        headers={"x-forwarded-for": f"10.9.9.{i}, 203.0.113.9"})
        codes.append(r.status_code)
    assert codes[-1] == 429
    # TestClient's peer is not loopback, so the header is ignored and the peer keys the limit.
    assert "testclient" in auth_router._attempts
    assert not any(k.startswith("10.9.9.") for k in auth_router._attempts)


def test_cookie_secure_ignores_x_forwarded_proto(client, monkeypatch):
    from server.routers import auth as auth_router
    auth_router._attempts.clear()
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "orchard")
    monkeypatch.delenv("NOVEL_OS_COOKIE_SECURE", raising=False)
    r = client.post("/api/auth/login", json={"password": "orchard"}, headers={"x-forwarded-proto": "https"})
    assert r.status_code == 200
    assert "secure" not in r.headers["set-cookie"].lower()


def test_cookie_secure_env_setting(monkeypatch):
    monkeypatch.delenv("NOVEL_OS_COOKIE_SECURE", raising=False)
    assert auth.cookie_secure("https") is True
    assert auth.cookie_secure("http") is False
    monkeypatch.setenv("NOVEL_OS_COOKIE_SECURE", "1")
    assert auth.cookie_secure("http") is True
    monkeypatch.setenv("NOVEL_OS_COOKIE_SECURE", "0")
    assert auth.cookie_secure("https") is False


def test_session_secret_is_created_once_with_restricted_mode(tmp_path, monkeypatch):
    import os

    from server.config import settings
    monkeypatch.delenv("NOVEL_OS_SECRET", raising=False)
    monkeypatch.setenv("NOVEL_OS_DATA_DIR", str(tmp_path))
    settings.cache_clear()
    first = auth._secret()
    path = settings().data_dir / ".session_secret"
    assert path.exists() and path.read_bytes().strip() == first
    if os.name == "posix":
        assert (path.stat().st_mode & 0o777) == 0o600
    assert auth._secret() == first  # re-read, never regenerated


def test_session_secret_reads_existing_file_instead_of_overwriting(tmp_path, monkeypatch):
    from server.config import settings
    monkeypatch.delenv("NOVEL_OS_SECRET", raising=False)
    monkeypatch.setenv("NOVEL_OS_DATA_DIR", str(tmp_path))
    settings.cache_clear()
    path = settings().data_dir / ".session_secret"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("already-written-by-another-process", encoding="utf-8")
    assert auth._secret() == b"already-written-by-another-process"
    assert path.read_text(encoding="utf-8") == "already-written-by-another-process"


def test_session_secret_race_loser_reads_winner(tmp_path, monkeypatch):
    """Simulate losing the O_EXCL race: the file appears between the exists() check and create."""
    from server.config import settings
    monkeypatch.delenv("NOVEL_OS_SECRET", raising=False)
    monkeypatch.setenv("NOVEL_OS_DATA_DIR", str(tmp_path))
    settings.cache_clear()
    path = settings().data_dir / ".session_secret"
    path.parent.mkdir(parents=True, exist_ok=True)
    import os as _os
    real_open = _os.open
    calls = {"n": 0}

    def racing_open(p, flags, mode=0o777):
        if str(p) == str(path) and calls["n"] == 0:
            calls["n"] += 1
            path.write_text("winner-key", encoding="utf-8")
            raise FileExistsError(p)
        return real_open(p, flags, mode)

    monkeypatch.setattr(auth.os, "open", racing_open)
    assert auth._secret() == b"winner-key"


def _local(host, forwarded_host=None):
    return auth.allowed("/api/projects", "127.0.0.1", None, None, host, forwarded_host)


def test_local_only_mode_refuses_a_rebound_host_name(monkeypatch):
    monkeypatch.delenv("NOVEL_OS_PASSWORD", raising=False)
    monkeypatch.delenv(auth.ALLOWED_HOSTS_ENV, raising=False)
    monkeypatch.setenv("NOVEL_OS_LOCAL_ONLY", "1")
    for good in ("localhost:3000", "127.0.0.1:8000", "[::1]:8000"):
        assert _local(good)[0]
    assert _local("127.0.0.1:8000", "localhost:3000")[0]  # through the Next proxy
    assert _local("attacker.example:8000")[1] == 403
    assert _local("127.0.0.1:8000", "attacker.example:3000")[1] == 403
    assert _local(None)[1] == 403
    assert auth.allowed("/api/read/x", "127.0.0.1", None, None, "attacker.example")[0]  # reader links stay public
    monkeypatch.setenv(auth.ALLOWED_HOSTS_ENV, "novel.local")
    assert _local("novel.local:3000")[0]


def test_the_app_passes_the_host_headers_to_the_check(monkeypatch):
    from fastapi.testclient import TestClient

    from server.main import create_app

    monkeypatch.delenv("NOVEL_OS_PASSWORD", raising=False)
    monkeypatch.setenv("NOVEL_OS_LOCAL_ONLY", "1")
    app = create_app()

    async def from_loopback(scope, receive, send):
        await app({**scope, "client": ("127.0.0.1", 5000)}, receive, send)

    c = TestClient(from_loopback, base_url="http://localhost:8000")
    path = "/api/no-such-route"  # 404 means the request got past access control
    assert c.get(path).status_code == 404
    assert c.get(path, headers={"host": "attacker.example"}).status_code == 403
    assert c.get(path, headers={"x-forwarded-host": "attacker.example"}).status_code == 403


def test_sign_out_everywhere_needs_a_session(client, monkeypatch):
    monkeypatch.setenv("NOVEL_OS_PASSWORD", "orchard")
    before = auth.session_version()
    client.cookies.clear()
    assert client.post("/api/auth/logout-all").status_code == 401
    assert client.post("/api/auth/logout-all/").status_code in (401, 404)
    assert auth.session_version() == before
