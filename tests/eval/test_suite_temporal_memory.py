"""The temporal memory suite on the fixture book: as-of recall honours retcons and never leaks."""

from scripts.eval.meter import Meter
from scripts.eval.providers import StubProvider
from scripts.eval.suites import run_suite


def test_temporal_memory_scores_as_of_recall_without_leaks():
    result = run_suite("temporal_memory", Meter(StubProvider()))
    assert "error" not in result, result.get("error")
    s = result["summary"]
    assert s["questions"] == len(result["rows"]) and s["retcons"] == 4
    assert s["leaks"] == 0  # no recalled fact is outside its valid window
    assert s["exact match (lexical)"] == 1.0  # retcons answer correctly when the question shares words
    assert 0.0 <= s["exact match (paraphrase)"] <= 1.0
    assert s["hit@3"] >= s["exact match"]
    assert result["calls"]["count"] == 0  # retrieval only: no model calls
