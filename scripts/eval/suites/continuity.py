"""Continuity: the plant-and-detect bench, scored for recall and precision.

Reuses scripts/continuity_bench.py and tests/continuity/plant.py. Each planted contradiction is one
manuscript (subtype x early/middle/late); a clean seed gives the false-positive count. Model calls made
by the Guardian (server.llm.complete) go through the meter, so the call count and tokens are real.

Recall: planted manuscripts where a finding points at the planted chapter and names the entity or
quotes the planted sentence (plant.detected), over all manuscripts of that subtype.
Precision: of all findings in planted and clean manuscripts, the share that match a plant.
Deterministic checks are scored on the subtypes they are designed for; the model pass on all subtypes.
"""

from __future__ import annotations

from ..isolation import isolated_data_dir
from ..meter import Meter, patched_server_llm


def _ratio(num: int, den: int):
    return round(num / den, 3) if den else None


def run(meter: Meter) -> dict:
    from fastapi.testclient import TestClient

    from scripts import continuity_bench as cb
    from server.main import create_app

    # Through the bench, which puts tests/continuity on sys.path before importing plant.
    PLANTS, POSITIONS, build, detected = cb.PLANTS, cb.POSITIONS, cb.build, cb.detected

    errors: list[str] = []
    det_hit: dict[tuple[str, str], bool] = {}
    model_hit: dict[tuple[str, str], bool] = {}
    det_tp = det_fp = model_tp = model_fp = 0

    with isolated_data_dir(), patched_server_llm(meter), TestClient(create_app()) as client:
        for plant in PLANTS:
            for position in POSITIONS:
                key = (plant.subtype, position)
                with meter.within(scope=f"{plant.subtype}/{position}"):
                    pid, at = build(client, plant, position, title=f"{plant.subtype}-{position}")
                    det = cb._findings(client, pid, lambda f: f["kind"] in cb.STATE_KINDS)
                    det_hit[key] = any(detected(f, plant, at) for f in det)
                    tp = sum(1 for f in det if detected(f, plant, at))
                    det_tp += tp
                    det_fp += len(det) - tp

                    cb._model_pass(pid, errors)
                    ev = cb._findings(client, pid, lambda f: f["kind"].startswith("evidence_"))
                    model_hit[key] = any(detected(f, plant, at) for f in ev)
                    tp = sum(1 for f in ev if detected(f, plant, at))
                    model_tp += tp
                    model_fp += len(ev) - tp

        with meter.within(scope="clean seed"):
            pid, _ = build(client, None, title="clean-seed")
            clean_det = cb._findings(client, pid, lambda f: f["kind"] in cb.STATE_KINDS)
            det_fp += len(clean_det)
            cb._model_pass(pid, errors)
            clean_ev = cb._findings(client, pid, lambda f: f["kind"].startswith("evidence_"))
            model_fp += len(clean_ev)

    det_plants = [p for p in PLANTS if p.deterministic]
    det_keys = [(p.subtype, pos) for p in det_plants for pos in POSITIONS]
    all_keys = [(p.subtype, pos) for p in PLANTS for pos in POSITIONS]
    det_recall = _ratio(sum(det_hit[k] for k in det_keys), len(det_keys))
    model_recall = _ratio(sum(model_hit[k] for k in all_keys), len(all_keys))

    columns = ["subtype", "deterministic", "det recall", "model recall", "model early", "model middle", "model late"]
    rows = []
    for p in PLANTS:
        keys = [(p.subtype, pos) for pos in POSITIONS]
        rows.append([
            p.subtype,
            "yes" if p.deterministic else "no",
            _ratio(sum(det_hit[k] for k in keys), len(keys)) if p.deterministic else None,
            _ratio(sum(model_hit[k] for k in keys), len(keys)),
            *[model_hit[(p.subtype, pos)] for pos in POSITIONS],
        ])

    summary = {
        "manuscripts": len(all_keys) + 1,
        "deterministic recall": det_recall,
        "model recall": model_recall,
        "deterministic precision": _ratio(det_tp, det_tp + det_fp),
        "model precision": _ratio(model_tp, model_tp + model_fp),
        "clean seed findings (deterministic)": len(clean_det),
        "clean seed findings (model)": len(clean_ev),
        "model pass errors": len(errors),
    }
    notes = [
        "Recall is over planted manuscripts, precision over every finding in planted and clean manuscripts.",
    ]
    if errors:
        notes.append("Model pass errors were counted as misses: " + "; ".join(sorted(set(errors))[:3]))
    return {"summary": summary, "columns": columns, "rows": rows, "notes": notes}
