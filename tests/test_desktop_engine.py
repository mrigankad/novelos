"""Desktop engine: token gate, READY line, SPA fallback and shutdown.

The in-process tests use the ASGI app directly. The subprocess tests start
`python -m novel_os.desktop` (never the frozen exe) and talk to it over HTTP.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from novel_os import desktop
from server.desktop_ui import UIApp, resolve
from server.main import create_app

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-token-0123456789"


# ---------------------------------------------------------------- helpers

def make_ui(root: Path) -> Path:
    """A tiny export shaped like the real one: literal pages, placeholder pages and assets."""
    files = {
        "index.html": "<html>home</html>",
        "404.html": "<html>missing</html>",
        "settings.html": "<html>settings</html>",
        "p/_.html": "<html>project</html>",
        "p/_/write/_.html": "<html>write</html>",
        "p/_/audio.html": "<html>audio</html>",
        "read/_.html": "<html>reader</html>",
        "_next/static/app.js": "console.log(1)",
    }
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return root


def fake_api(scope, receive, send):  # noqa: ANN001
    """Stands in for the FastAPI app behind UIApp."""
    raise AssertionError("UIApp should not call the API for this path")


# ---------------------------------------------------------------- token gate

@pytest.fixture()
def desktop_client():
    shutdowns: list[int] = []
    app = create_app(desktop_token=TOKEN, on_shutdown=lambda: shutdowns.append(1))
    return TestClient(app), shutdowns


def test_api_refuses_without_token(desktop_client):
    client, _ = desktop_client
    assert client.get("/api/health").status_code == 401


def test_api_refuses_wrong_header(desktop_client):
    client, _ = desktop_client
    resp = client.get("/api/health", headers={"X-Novel-OS-Token": "nope"})
    assert resp.status_code == 401


def test_api_accepts_the_header(desktop_client):
    client, _ = desktop_client
    resp = client.get("/api/health", headers={"X-Novel-OS-Token": TOKEN})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True and body["version"]


def test_session_rejects_a_wrong_token(desktop_client):
    client, _ = desktop_client
    resp = client.get("/desktop/session", params={"token": "nope"}, follow_redirects=False)
    assert resp.status_code == 403
    assert "novelos_desktop" not in resp.headers.get("set-cookie", "")


def test_session_sets_cookie_then_cookie_authorises_api(desktop_client):
    client, _ = desktop_client
    resp = client.get("/desktop/session", params={"token": TOKEN}, follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/"
    cookie = resp.headers["set-cookie"]
    assert "novelos_desktop=" in cookie and "HttpOnly" in cookie and "samesite=strict" in cookie.lower()
    # TestClient keeps the cookie, like the webview does for EventSource.
    assert client.get("/api/health").status_code == 200


def test_web_mode_keeps_its_own_rules_and_ignores_the_token(monkeypatch):
    """Without a desktop token the web rules apply: a non-local client gets the existing 403,
    and a desktop token header does not open the door."""
    monkeypatch.delenv("NOVEL_OS_PASSWORD", raising=False)
    monkeypatch.setenv("NOVEL_OS_LOCAL_ONLY", "1")
    client = TestClient(create_app())  # the test client is not loopback
    resp = client.get("/api/projects", headers={"X-Novel-OS-Token": TOKEN})
    assert resp.status_code == 403
    assert "answers this computer" in resp.json()["detail"]
    assert client.get("/api/health").status_code == 200  # public in web mode


def test_shutdown_needs_the_token_and_calls_the_hook(desktop_client):
    client, shutdowns = desktop_client
    assert client.post("/api/desktop/shutdown").status_code == 401
    assert shutdowns == []
    resp = client.post("/api/desktop/shutdown", headers={"X-Novel-OS-Token": TOKEN})
    assert resp.status_code == 200
    assert shutdowns == [1]


# ---------------------------------------------------------------- SPA fallback

@pytest.fixture()
def ui(tmp_path):
    return make_ui(tmp_path / "ui")


def test_root_and_literal_pages(ui):
    assert resolve(ui, "/") == ui / "index.html"
    assert resolve(ui, "/settings") == ui / "settings.html"


def test_project_and_write_routes_use_the_placeholder_pages(ui):
    assert resolve(ui, "/p/3f9c") == ui / "p" / "_.html"
    assert resolve(ui, "/p/3f9c/write/12") == ui / "p" / "_" / "write" / "_.html"


def test_a_literal_child_page_beats_the_placeholder(ui):
    assert resolve(ui, "/p/3f9c/audio") == ui / "p" / "_" / "audio.html"


def test_reader_route_and_assets(ui):
    assert resolve(ui, "/read/tok123") == ui / "read" / "_.html"
    assert resolve(ui, "/_next/static/app.js") == ui / "_next" / "static" / "app.js"


def test_unknown_and_traversal_paths_are_not_found(ui):
    assert resolve(ui, "/nope") is None
    assert resolve(ui, "/p") is None
    assert resolve(ui, "/p/x/unknown/1") is None
    assert resolve(ui, "/../secret.txt") is None
    assert resolve(ui, "/p/%2e%2e/%2e%2e/secret") is None
    assert resolve(ui, "/p/..%5c..%5csecret") is None


def test_uiapp_serves_pages_and_passes_api_through(ui):
    seen: list[str] = []

    async def api(scope, receive, send):  # noqa: ANN001
        seen.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"api"})

    client = TestClient(UIApp(api, ui))
    page = client.get("/p/3f9c/write/12")
    assert page.status_code == 200 and "write" in page.text
    assert client.get("/nope").status_code == 404
    assert client.get("/api/health").text == "api"
    assert seen == ["/api/health"]


# ---------------------------------------------------------------- subprocess engine

def start_engine(tmp: Path, *extra: str, ui: Path | None = None, parent: int | None = None,
                 env_extra: dict | None = None) -> subprocess.Popen:
    ui_dir = ui or make_ui(tmp / "ui")
    args = [sys.executable, "-m", "novel_os.desktop", "--port", "0",
            "--data-dir", str(tmp / "data"), "--ui-dir", str(ui_dir), "--token", TOKEN]
    if parent is not None:
        args += ["--parent-pid", str(parent)]
    args += list(extra)
    env = {**os.environ, "PYTHONUNBUFFERED": "1", **(env_extra or {})}
    env.pop("NOVEL_OS_DATA_DIR", None)
    return subprocess.Popen(args, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            stdin=subprocess.DEVNULL, text=True, encoding="utf-8")


def read_lines(proc: subprocess.Popen) -> "queue.Queue[str]":
    q: queue.Queue[str] = queue.Queue()

    def pump() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            q.put(line.rstrip("\n"))
        q.put("<eof>")

    threading.Thread(target=pump, daemon=True).start()
    return q


def request(url: str, *, method: str = "GET", headers: dict | None = None):
    req = urllib.request.Request(url, method=method, headers=headers or {})
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8", "replace"), dict(resp.headers)
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8", "replace"), dict(err.headers)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return None


def test_ready_line_then_api_ui_session_and_clean_shutdown(tmp_path):
    proc = start_engine(tmp_path, parent=os.getpid())
    lines = read_lines(proc)
    try:
        first = lines.get(timeout=120)
        assert first.startswith("NOVEL_OS_READY http://127.0.0.1:"), first
        base = first.split(" ", 1)[1]
        assert base.startswith("http://127.0.0.1:")
        port = int(base.rsplit(":", 1)[1])
        assert port > 0

        auth = {"X-Novel-OS-Token": TOKEN}
        status, body, _ = request(f"{base}/api/health", headers=auth)
        assert status == 200 and json.loads(body)["ok"] is True
        assert request(f"{base}/api/health")[0] == 401

        status, body, _ = request(f"{base}/")
        assert status == 200 and "home" in body
        status, body, _ = request(f"{base}/p/x/write/1")
        assert status == 200 and "write" in body

        status, _, headers = request(f"{base}/desktop/session?token={TOKEN}")
        assert status == 302 and headers.get("location") == "/"
        assert "novelos_desktop" in headers.get("set-cookie", "")

        status, body, _ = request(f"{base}/api/desktop/shutdown", method="POST", headers=auth)
        assert status == 200
        assert proc.wait(timeout=60) == 0
        rest = []
        while True:
            item = lines.get(timeout=5)
            if item == "<eof>":
                break
            rest.append(item)
        assert rest == [], f"stdout must carry only the READY line, got {rest}"
    finally:
        if proc.poll() is None:
            proc.kill()


def test_engine_exits_when_the_parent_is_gone(tmp_path):
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    proc = start_engine(tmp_path, parent=dead.pid)
    lines = read_lines(proc)
    try:
        assert lines.get(timeout=120).startswith("NOVEL_OS_READY ")
        assert proc.wait(timeout=60) == 0
    finally:
        if proc.poll() is None:
            proc.kill()


def test_missing_index_reports_an_error_line(tmp_path):
    empty = tmp_path / "empty-ui"
    empty.mkdir()
    proc = start_engine(tmp_path, ui=empty)
    out = proc.stdout.read()
    assert proc.wait(timeout=60) != 0
    assert out.strip().startswith("NOVEL_OS_ERROR "), out
    assert "index.html" in out


def test_pid_alive_reports_the_current_process_only():
    assert desktop.pid_alive(os.getpid()) is True
    assert desktop.pid_alive(0) is False


def test_engine_stays_on_loopback_whatever_the_environment_says(tmp_path):
    """A non-loopback bind inherited from the environment must not reach the bind guard."""
    proc = start_engine(tmp_path, parent=os.getpid(), env_extra={
        "NOVEL_OS_BIND_HOST": "0.0.0.0", "NOVEL_OS_PUBLISH_ADDRESS": "0.0.0.0"})
    lines = read_lines(proc)
    try:
        first = lines.get(timeout=120)
        assert first.startswith("NOVEL_OS_READY http://127.0.0.1:"), first
        base = first.split(" ", 1)[1]
        status, _, _ = request(f"{base}/api/desktop/shutdown", method="POST",
                               headers={"X-Novel-OS-Token": TOKEN})
        assert status == 200
        assert proc.wait(timeout=60) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
