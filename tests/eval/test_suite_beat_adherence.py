"""The beat adherence suite on the stub: planning, beat-by-beat drafting and best-of-N selection all run."""

from scripts.eval.fixtures import BEAT_CHAPTERS
from scripts.eval.meter import Meter
from scripts.eval.providers import StubProvider
from scripts.eval.suites import run_suite


def test_beat_adherence_runs_for_one_and_two_samples():
    result = run_suite("beat_adherence", Meter(StubProvider()))
    assert "error" not in result, result.get("error")
    s = result["summary"]
    assert s["chapters"] == len(BEAT_CHAPTERS)
    assert s["N=1 plan fallbacks"] == 0 and s["N=2 plan fallbacks"] == 0
    # Best of two picks the draft closer to budget, so the beat error can only shrink on the stub.
    assert s["N=2 mean |beat error|"] < s["N=1 mean |beat error|"]
    # One plan call plus one draft per beat per sample.
    beats = sum(len(c["beats"]) for c in BEAT_CHAPTERS)
    n1 = [r for r in result["rows"] if r[0] == 1]
    n2 = [r for r in result["rows"] if r[0] == 2]
    assert sum(r[-1] for r in n1) == len(BEAT_CHAPTERS) + beats
    assert sum(r[-1] for r in n2) == len(BEAT_CHAPTERS) + 2 * beats
    assert result["calls"]["count"] == sum(r[-1] for r in result["rows"])
