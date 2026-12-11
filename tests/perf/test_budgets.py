"""Timing budgets for the hot API paths, on a smaller seed. Opt in with NOVEL_OS_PERF=1.

The asserts use twice the real budgets (scripts/perf.py), so only a real regression trips them,
not noise on a busy machine. Full-scale numbers: `python scripts/perf.py`.

    NOVEL_OS_PERF=1 python -m pytest -o addopts="" tests/perf -m perf
"""

import os

import pytest

from scripts.perf import BUDGETS_MS, LABELS, bench

pytestmark = [
    pytest.mark.perf,
    pytest.mark.skipif(os.environ.get("NOVEL_OS_PERF") != "1",
                       reason="timing budgets are opt-in: set NOVEL_OS_PERF=1"),
]

SCALE = 0.2  # 12 chapters, about 30k words, 400 memories
SLACK = 2.0


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    return bench(scale=SCALE, runs=5, data_dir=str(tmp_path_factory.mktemp("perf")))


@pytest.mark.parametrize("key", list(BUDGETS_MS))
def test_within_budget(result, key):
    row = next(r for r in result["rows"] if r["key"] == key)
    limit = BUDGETS_MS[key] * SLACK
    assert row["ms"] <= limit, f"{LABELS[key]}: median {row['ms']} ms, limit {limit} ms"
