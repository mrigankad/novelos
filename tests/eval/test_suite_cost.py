"""The cost suite: calls and tokens per chapter, and dollar estimates only where a price is known."""

from scripts.eval.fixtures import BEAT_CHAPTERS
from scripts.eval.meter import Meter
from scripts.eval.providers import BILLING_TOKENS, Reply, StubProvider
from scripts.eval.suites import run_suite


def test_cost_counts_calls_and_tokens_per_chapter_on_the_stub():
    result = run_suite("cost", Meter(StubProvider()))
    assert "error" not in result, result.get("error")
    s = result["summary"]
    assert s["chapters"] == len(BEAT_CHAPTERS) == len(result["rows"])
    assert s["calls"] == sum(r[2] for r in result["rows"]) == result["calls"]["count"]
    assert s["estimated usd"] == 0.0  # the stub is free
    assert s["calls with estimated tokens"] == s["calls"]  # the stub reports no usage
    assert all(row[6] == "estimated" for row in result["rows"])


class _Priced(StubProvider):
    """A per-token model with a known list price that reports its usage."""

    billing = BILLING_TOKENS

    def __init__(self):
        super().__init__("claude-haiku-4-5")

    def complete(self, system, user, max_tokens=None):
        return Reply(super().complete(system, user).text, 1000, 200)


def test_cost_prices_known_models_from_reported_usage():
    result = run_suite("cost", Meter(_Priced()))
    s = result["summary"]
    # Haiku 4.5 in the built-in table: $1 in and $5 out per million tokens.
    per_call = (1000 * 1.0 + 200 * 5.0) / 1_000_000
    assert s["estimated usd"] == round(s["calls"] * per_call, 4)
    assert all(row[6] == "reported" for row in result["rows"])
