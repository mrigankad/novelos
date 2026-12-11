"""Serve the exported studio (web/out) from the engine, with placeholder routes.

The desktop build exports each dynamic route once under the placeholder "_"
(see web/lib/route-params.ts): `p/_.html`, `p/_/write/_.html`, `read/_.html`. A real URL
such as `/p/3f9c/write/12` is answered by the placeholder page for its shape, and the
browser then reads the real ids from the URL.

Anything under /api or /desktop is left to the FastAPI app.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional
from urllib.parse import unquote

from starlette.responses import FileResponse, PlainTextResponse

PLACEHOLDER = "_"
APP_PREFIXES = ("/api/", "/desktop/")


def _safe_parts(url_path: str) -> Optional[list[str]]:
    parts: list[str] = []
    for raw in url_path.split("/"):
        if not raw:
            continue
        seg = unquote(raw)
        if seg in (".", "..") or any(c in seg for c in ("/", "\\", ":", "\x00")):
            return None
        parts.append(seg)
    return parts


def _walk(directory: Path, parts: list[str]) -> Optional[Path]:
    """Find the exported HTML for `parts`, trying the literal name before the placeholder."""
    if not parts:
        index = directory / "index.html"
        return index if index.is_file() else None
    head, rest = parts[0], parts[1:]
    for name in dict.fromkeys((head, PLACEHOLDER)):
        if not rest:
            page = directory / f"{name}.html"
            if page.is_file():
                return page
        child = directory / name
        if child.is_dir():
            found = _walk(child, rest)
            if found is not None:
                return found
    return None


def resolve(ui_dir: Path, url_path: str) -> Optional[Path]:
    """The file to send for a GET on `url_path`, or None for a 404."""
    parts = _safe_parts(url_path)
    if parts is None:
        return None
    if not parts:
        index = ui_dir / "index.html"
        return index if index.is_file() else None
    asset = ui_dir.joinpath(*parts)
    if asset.is_file() and _inside(ui_dir, asset):
        return asset
    return _walk(ui_dir, parts)


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


class UIApp:
    """ASGI wrapper: static studio for GET/HEAD, everything else goes to the FastAPI app."""

    def __init__(self, app, ui_dir: Path):  # noqa: ANN001
        self.app = app
        self.ui_dir = Path(ui_dir)

    async def __call__(self, scope, receive, send):  # noqa: ANN001
        if scope["type"] != "http" or scope["method"] not in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        if path == "/api" or path.startswith(APP_PREFIXES) or path == "/desktop":
            await self.app(scope, receive, send)
            return
        target = resolve(self.ui_dir, path)
        if target is not None:
            await FileResponse(target)(scope, receive, send)
            return
        not_found = self.ui_dir / "404.html"
        if not_found.is_file():
            await FileResponse(not_found, status_code=404)(scope, receive, send)
            return
        await PlainTextResponse("Not found", status_code=404)(scope, receive, send)
