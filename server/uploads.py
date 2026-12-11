"""Refuse oversized upload requests from Content-Length, before the body is read or spooled to disk.

Each upload route keeps its own post-read cap (the handler reads one byte past the limit). This
middleware only adds the early refusal: a request whose declared body is larger than the route's
cap plus MULTIPART_SLACK gets a 413 without its body being read. A request without a usable
Content-Length (chunked) is passed through, and the post-read cap still applies to it.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

from starlette.responses import JSONResponse

MB = 1024 * 1024
# Multipart framing (boundaries, part headers and small text fields) on top of the file itself.
MULTIPART_SLACK = 1 * MB


def _content_length(scope) -> Optional[int]:  # noqa: ANN001
    for key, value in scope.get("headers", []):
        if key == b"content-length":
            try:
                return int(value.decode("latin-1").strip())
            except ValueError:
                return None
    return None


class UploadLimitMiddleware:
    """ASGI middleware. `limits` is (path regex, cap in bytes) pairs, matched against the full path."""

    def __init__(self, app, limits: Iterable[tuple[str, int]]):  # noqa: ANN001
        self.app = app
        self.limits = [(re.compile(pattern), cap) for pattern, cap in limits]

    def _cap(self, path: str) -> Optional[int]:
        for pattern, cap in self.limits:
            if pattern.fullmatch(path):
                return cap
        return None

    async def __call__(self, scope, receive, send):  # noqa: ANN001
        if scope["type"] == "http" and scope["method"] == "POST":
            cap = self._cap(scope["path"])
            if cap is not None:
                length = _content_length(scope)
                if length is not None and length > cap + MULTIPART_SLACK:
                    response = JSONResponse({"detail": f"Uploads are limited to {cap // MB} MB."},
                                            status_code=413)
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)
