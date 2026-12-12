"""
Novel OS - Model catalog

Lists the models a provider actually offers, so the Studio can show a picker
instead of asking writers to type model ids from memory.

- ollama        local server: GET {OLLAMA_HOST}/api/tags (no key)
- ollama_cloud  GET https://ollama.com/api/tags with Bearer OLLAMA_API_KEY
- anything OpenAI-compatible: GET {base_url}/models

Never raises for network problems: returns ``{"ok": False, "error": ...}`` so the
UI can say "Ollama isn't running" rather than crash.
"""

from __future__ import annotations

import contextlib
import ipaddress
import os
import socket
import urllib.error
import urllib.parse
from collections.abc import Callable
from typing import Any

import httpx

from core.llm_client import OPENAI_COMPAT_ALIASES, ollama_local_base

OLLAMA_CLOUD_ROOT = "https://ollama.com"
TIMEOUT_S = 4.0

Fetcher = Callable[[str, dict[str, str]], Any]

# Cloud metadata and link-local targets: a key sent here would be readable by anything
# on that host, so connections may not point at them.
_BLOCKED_NETS = (
    ipaddress.ip_network("169.254.0.0/16"),     # IPv4 link-local, incl. 169.254.169.254
    ipaddress.ip_network("fe80::/10"),          # IPv6 link-local
    ipaddress.ip_network("fd00:ec2::/32"),      # AWS IPv6 metadata
    ipaddress.ip_network("100.100.100.200/32"), # Alibaba Cloud metadata
)
_BLOCKED_HOSTS = {"metadata", "metadata.google.internal", "metadata.goog", "instance-data"}


def check_base_url(url: str | None) -> str:
    """Validate a connection base_url and return it stripped.

    Empty values and values without a scheme (e.g. a Bedrock region or a Google
    account email) pass through untouched. A URL must use https, except http to a
    loopback host (this computer). Link-local and cloud metadata targets are refused.
    Raises ValueError with a message the UI can show."""
    value = (url or "").strip()
    if not value or "://" not in value:
        return value
    try:
        parts = urllib.parse.urlsplit(value)
        host = (parts.hostname or "").lower()
        parts.port  # noqa: B018 - raises ValueError on a bad port
    except ValueError as e:
        raise ValueError("That endpoint isn't a valid URL.") from e
    if not host:
        raise ValueError("That endpoint has no host name.")
    loopback = host == "localhost" or host.endswith(".localhost")
    ip = None
    with contextlib.suppress(ValueError):
        ip = ipaddress.ip_address(host)
    if ip is not None:
        loopback = loopback or ip.is_loopback
        if any(ip in net for net in _BLOCKED_NETS):
            raise ValueError("Endpoints on link-local or cloud metadata addresses aren't allowed.")
    if host in _BLOCKED_HOSTS:
        raise ValueError("Endpoints on cloud metadata hosts aren't allowed.")
    if not loopback:
        _require_public(host, ip)
    if parts.scheme == "https":
        return value
    if parts.scheme == "http" and loopback:
        return value
    raise ValueError("Endpoints must use https (http is only allowed for this computer, e.g. localhost).")


def _require_public(host: str, literal: Any) -> None:
    """Non-loopback endpoints must resolve only to public addresses. A name that does not
    resolve is let through here: _pinned_address refuses it when a request is made."""
    addrs: list[str]
    if literal is not None:
        addrs = [str(literal)]
    else:
        resolved = _resolve(host, None)
        if resolved is None:
            return
        addrs = resolved
    for a in addrs:
        _check_public_address(a)


def _resolve(host: str, port: int | None) -> list[str] | None:
    """Every address the name resolves to, or None when it does not resolve."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError):
        return None
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def _check_public_address(a: str) -> None:
    """A loopback, private, link-local or otherwise special address is refused. A non-loopback
    endpoint must not reach this machine or the LAN, even by DNS, so loopback is refused too."""
    try:
        addr = ipaddress.ip_address(a.split("%", 1)[0])
    except ValueError:
        raise ValueError("Endpoints must resolve to a public address.") from None
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if (addr.is_loopback or addr.is_private or addr.is_link_local or addr.is_multicast or addr.is_reserved
            or addr.is_unspecified or not addr.is_global):
        raise ValueError("Endpoints on private network addresses aren't allowed. Use https with a public host, or localhost.")


def _is_loopback_name(host: str) -> bool:
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _pinned_address(host: str, port: int) -> str:
    """Resolve a non-loopback host once and return the public address to connect to. Every address
    it resolves to must be public, so the connection can only ever reach a public host."""
    try:
        ipaddress.ip_address(host)
        literal: str | None = host
    except ValueError:
        literal = None
    addrs = [literal] if literal is not None else _resolve(host, port)
    if not addrs:
        raise urllib.error.URLError(f"could not resolve {host}")
    try:
        for a in addrs:
            _check_public_address(a)
    except ValueError as e:
        raise urllib.error.URLError(str(e)) from e
    return addrs[0]


class _PinnedTransport(httpx.BaseTransport):
    """Connect to one address that was validated, while the Host header and TLS name stay the
    original host (the same technique as server/research/browser.py). Requests for any other
    host are refused."""

    def __init__(self, host: str, ip: str):
        self._host = host.lower()
        self._ip = ip
        self._inner = httpx.HTTPTransport(trust_env=False)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if (request.url.host or "").lower() != self._host:
            raise httpx.TransportError("refusing to connect to a host other than the validated one")
        request.url = request.url.copy_with(host=self._ip)
        request.extensions["sni_hostname"] = self._host
        return self._inner.handle_request(request)

    def close(self) -> None:
        self._inner.close()


def _http_json(url: str, headers: dict[str, str]) -> Any:
    """GET a JSON document. A non-loopback host is resolved once, validated, and the connection is
    pinned to that address, so DNS cannot be rebound between the check and the connect. Redirects
    are never followed (a redirect would carry the Bearer key elsewhere)."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    transport = None
    trust_env = True
    if not _is_loopback_name(host):
        transport = _PinnedTransport(host, _pinned_address(host, parts.port or (443 if parts.scheme == "https" else 80)))
        trust_env = False  # an environment proxy would connect somewhere the pin does not cover
    req_headers = {"Accept": "application/json", **headers}
    try:
        with httpx.Client(timeout=TIMEOUT_S, follow_redirects=False, trust_env=trust_env,
                          transport=transport) as client:
            resp = client.get(url, headers=req_headers)
    except httpx.HTTPError as e:
        raise urllib.error.URLError(str(e) or type(e).__name__) from e
    if resp.status_code >= 300:
        # urllib only stores hdrs and never reads it here; httpx.Headers stands in for email.message.Message.
        raise urllib.error.HTTPError(url, resp.status_code, resp.reason_phrase, resp.headers, None)  # type: ignore[arg-type]
    return resp.json()


def _ollama_models(payload: Any) -> list[dict[str, Any]]:
    out = []
    for m in (payload or {}).get("models", []):
        name = m.get("name") or m.get("model")
        if not name:
            continue
        details = m.get("details") or {}
        out.append({
            "id": name,
            "size": m.get("size"),
            "family": details.get("family"),
            "parameters": details.get("parameter_size"),
        })
    return out


def _openai_models(payload: Any) -> list[dict[str, Any]]:
    data = (payload or {}).get("data", [])
    return [{"id": m["id"]} for m in data if isinstance(m, dict) and m.get("id")]


def list_models(
    provider: str,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    fetch: Fetcher = _http_json,
) -> dict[str, Any]:
    """Return ``{"ok", "provider", "endpoint", "models": [{"id", ...}], "error"}``."""
    provider = (provider or "").strip()
    try:
        if provider == "ollama":
            root = (base_url or ollama_local_base()).rstrip("/")
            if root.endswith("/v1"):
                root = root[:-3]
            endpoint = f"{root}/api/tags"
            models = _ollama_models(fetch(endpoint, {}))
        elif provider == "ollama_cloud":
            key = api_key or os.environ.get("OLLAMA_API_KEY")
            if not key:
                return _fail(provider, OLLAMA_CLOUD_ROOT, "Add your Ollama API key (ollama.com/settings/keys).")
            endpoint = f"{OLLAMA_CLOUD_ROOT}/api/tags"
            models = _ollama_models(fetch(endpoint, {"Authorization": f"Bearer {key}"}))
        else:
            root, key = _openai_compat_target(provider, base_url, api_key)
            if not root:
                return _fail(provider, "", f"Model listing isn't available for '{provider}'.")
            endpoint = f"{root.rstrip('/')}/models"
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            models = _openai_models(fetch(endpoint, headers))
    except urllib.error.HTTPError as e:
        hint = " Check the API key." if e.code in (401, 403) else ""
        return _fail(provider, locals().get("endpoint", ""), f"HTTP {e.code}.{hint}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        reason = getattr(e, "reason", e)
        msg = f"Couldn't reach the server ({reason})."
        if provider == "ollama":
            msg = "Ollama isn't running. Start it with `ollama serve`, or set OLLAMA_HOST."
        return _fail(provider, locals().get("endpoint", ""), msg)
    except (ValueError, KeyError, TypeError) as e:
        return _fail(provider, locals().get("endpoint", ""), f"Unexpected response: {e}")

    models.sort(key=lambda m: m["id"])
    return {"ok": True, "provider": provider, "endpoint": endpoint, "models": models, "error": None}


def _openai_compat_target(provider: str, base_url: str | None, api_key: str | None):
    if provider == "openai":
        return base_url or "https://api.openai.com/v1", api_key or os.environ.get("OPENAI_API_KEY")
    if provider in OPENAI_COMPAT_ALIASES:
        default_base, _model, key_env = OPENAI_COMPAT_ALIASES[provider]
        return base_url or default_base, api_key or os.environ.get(key_env) or os.environ.get("NOVEL_OS_API_KEY")
    if provider == "openai_compatible":
        return base_url or os.environ.get("NOVEL_OS_BASE_URL"), api_key or os.environ.get("NOVEL_OS_API_KEY")
    return None, None


def _fail(provider: str, endpoint: str, error: str) -> dict[str, Any]:
    return {"ok": False, "provider": provider, "endpoint": endpoint, "models": [], "error": error}
