"""Completion providers for the eval harness.

A provider is anything with ``name``, ``model``, ``billing`` and ``complete(system, user, max_tokens)``
returning a Reply. Three ship here:

  stub          deterministic, no network. For CI smoke and for testing the harness itself.
  ollama-cloud  the existing Ollama client (core.llm_client, provider "ollama") with a model name
                ending in "-cloud", so the model runs on Ollama Cloud and nothing is downloaded.
  claude-cli    the existing claude_cli backend (the local `claude` login, no API key).

Other branches can add providers with register_provider(name, factory); the factory takes the model
name and returns a Provider. Nothing outside scripts/eval depends on this module.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

BILLING_TOKENS = "per-token"  # billed per token by the provider's price list
BILLING_SUBSCRIPTION = "subscription"  # flat plan (Claude login, Ollama Cloud): tokens counted, no $ estimate
BILLING_FREE = "free"  # the stub: no cost at all


@dataclass
class Reply:
    text: str
    input_tokens: int | None = None  # None when the provider did not report usage
    output_tokens: int | None = None


class Provider(Protocol):
    name: str
    model: str
    billing: str

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> Reply: ...


# ---- stub ---------------------------------------------------------------------------------

FILLER_WORDS = frozenset({"very", "really", "quite", "just", "actually", "basically", "somehow"})
FILLER_SENTENCE = "The morning stayed quiet and the work went on."


def _section(text: str, heading: str) -> str:
    """Body of a '## heading' section in a prompt, up to the next '## ' heading."""
    m = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text or "", re.S | re.M)
    return m.group(1) if m else ""


def _bullets(text: str) -> list[str]:
    return [ln.strip()[1:].strip() for ln in (text or "").splitlines() if ln.strip().startswith("- ")]


def _fillers(text: str) -> int:
    return sum(1 for w in re.findall(r"[a-z]+", (text or "").lower()) if w in FILLER_WORDS)


class StubProvider:
    """Answers each harness prompt by its role, with no model behind it.

    Roles are marked in the system prompts the harness builds ("EVAL-ROLE: plan" / "draft"), and the
    judge and guardian prompts are recognised by their own text. The stub plans by echoing the outline,
    drafts each beat to a length that alternates by attempt (0.7x on odd attempts, 1.05x on even, so
    best-of-2 has something to choose), and judges by fewer filler words. Guardian stages answer [].
    """

    name = "stub"
    billing = BILLING_FREE

    def __init__(self, model: str = "") -> None:
        self.model = model or "stub"

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> Reply:
        return Reply(self._respond(system, user))

    def _respond(self, system: str, user: str) -> str:
        if "EVAL-ROLE: plan" in system:
            return "\n".join(f"- {b}" for b in _bullets(_section(user, "Outline")))
        if "EVAL-ROLE: draft" in system:
            return _stub_draft(system, user)
        if "You compare two versions" in system:
            a, b = _section(user, "Version A"), _section(user, "Version B")
            return "PREFER: A" if _fillers(a) <= _fillers(b) else "PREFER: B"
        if "STAGE:" in system:
            return "[]"
        return ""


def _stub_draft(system: str, user: str) -> str:
    beat = next((ln[2:].strip() for ln in system.split("\n") if ln.startswith("- ")), "")
    m = re.search(r"about (\d+) words", system)
    budget = int(m.group(1)) if m else 100
    attempt_m = re.search(r"Attempt (\d+) of", user)
    attempt = int(attempt_m.group(1)) if attempt_m else 1
    target = int(budget * (0.7 if attempt % 2 else 1.05))
    first = beat.rstrip(".") + "."
    parts, count = [first], len(first.split())
    while count < target:
        parts.append(FILLER_SENTENCE)
        count += len(FILLER_SENTENCE.split())
    return " ".join(parts)


# ---- real providers, through the existing client ---------------------------------------------

class ClientProvider:
    """A provider backed by core.llm_client.LLMClient. Tokens come from the client's last_usage."""

    def __init__(self, name: str, client_provider: str, model: str, billing: str) -> None:
        from core.llm_client import LLMClient  # imported here so the stub needs no client setup

        self.name = name
        self.billing = billing
        self._client = LLMClient(provider=client_provider, model=model or None)
        self.model = self._client.model

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> Reply:
        text = self._client.complete(system=system, user=user, max_tokens=max_tokens)
        usage = self._client.last_usage or {}
        inp, out = usage.get("input"), usage.get("output")
        return Reply(text, inp if inp else None, out if out else None)


def _ollama_cloud(model: str) -> Provider:
    if not model:
        raise ValueError("ollama-cloud needs --model, e.g. gpt-oss:120b-cloud (names must end in -cloud)")
    if not model.endswith("-cloud"):
        raise ValueError(f"ollama-cloud only runs -cloud models so nothing is downloaded; got {model!r}")
    # The existing Ollama client. The local daemon forwards -cloud models to Ollama Cloud.
    return ClientProvider("ollama-cloud", "ollama", model, BILLING_SUBSCRIPTION)


def _claude_cli(model: str) -> Provider:
    return ClientProvider("claude-cli", "claude_cli", model, BILLING_SUBSCRIPTION)


# ---- registry -------------------------------------------------------------------------------

Factory = Callable[[str], Provider]
REGISTRY: dict[str, Factory] = {
    "stub": lambda model: StubProvider(model),
    "ollama-cloud": _ollama_cloud,
    "claude-cli": _claude_cli,
}


def register_provider(name: str, factory: Factory) -> None:
    REGISTRY[name] = factory


def make_provider(name: str, model: str = "") -> Provider:
    if name not in REGISTRY:
        raise ValueError(f"unknown provider {name!r}; choose from {', '.join(sorted(REGISTRY))}")
    return REGISTRY[name](model)
