"""The judge suite on the stub: the synthetic history is scored by judge.agreement, and only the flipped labels disagree."""

from scripts.eval.meter import Meter
from scripts.eval.providers import StubProvider
from scripts.eval.suites import run_suite
from scripts.eval.suites.judge_history import judge_cases


def test_judge_agreement_on_the_synthetic_history_matches_the_flips():
    cases = judge_cases()
    assert len(cases) == 40 and {c["kind"] for c in cases} == {"tightening", "padding"}
    result = run_suite("judge", Meter(StubProvider()))
    assert "error" not in result, result.get("error")
    s = result["summary"]
    flips = s["author labels flipped on purpose"]
    assert flips == sum(1 for c in cases if c["flipped"])
    # The stub judge prefers fewer filler words, so it disagrees only where the author's label was flipped.
    assert s["judged"] == 40 and s["no usable verdict"] == 0
    assert s["agreement rate"] == round(1 - flips / 40, 3)
    assert result["calls"]["count"] == 40  # one pairwise call per case
