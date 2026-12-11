"""The continuity suite on the stub: the plumbing runs end to end and the deterministic checks score."""

from scripts.eval.meter import Meter
from scripts.eval.providers import StubProvider
from scripts.eval.suites import run_suite


def test_continuity_runs_on_the_stub_and_reports_recall_and_precision():
    meter = Meter(StubProvider())
    result = run_suite("continuity", meter)
    assert "error" not in result, result.get("error")
    s = result["summary"]
    assert s["manuscripts"] == 16  # 5 subtypes x 3 positions, plus the clean seed
    assert s["deterministic recall"] == 1.0  # state checks catch every planted state break
    assert s["deterministic precision"] == 1.0
    assert s["clean seed findings (deterministic)"] == 0
    assert s["model recall"] == 0.0  # the stub answers no findings, so the model pass misses all
    assert s["model pass errors"] == 0
    assert result["columns"][0] == "subtype" and len(result["rows"]) == 5
    assert result["calls"]["count"] > 0  # the Guardian's model calls went through the meter
    assert {c["suite"] for c in result["call_log"]} == {"continuity"}
