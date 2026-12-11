"""Suite registry and the runner that tags calls, times suites and turns failures into results."""

from __future__ import annotations

import importlib
from typing import Callable

from ..meter import Meter

# name -> module (under scripts.eval.suites) whose run(meter) returns a suite result.
SUITE_MODULES: dict[str, str] = {
    "continuity": "continuity",
    "temporal_memory": "temporal_memory",
    "beat_adherence": "beat_adherence",
    "judge": "judge_history",
    "cost": "cost",
}

Suite = Callable[[Meter], dict]


def suite_names() -> list[str]:
    return list(SUITE_MODULES)


def load_suite(name: str) -> Suite:
    if name not in SUITE_MODULES:
        raise ValueError(f"unknown suite {name!r}; choose from {', '.join(SUITE_MODULES)}")
    return importlib.import_module(f"{__name__}.{SUITE_MODULES[name]}").run


def run_suite(name: str, meter: Meter) -> dict:
    fn = load_suite(name)
    with meter.within(suite=name, scope=""):
        start = len(meter.calls)
        try:
            result = fn(meter)
        except Exception as e:  # noqa: BLE001 - a broken suite is reported, the others still run
            result = {"error": f"{type(e).__name__}: {e}"}
        calls = meter.calls[start:]
    result.setdefault("summary", {})
    result.setdefault("columns", [])
    result.setdefault("rows", [])
    result.setdefault("notes", [])
    result["calls"] = meter.totals(calls)
    result["call_log"] = [c.as_dict() for c in calls]
    return result
