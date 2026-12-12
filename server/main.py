"""Novel OS API.

    uvicorn server.main:app --port 8000 --reload

Every module in server/routers/ that defines `router` is mounted under /api.
"""

from __future__ import annotations

import asyncio
import importlib
import pkgutil
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse

from . import auth, desktop_auth, events, routers
from .config import settings
from .db import init_db
from .recovery import recover_interrupted
from .uploads import UploadLimitMiddleware

VERSION = "0.0.1"


class _GZipExceptStreams(GZipMiddleware):
    """Gzip responses, but never Server-Sent Events: compression buffers the
    stream, so browsers (which always send Accept-Encoding: gzip) would see nothing."""

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].endswith("/events"):
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    auth.check_bind()  # no non-loopback serving without NOVEL_OS_PASSWORD
    init_db()
    recover_interrupted()
    events.bind_loop(asyncio.get_running_loop())
    yield


def _static_routes_first(app: FastAPI) -> None:
    """Routers mount alphabetically, so /codex/{entry_id} could shadow /codex/proposals.
    Within each method, try more literal paths first: fewer {params}, then longer.
    Stable sort keeps the original order for everything else."""
    def key(route) -> tuple[int, int]:
        path = getattr(route, "path", "")
        return (path.count("{"), -len(path.split("{")[0]))
    app.router.routes.sort(key=key)


def _upload_limits() -> list[tuple[str, int]]:
    """Request-size caps per upload route, from the same constants the handlers enforce."""
    from .importer.parse import MAX_BYTES as IMPORT_BYTES
    from .publish.media import MAX_BYTES as MEDIA_BYTES
    from .routers.transfer import MAX_BACKUP_BYTES
    from .voice.ingest import MAX_UPLOAD_BYTES as VOICE_BYTES

    return [
        (r"/api/projects/import(/preview|/start)?", IMPORT_BYTES),
        (r"/api/projects/restore", MAX_BACKUP_BYTES),
        (r"/api/projects/[^/]+/media", MEDIA_BYTES),
        (r"/api/projects/[^/]+/voice/samples", VOICE_BYTES),
    ]


def create_app(*, desktop_token: str | None = None,
               on_shutdown: Callable[[], None] | None = None) -> FastAPI:
    """The API. With `desktop_token` (the desktop engine), /api needs that token and the
    web/Docker access rules (password, local-only) are not used at all."""
    app = FastAPI(title="Novel OS", version=VERSION, lifespan=lifespan)
    if desktop_token is None:
        @app.middleware("http")
        async def access_control(request: Request, call_next):
            ok, code, message = auth.allowed(
                request.url.path, request.client.host if request.client else None,
                request.headers.get("x-forwarded-for"), request.cookies.get(auth.COOKIE),
                request.headers.get("host"), request.headers.get("x-forwarded-host"))
            if not ok:
                return JSONResponse({"detail": message}, status_code=code)
            return await call_next(request)
    else:
        _install_desktop(app, desktop_token, on_shutdown)

    app.add_middleware(UploadLimitMiddleware, limits=_upload_limits())
    app.add_middleware(_GZipExceptStreams, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings().cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for mod in sorted(pkgutil.iter_modules(routers.__path__), key=lambda m: m.name):
        module = importlib.import_module(f"{routers.__name__}.{mod.name}")
        if hasattr(module, "router"):
            app.include_router(module.router, prefix="/api")

    _static_routes_first(app)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "ok": True, "version": VERSION}

    return app


def _install_desktop(app: FastAPI, token: str, on_shutdown: Callable[[], None] | None) -> None:
    @app.middleware("http")
    async def desktop_token_gate(request: Request, call_next):
        path = request.url.path
        if (path == "/api" or path.startswith("/api/")) and not desktop_auth.request_authorised(
                token, request.headers.get(desktop_auth.HEADER), request.cookies.get(desktop_auth.COOKIE)):
            return JSONResponse({"detail": "Missing or wrong desktop token."}, status_code=401)
        return await call_next(request)

    @app.get("/desktop/session")
    def desktop_session(given: str = Query("", alias="token")):
        """The shell opens this once with ?token=...; it sets the session cookie and goes to /."""
        if not desktop_auth.matches(token, given):
            return PlainTextResponse("Wrong desktop token.", status_code=403)
        response = RedirectResponse("/", status_code=302)
        response.set_cookie(desktop_auth.COOKIE, token, httponly=True, samesite="strict", path="/")
        return response

    @app.post("/api/desktop/shutdown")
    def desktop_shutdown() -> dict:
        if on_shutdown is not None:
            on_shutdown()
        return {"ok": True}


app = create_app()
