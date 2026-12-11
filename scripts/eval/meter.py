"""Metering: every completion the harness makes goes through Meter.complete, which records calls and tokens.

The meter is tagged with the running suite and a scope (a chapter, a question, a case) so the cost
suite can group calls per chapter and per model. patched_server_llm() routes server.llm.complete (the
gateway the continuity pass calls) through the same meter, so those calls are counted too.
"""

from __future__ import annotations

import math
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from typing import Iterator, Optional

from .providers import Provider


def estimate_tokens(text: str) -> int:
    """Rough token count (about four characters per token) for providers that report no usage."""
    return math.ceil(len(text or "") / 4) if text else 0


@dataclass
class CallRecord:
    suite: str
    scope: str
    model: str
    input_tokens: int
    output_tokens: int
    reported: bool  # True when the provider reported usage, False when estimated
    seconds: float

    def as_dict(self) -> dict:
        return asdict(self)


class Meter:
    def __init__(self, provider: Provider, prices: Optional[dict] = None) -> None:
        self.provider = provider
        self.prices = prices  # price table for cost estimates; None means the built-in list prices
        self.calls: list[CallRecord] = []
        self.suite = ""
        self.scope = ""

    @contextmanager
    def within(self, suite: Optional[str] = None, scope: Optional[str] = None) -> Iterator["Meter"]:
        """Tag calls made inside the block. Unset arguments keep their current tag."""
        saved = (self.suite, self.scope)
        if suite is not None:
            self.suite = suite
        if scope is not None:
            self.scope = scope
        try:
            yield self
        finally:
            self.suite, self.scope = saved

    def complete(self, system: str, user: str, max_tokens: Optional[int] = None) -> str:
        t0 = time.perf_counter()
        reply = self.provider.complete(system, user, max_tokens=max_tokens)
        seconds = time.perf_counter() - t0
        reported = reply.input_tokens is not None and reply.output_tokens is not None
        inp = reply.input_tokens if reported else estimate_tokens(system) + estimate_tokens(user)
        out = reply.output_tokens if reported else estimate_tokens(reply.text)
        self.calls.append(CallRecord(self.suite, self.scope, self.provider.model, int(inp), int(out),
                                     reported, round(seconds, 3)))
        return reply.text

    def server_llm_complete(self):
        """A function with the signature of server.llm.complete, answered by this meter."""
        def complete(session, system, user, *, agent=None, max_tokens=None):  # noqa: ARG001 - gateway signature
            return self.complete(system, user, max_tokens=max_tokens), None, self.provider.model
        return complete

    def totals(self, calls: Optional[list[CallRecord]] = None) -> dict:
        calls = self.calls if calls is None else calls
        return {
            "count": len(calls),
            "input_tokens": sum(c.input_tokens for c in calls),
            "output_tokens": sum(c.output_tokens for c in calls),
            "estimated_calls": sum(1 for c in calls if not c.reported),
        }


@contextmanager
def patched_server_llm(meter: Meter) -> Iterator[None]:
    """Point server.llm.complete at the meter for the block, then restore it."""
    from server import llm

    original = llm.complete
    llm.complete = meter.server_llm_complete()
    try:
        yield
    finally:
        llm.complete = original
