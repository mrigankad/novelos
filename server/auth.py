"""Studio access control.

Novel OS is a single-author studio. Two modes:

* No NOVEL_OS_PASSWORD (default): the studio only answers requests that come
  from this computer. Beta-reader links (/api/read/...) work from anywhere.
* NOVEL_OS_LOCAL_ONLY=0 (no password): answer any device. Only for a trusted
  private network or Docker on your own machine; anyone who can reach it can
  use the studio.
* NOVEL_OS_PASSWORD set: any device may use the studio after signing in; the
  session is an HttpOnly, HMAC-signed cookie. Reader links stay public.

Requests arrive through the Next.js proxy, so the original client address is
the last X-Forwarded-For hop when the direct peer is loopback (the proxy).
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import ipaddress
import os
import secrets
import time

from .config import settings

COOKIE = "novelos_session"
SESSION_DAYS = 30
# Always public: reader links, health, and signing in.
PUBLIC_PREFIXES = ("/api/read/", "/api/health", "/api/auth/")
# Under /api/auth/ but only for someone already allowed in: it ends every session.
PROTECTED_PATHS = ("/api/auth/logout-all",)


def password() -> str:
    return os.environ.get("NOVEL_OS_PASSWORD", "")


def _read_secret(path) -> bytes:
    return path.read_text(encoding="utf-8").strip().encode()


def _secret() -> bytes:
    """Signing key: NOVEL_OS_SECRET, else a random key persisted in the data dir.

    The file is created with O_EXCL (so two processes starting at once cannot both
    write one) and mode 0600 where the OS honours it. If another process created it
    first, that key is read instead of overwritten."""
    env = os.environ.get("NOVEL_OS_SECRET")
    if env:
        return env.encode()
    path = settings().data_dir / ".session_secret"
    for _attempt in range(3):
        if path.exists():
            key = _read_secret(path)
            if key:
                return key
            # Empty leftover from a crash mid-write: remove it and create a fresh one.
            with contextlib.suppress(FileNotFoundError):
                path.unlink()
        path.parent.mkdir(parents=True, exist_ok=True)
        token = secrets.token_urlsafe(48)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue  # lost the race: loop and read the winner's key
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(token)
        return token.encode()
    raise RuntimeError(f"Could not create the session secret at {path}")


TOKEN_VERSION = "v2"  # noqa: S105  token format version tag, not a secret
SESSION_VERSION_FILE = ".session_version"


def _session_version_path():
    return settings().data_dir / SESSION_VERSION_FILE


def session_version() -> int:
    """Counter stored in the data dir. Bumping it ends every session that was issued
    before (sign out everywhere). Missing or unreadable means 1."""
    try:
        return max(1, int(_session_version_path().read_text(encoding="utf-8").strip()))
    except (OSError, ValueError):
        return 1


def bump_session_version() -> int:
    nxt = session_version() + 1
    path = _session_version_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(str(nxt), encoding="utf-8")
    os.replace(tmp, path)
    return nxt


def _signing_key() -> bytes:
    """Server secret, bound to the current password. Changing NOVEL_OS_PASSWORD changes the
    key, so every session signed under the old password stops verifying. The password
    itself is never part of the key material that leaves the server (only its hash)."""
    pw = password()
    if not pw:
        return _secret()
    return _secret() + b"|" + hashlib.sha256(pw.encode("utf-8")).digest()


def _sign(body: str) -> str:
    return hmac.new(_signing_key(), body.encode(), hashlib.sha256).hexdigest()


def issue() -> str:
    expires = int(time.time()) + SESSION_DAYS * 86400
    body = f"{TOKEN_VERSION}.{expires}.{session_version()}"
    return f"{body}.{_sign(body)}"


def valid(token: str | None) -> bool:
    if not token or token.count(".") != 3:
        return False
    version, expires, ver, sig = token.split(".")
    if version != TOKEN_VERSION or not expires.isdigit() or not ver.isdigit():
        return False
    body = f"{version}.{expires}.{ver}"
    good = _sign(body)
    return (hmac.compare_digest(sig, good) and int(expires) > time.time()
            and int(ver) == session_version())


def cookie_secure(request_scheme: str) -> bool:
    """Secure flag for the session cookie. NOVEL_OS_COOKIE_SECURE=1/0 decides when set
    (use 1 when a TLS proxy fronts the studio); otherwise the scheme of the request this
    server itself received. X-Forwarded-Proto is never trusted here."""
    env = os.environ.get("NOVEL_OS_COOKIE_SECURE", "").strip().lower()
    if env in ("1", "true", "yes", "on"):
        return True
    if env in ("0", "false", "no", "off"):
        return False
    return request_scheme == "https"


BIND_HOST_ENV = "NOVEL_OS_BIND_HOST"
PUBLISH_ENV = "NOVEL_OS_PUBLISH_ADDRESS"


def check_bind() -> None:
    """Refuse to serve on a non-loopback address unless NOVEL_OS_PASSWORD is set.

    The address that matters is the one reachable from outside. Inside a container the
    server binds 0.0.0.0, but the runtime publishes the port on a host address that
    compose passes in NOVEL_OS_PUBLISH_ADDRESS; when that is set it decides. Otherwise
    NOVEL_OS_BIND_HOST (the address the server was started on, 127.0.0.1 by default)
    decides. Raises RuntimeError, which stops startup."""
    if password():
        return
    published = os.environ.get(PUBLISH_ENV, "").strip()
    address = published or os.environ.get(BIND_HOST_ENV, "").strip() or "127.0.0.1"
    if _is_loopback(address):
        return
    raise RuntimeError(
        f"Refusing to serve on {address} without NOVEL_OS_PASSWORD. Set a password, or bind to "
        "127.0.0.1 (the default).")


ALLOWED_HOSTS_ENV = "NOVEL_OS_ALLOWED_HOSTS"
_WILDCARD = ("0.0.0.0", "::", "")  # noqa: S104  comparison list of wildcard addresses, nothing is bound


def _host_name(value: str) -> str:
    """A bare, lowercase host name or address from a Host/Origin value or a configured entry.
    Ports, brackets and a trailing dot are dropped."""
    v = (value or "").strip()
    if not v:
        return ""
    if "://" in v:
        v = v.split("://", 1)[1].split("/", 1)[0]
    host = v
    if v.startswith("["):
        host = v[1:].split("]", 1)[0]
    elif v.count(":") == 1:
        host = v.split(":", 1)[0]
    return host.strip().rstrip(".").lower()


def _machine_names() -> set[str]:
    """This computer's own host names and addresses: what a LAN client types to reach it."""
    import socket

    names: set[str] = set()
    try:
        host = socket.gethostname()
    except OSError:
        return names
    names.add(_host_name(host))
    with contextlib.suppress(OSError):
        names.add(_host_name(socket.getfqdn(host)))
    try:
        for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM):
            names.add(_host_name(str(info[4][0]).split("%", 1)[0]))
    except (OSError, UnicodeError):
        pass
    return {n for n in names if n}


def allowed_hosts(bind_host: str) -> set[str]:
    """Host names this server answers to, for the MCP HTTP Host and Origin checks.

    Always loopback. A concrete bind address is added. A wildcard bind (0.0.0.0, ::) answers on
    every interface, so this machine's own names and addresses are added: a LAN client that
    types the machine's name or IP reaches it, while a DNS name that merely resolves to the
    machine is not in the list. NOVEL_OS_ALLOWED_HOSTS (comma list) adds more."""
    names = {"localhost", "127.0.0.1", "::1"}
    bound = _host_name(bind_host)
    if bound and bound not in _WILDCARD:
        names.add(bound)
    else:
        names |= _machine_names()
    for entry in os.environ.get(ALLOWED_HOSTS_ENV, "").split(","):
        name = _host_name(entry)
        if name:
            names.add(name)
    return names


def check_password(given: str) -> bool:
    pw = password()
    return bool(pw) and hmac.compare_digest(given.encode(), pw.encode())


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host.strip().strip("[]")).is_loopback
    except ValueError:
        return host.strip().lower() == "localhost"


def client_ip(peer: str | None, forwarded_for: str | None) -> str:
    """The address to trust for this request.

    Only the Next proxy (a loopback peer) may tell us the real client, and it does so
    by appending to X-Forwarded-For, so only the LAST hop is trusted. The first hop is
    whatever the browser sent and can be forged. A non-loopback peer is used as-is
    and any X-Forwarded-For it sent is ignored."""
    if not peer:
        return ""
    if not _is_loopback(peer) or not forwarded_for:
        return peer
    last = forwarded_for.split(",")[-1].strip()
    return last or peer


def client_is_local(peer: str | None, forwarded_for: str | None) -> bool:
    """True when the real client is this computer (see client_ip)."""
    if not peer or not _is_loopback(peer):
        return False
    return _is_loopback(client_ip(peer, forwarded_for))


def local_host_ok(host: str | None, forwarded_host: str | None) -> bool:
    """In local-only mode the browser must have addressed this computer by a name we know.

    A DNS name an attacker rebinds to 127.0.0.1 arrives from a loopback peer but carries the
    attacker's Host. The Next proxy replaces Host and passes the original in X-Forwarded-Host,
    so both are checked. NOVEL_OS_ALLOWED_HOSTS adds names."""
    names = allowed_hosts("127.0.0.1")
    given = [host or "", *(h for h in (forwarded_host or "").split(",") if h.strip())]
    return all(_host_name(h) in names for h in given)


def is_public(path: str) -> bool:
    if path.rstrip("/") in PROTECTED_PATHS:
        return False
    return path.startswith(PUBLIC_PREFIXES) or path == "/api/health"


def allowed(path: str, peer: str | None, forwarded_for: str | None, cookie: str | None,
            host: str | None = None, forwarded_host: str | None = None) -> tuple[bool, int, str]:
    """(ok, status, message) for one request."""
    if not path.startswith("/api/") or is_public(path):
        return True, 200, ""
    if password():
        if valid(cookie):
            return True, 200, ""
        return False, 401, "Sign in to use this studio."
    if os.environ.get("NOVEL_OS_LOCAL_ONLY", "1") == "0":
        return True, 200, ""
    if client_is_local(peer, forwarded_for):
        if local_host_ok(host, forwarded_host):
            return True, 200, ""
        return False, 403, ("This studio does not answer to that host name. Open it on localhost, or add "
                            "the name to NOVEL_OS_ALLOWED_HOSTS.")
    return False, 403, ("This studio only answers this computer. Set NOVEL_OS_PASSWORD on the server "
                        "to use it from other devices.")
