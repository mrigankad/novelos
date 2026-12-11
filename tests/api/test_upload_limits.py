"""Upload requests above their cap are refused from Content-Length, before the body is read."""

from __future__ import annotations

import asyncio

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from server.uploads import MB, MULTIPART_SLACK, UploadLimitMiddleware

CAP = 2 * MB


def _app(seen: dict):
    async def inner(scope, receive, send):  # noqa: ANN001
        seen["inner"] = True
        await PlainTextResponse("ok")(scope, receive, send)

    async def guarded(scope, receive, send):  # noqa: ANN001
        await UploadLimitMiddleware(inner, [(r"/up/.*", CAP)])(scope, receive, send)

    return guarded


def test_declared_oversize_is_refused_without_reading_the_body():
    seen: dict = {}
    client = TestClient(_app(seen))
    body = b"x" * (CAP + MULTIPART_SLACK + 1)
    r = client.post("/up/file", content=body)
    assert r.status_code == 413
    assert r.json()["detail"] == "Uploads are limited to 2 MB."
    assert "inner" not in seen


def test_size_at_the_cap_plus_slack_is_passed_to_the_handler():
    seen: dict = {}
    client = TestClient(_app(seen))
    r = client.post("/up/file", content=b"x" * (CAP + MULTIPART_SLACK))
    assert r.status_code == 200 and seen.get("inner") is True


def test_receive_is_never_called_for_a_refused_request():
    calls = {"receive": 0}
    seen: dict = {}

    async def receive():  # noqa: ANN001
        calls["receive"] += 1
        return {"type": "http.request", "body": b"", "more_body": False}

    async def run():
        async def inner(scope, receive, send):  # noqa: ANN001
            seen["inner"] = True

        app = UploadLimitMiddleware(inner, [(r"/up/.*", CAP)])
        sent = []

        async def send(message):  # noqa: ANN001
            sent.append(message)

        scope = {"type": "http", "method": "POST", "path": "/up/x", "headers": [
            (b"content-length", str(CAP + MULTIPART_SLACK + 10).encode())]}
        await app(scope, receive, send)
        return sent

    sent = asyncio.run(run())
    assert sent[0]["status"] == 413
    assert calls["receive"] == 0 and "inner" not in seen


@pytest.mark.parametrize("headers", [
    [],                                              # chunked: no Content-Length, passed through
    [(b"content-length", b"not-a-number")],          # unusable: passed through
])
def test_requests_without_a_usable_length_pass_through(headers):
    seen: dict = {}

    async def inner(scope, receive, send):  # noqa: ANN001
        seen["inner"] = True

    async def run():
        app = UploadLimitMiddleware(inner, [(r"/up/.*", CAP)])
        scope = {"type": "http", "method": "POST", "path": "/up/x", "headers": headers}

        async def send(message):  # noqa: ANN001
            pass

        async def receive():  # noqa: ANN001
            return {"type": "http.request", "body": b"", "more_body": False}

        await app(scope, receive, send)

    asyncio.run(run())
    assert seen.get("inner") is True


def test_only_post_to_matching_paths_is_limited():
    mw = UploadLimitMiddleware(None, [(r"/api/projects/[^/]+/media", CAP)])
    assert mw._cap("/api/projects/abc/media") == CAP
    assert mw._cap("/api/projects/abc/media/import") is None  # a JSON route, not an upload
    assert mw._cap("/api/projects/abc/mediafoo") is None
    assert mw._cap("/api/projects/abc/chapters") is None


def test_app_limits_come_from_the_handler_constants():
    from server import main

    caps = main._upload_limits()
    from server.importer.parse import MAX_BYTES as IMPORT
    from server.publish.media import MAX_BYTES as MEDIA
    from server.routers.transfer import MAX_BACKUP_BYTES
    from server.voice.ingest import MAX_UPLOAD_BYTES as VOICE
    assert [cap for _p, cap in caps] == [IMPORT, MAX_BACKUP_BYTES, MEDIA, VOICE]


@pytest.mark.parametrize("path,cap_name", [
    ("/api/projects/p1/media", "MEDIA"),
    ("/api/projects/import", "IMPORT"),
])
def test_real_routes_refuse_declared_oversize(client, project, path, cap_name):
    from server.importer.parse import MAX_BYTES as IMPORT
    from server.publish.media import MAX_BYTES as MEDIA

    cap = {"MEDIA": MEDIA, "IMPORT": IMPORT}[cap_name]
    target = path.replace("p1", project["id"])
    r = client.post(target, content=b"x" * (cap + MULTIPART_SLACK + 1),
                    headers={"content-type": "multipart/form-data; boundary=zz"})
    assert r.status_code == 413, r.text


def test_real_upload_route_under_its_cap_is_not_refused_by_length(client, project):
    r = client.post(f"/api/projects/{project['id']}/voice/samples",
                    files={"file": ("sample.txt", b"Plain prose for the sample.", "text/plain")})
    assert r.status_code == 201
