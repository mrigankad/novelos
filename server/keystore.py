"""Process-local API key store for the desktop engine.

In desktop mode the OS keychain (held by the Tauri shell) is the only place a provider key is
kept at rest. The UI reads the keys at start-up and sends them to the engine, which holds them in
memory for this session only. They are never written to the database. The web and Docker builds
keep storing keys in the `connection` table as before.

Lookups consult this store first and fall back to the stored connection key.
"""

from __future__ import annotations

import os
import threading

DESKTOP_ENV = "NOVEL_OS_DESKTOP"
MAX_KEY_CHARS = 4096


def desktop_mode() -> bool:
    """True in the desktop engine (novel_os/desktop.py sets the flag before the app is imported)."""
    return os.environ.get(DESKTOP_ENV, "") == "1"


class MemoryKeyStore:
    """Provider id -> API key, held in process memory only. Thread-safe."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._keys: dict[str, str] = {}

    def set(self, provider: str, key: str) -> None:
        provider = provider.strip()
        key = key.strip()
        if not provider:
            raise ValueError("provider is required")
        if not key:
            raise ValueError("key is empty")
        if len(key) > MAX_KEY_CHARS:
            raise ValueError("key is too long")
        with self._lock:
            self._keys[provider] = key

    def get(self, provider: str) -> str:
        with self._lock:
            return self._keys.get(provider, "")

    def has(self, provider: str) -> bool:
        return bool(self.get(provider))

    def delete(self, provider: str) -> bool:
        with self._lock:
            return self._keys.pop(provider, None) is not None

    def replace(self, keys: dict[str, str]) -> None:
        """Swap the whole set at once (the UI sends everything it reads from the keychain)."""
        clean: dict[str, str] = {}
        for provider, key in keys.items():
            provider, key = provider.strip(), key.strip()
            if not provider or not key:
                continue
            if len(key) > MAX_KEY_CHARS:
                raise ValueError(f"key for {provider} is too long")
            clean[provider] = key
        with self._lock:
            self._keys = clean

    def providers(self) -> list[str]:
        with self._lock:
            return sorted(self._keys)

    def clear(self) -> None:
        with self._lock:
            self._keys.clear()


store = MemoryKeyStore()


def resolve_key(provider: str, stored: str = "") -> str:
    """The key to call a provider with: the memory-only key if one was sent, else the stored key."""
    return store.get(provider) or stored
