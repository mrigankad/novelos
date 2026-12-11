"""Sign in / out and access status for the studio (see server/auth.py)."""

from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from .. import auth

router = APIRouter(tags=["auth"])

_attempts: dict[str, list[float]] = {}
MAX_ATTEMPTS = 10  # per client per 10 minutes
WINDOW_S = 600


def _count_attempt(who: str, now: float) -> bool:
    """Record an attempt for ``who``. Returns False when the client is over the limit.
    Buckets are pruned on every call, so keys whose attempts have all expired are removed."""
    for key in list(_attempts):
        fresh = [t for t in _attempts[key] if now - t < WINDOW_S]
        if fresh:
            _attempts[key] = fresh
        else:
            del _attempts[key]
    bucket = _attempts.setdefault(who, [])
    if len(bucket) >= MAX_ATTEMPTS:
        return False
    bucket.append(now)
    return True


class LoginIn(BaseModel):
    password: str


@router.get("/auth/status")
def status(request: Request) -> dict:
    required = bool(auth.password())
    authed = auth.valid(request.cookies.get(auth.COOKIE)) if required else auth.client_is_local(
        request.client.host if request.client else None, request.headers.get("x-forwarded-for"))
    return {"password_required": required, "signed_in": authed}


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response) -> dict:
    if not auth.password():
        raise HTTPException(400, "No password is set for this studio.")
    who = auth.client_ip(request.client.host if request.client else None, request.headers.get("x-forwarded-for")) or "?"
    if not _count_attempt(who, time.time()):
        raise HTTPException(429, "Too many attempts. Wait a few minutes.")
    if not auth.check_password(body.password):
        raise HTTPException(401, "That password isn't right.")
    secure = auth.cookie_secure(request.url.scheme)
    response.set_cookie(auth.COOKIE, auth.issue(), max_age=auth.SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=secure, path="/")
    return {"signed_in": True}


@router.post("/auth/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(auth.COOKIE, path="/")
    return {"signed_in": False}


@router.post("/auth/logout-all")
def logout_all(response: Response) -> dict:
    """Sign out every device: the session version is bumped, so every cookie issued before
    stops verifying, including this one."""
    auth.bump_session_version()
    response.delete_cookie(auth.COOKIE, path="/")
    return {"signed_in": False}
