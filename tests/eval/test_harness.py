"""Harness core: providers, metering, pricing, the report writer and the CLI, none of which needs a model."""

import json

import pytest

from scripts.eval import cli
from scripts.eval.meter import Meter, estimate_tokens
from scripts.eval.pricing import estimate_cost, load_prices, price_for
from scripts.eval.providers import REGISTRY, Reply, StubProvider, make_provider, register_provider
from scripts.eval.report import render_markdown, write_run


def test_stub_plans_by_echoing_the_outline_bullets():
    user = "## Synopsis\nA quiet day.\n\n## Outline\n- Iris walks the rows\n- Lena counts the tin\n\nChapter target about 500 words."
    reply = StubProvider().complete("EVAL-ROLE: plan\nplan it", user).text
    assert reply.splitlines() == ["- Iris walks the rows", "- Lena counts the tin"]


def test_stub_draft_length_alternates_by_attempt_so_best_of_two_has_a_choice():
    system = "EVAL-ROLE: draft\nYou are drafting beat 1 of 1, and only this beat:\n- Iris finds the compass.\n" \
             "Length for this beat: about 200 words (between 160 and 240)."
    short = StubProvider().complete(system, "Attempt 1 of 2.").text.split()
    long_ = StubProvider().complete(system, "Attempt 2 of 2.").text.split()
    assert short[0] == "Iris"
    assert 100 <= len(short) <= 160  # about 0.7 of 200 words
    assert 200 <= len(long_) <= 230  # about 1.05 of 200 words


def test_stub_judge_prefers_the_version_with_fewer_filler_words():
    user = "## Version A\nThe gate was very old and really quite grey.\n\n## Version B\nThe gate was old and grey."
    system = "You compare two versions of one chapter of a novel. Reply: PREFER: A or PREFER: B."
    assert StubProvider().complete(system, user).text == "PREFER: B"


def test_stub_guardian_stages_find_nothing():
    assert StubProvider().complete("STAGE: extract\nx", "Chapter 1, sentences:").text == "[]"


def test_meter_records_calls_under_the_active_suite_and_scope():
    meter = Meter(StubProvider("stub-x"))
    with meter.within(suite="demo", scope="chapter 2"):
        meter.complete("sys", "a user prompt of some length")
    meter.complete("sys", "outside")
    first, second = meter.calls
    assert (first.suite, first.scope, first.model) == ("demo", "chapter 2", "stub-x")
    assert (second.suite, second.scope) == ("", "")
    assert first.reported is False  # the stub reports no usage, so tokens are estimated
    assert first.input_tokens == estimate_tokens("sys") + estimate_tokens("a user prompt of some length")
    assert meter.totals()["count"] == 2 and meter.totals()["estimated_calls"] == 2


def test_meter_uses_reported_usage_when_the_provider_gives_it():
    class Reporting:
        name, model, billing = "fake", "m", "per-token"

        def complete(self, system, user, max_tokens=None):
            return Reply("ok", 11, 3)

    meter = Meter(Reporting())
    meter.complete("s", "u")
    assert (meter.calls[0].input_tokens, meter.calls[0].output_tokens, meter.calls[0].reported) == (11, 3, True)


def test_pricing_only_prices_known_per_token_models():
    assert price_for("claude-haiku-4-5-20251001") == (1.0, 5.0)
    assert price_for("some-unknown-model") is None
    assert estimate_cost("claude-haiku-4-5", "per-token", 1_000_000, 1_000_000) == 6.0
    assert estimate_cost("claude-haiku-4-5", "subscription", 10, 10) is None  # a plan is not a per-call price
    assert estimate_cost("stub", "free", 10, 10) == 0.0
    assert estimate_cost("unknown", "per-token", 10, 10) is None


def test_price_override_file_takes_precedence(tmp_path):
    path = tmp_path / "prices.json"
    path.write_text(json.dumps({"my-model": [2, 4]}), encoding="utf-8")
    prices = load_prices(str(path))
    assert estimate_cost("my-model-large", "per-token", 500_000, 500_000, prices) == 3.0


def test_ollama_cloud_refuses_models_that_would_download():
    with pytest.raises(ValueError, match="-cloud"):
        make_provider("ollama-cloud", "llama3.2")
    with pytest.raises(ValueError, match="needs --model"):
        make_provider("ollama-cloud", "")


def test_unknown_provider_is_named_in_the_error():
    with pytest.raises(ValueError, match="unknown provider"):
        make_provider("nope")


def test_a_registered_provider_is_used_by_name():
    class Fake(StubProvider):
        name = "fake-branch"

    register_provider("fake-branch", lambda model: Fake(model))
    try:
        assert make_provider("fake-branch", "m1").name == "fake-branch"
        assert "fake-branch" in REGISTRY
    finally:
        REGISTRY.pop("fake-branch", None)


def test_resolve_suites_rejects_unknown_names():
    with pytest.raises(SystemExit):
        cli.resolve_suites("continuity,bogus")


def test_report_renders_summary_table_and_failures(tmp_path):
    run = {
        "run_id": "r1", "started_at": "2026-12-11T00:00:00+00:00", "provider": "stub", "model": "stub",
        "billing": "free", "totals": {},
        "suites": {
            "demo": {"summary": {"recall": 0.5}, "columns": ["a", "b"], "rows": [[1, None]], "notes": ["n"],
                     "calls": {"count": 1, "input_tokens": 2, "output_tokens": 3, "estimated_calls": 1}},
            "broken": {"error": "ValueError: boom", "summary": {}, "columns": [], "rows": [], "notes": []},
        },
    }
    md = render_markdown(run)
    assert "| a | b |" in md and "| 1 | n/a |" in md
    assert "- recall: 0.5" in md and "**Failed:** ValueError: boom" in md
    json_path, md_path = write_run(tmp_path, run)
    assert json.loads(json_path.read_text(encoding="utf-8"))["run_id"] == "r1"
    assert md_path.read_text(encoding="utf-8") == md
