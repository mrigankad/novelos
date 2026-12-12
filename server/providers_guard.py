"""Which provider ids a request may name.

The deterministic "fake" provider (core/llm_fake.py) answers canned text. It exists for tests and
for NOVEL_OS_LLM=fake runs. In a normal deployment a request must not be able to route a book's
model calls to it, so routers validate provider ids here before saving or running anything.

An empty provider means "use the default route" and is always allowed.
"""

from __future__ import annotations

from collections.abc import Iterable

from fastapi import HTTPException

FAKE = "fake"


def known_provider_ids() -> set[str]:
    """Every provider id the studio knows: the settings catalogue plus the CLI-login providers."""
    from core.llm_client import CLI_BINARIES
    from server.routers.settings import PROVIDER_IDS  # local: routers import this module

    return set(PROVIDER_IDS) | set(CLI_BINARIES)


def fake_allowed() -> bool:
    from core.llm_fake import forced

    return forced()


def provider_error(provider: str, known: Iterable[str] | None = None) -> str | None:
    """Why `provider` may not be used here, or None when it is fine."""
    pid = (provider or "").strip()
    if not pid:
        return None
    if pid == FAKE:
        return None if fake_allowed() else "Unknown provider 'fake'"
    ids = set(known) if known is not None else known_provider_ids()
    if pid not in ids:
        return f"Unknown provider '{pid}'"
    return None


def check_provider(provider: str, known: Iterable[str] | None = None) -> str:
    """Return the trimmed provider id, or raise 422 when it is not allowed."""
    err = provider_error(provider, known)
    if err:
        raise HTTPException(422, err)
    return (provider or "").strip()
