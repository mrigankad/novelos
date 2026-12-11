"""Cost: calls and tokens per chapter, for the drafting pipeline, grouped by model.

Runs the plan-and-draft pipeline (N=1) over the fixture chapters and reads the meter's call log per
chapter. Tokens are the provider's reported usage where it gives one; otherwise they are estimated at
about four characters per token, and the table says which.

Dollar estimates come from the price table in pricing.py (or --prices). core/model_catalog.py has no
prices. A model with no price, and a subscription provider (claude-cli, ollama-cloud), gets n/a rather
than a guessed number; the stub is free.
"""

from __future__ import annotations

from ..fixtures import BEAT_CHAPTERS
from ..meter import Meter
from ..pipeline import run_chapter
from ..pricing import estimate_cost


def _usd(value):
    return None if value is None else round(value, 4)


def run(meter: Meter) -> dict:
    rows = []
    per_chapter_calls = []
    billing = meter.provider.billing
    for chapter in BEAT_CHAPTERS:
        start = len(meter.calls)
        with meter.within(scope=chapter["title"]):
            run_chapter(meter, chapter, samples=1)
        calls = meter.calls[start:]
        per_chapter_calls.extend(calls)
        n_in = sum(c.input_tokens for c in calls)
        n_out = sum(c.output_tokens for c in calls)
        priced = [estimate_cost(c.model, billing, c.input_tokens, c.output_tokens, meter.prices) for c in calls]
        cost = None if any(p is None for p in priced) else sum(priced)
        source = "reported" if all(c.reported for c in calls) else (
            "estimated" if not any(c.reported for c in calls) else "mixed")
        rows.append([meter.provider.model, chapter["title"], len(calls), n_in, n_out, _usd(cost), source])

    total_in = sum(c.input_tokens for c in per_chapter_calls)
    total_out = sum(c.output_tokens for c in per_chapter_calls)
    priced = [estimate_cost(c.model, billing, c.input_tokens, c.output_tokens, meter.prices)
              for c in per_chapter_calls]
    total_cost = None if any(p is None for p in priced) else sum(priced)
    estimated = sum(1 for c in per_chapter_calls if not c.reported)
    n_calls = len(per_chapter_calls)
    summary = {
        "model": meter.provider.model,
        "billing": billing,
        "chapters": len(BEAT_CHAPTERS),
        "calls": n_calls,
        "calls per chapter": round(n_calls / len(BEAT_CHAPTERS), 2),
        "input tokens": total_in,
        "output tokens": total_out,
        "tokens per chapter": round((total_in + total_out) / len(BEAT_CHAPTERS)),
        "estimated usd": _usd(total_cost),
        "calls with estimated tokens": estimated,
    }
    notes = [
        "Subscription providers report tokens but no dollar figure, since the plan is the cost.",
        "Cost is per chapter for plan plus beat drafts only; a full chapter also runs continuity and judge calls.",
    ]
    if total_cost is None and billing == "per-token":
        notes.append("No list price for this model in the price table, so no dollar estimate.")
    return {
        "summary": summary,
        "columns": ["model", "chapter", "calls", "input tokens", "output tokens", "estimated usd", "tokens"],
        "rows": rows,
        "notes": notes,
    }
