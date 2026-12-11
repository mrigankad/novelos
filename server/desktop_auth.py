"""Desktop app access: one random token per engine run.

The desktop shell starts the engine with --token and opens
`/desktop/session?token=...` once. That request sets an HttpOnly cookie, and every
/api request then needs either that cookie (the browser sends it on EventSource too)
or the header `X-Novel-OS-Token`. The web and Docker modes never use this; see auth.py.
"""

from __future__ import annotations

import hmac

COOKIE = "novelos_desktop"
HEADER = "X-Novel-OS-Token"


def matches(expected: str, given: str | None) -> bool:
    """Constant-time comparison; a missing or empty value never matches."""
    if not expected or not given:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), given.encode("utf-8"))


def request_authorised(expected: str, header: str | None, cookie: str | None) -> bool:
    return matches(expected, header) or matches(expected, cookie)
