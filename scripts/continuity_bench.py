"""Plant-and-detect benchmark for continuity, with real models.

Builds the seed manuscript from tests/continuity/plant.py, plants one contradiction per subtype at
each position (early, middle, late), and measures recall for two detectors:

  deterministic  services/continuity.py state checks (no model)
  model          services/guardian_evidence.py, the three-stage pass through the configured model

A clean seed (no plants) measures false positives. The model route is whatever server.llm resolves
for the project's Guardian agent (or the default Connection). Each model run costs roughly one call per
chapter plus one per candidate pair, so a full run is about 15 manuscripts of 6 chapters.

    python scripts/continuity_bench.py                 # both detectors, all subtypes
    python scripts/continuity_bench.py --no-model      # deterministic only, no model calls
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "continuity"))

os.environ.setdefault("NOVEL_OS_DATA_DIR", tempfile.mkdtemp(prefix="novelos-bench-"))
os.environ.setdefault("NOVEL_OS_LOCAL_ONLY", "0")
os.environ.pop("NOVEL_OS_PASSWORD", None)
os.environ.pop("NOVEL_OS_DATABASE_URL", None)

from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session  # noqa: E402

from plant import PLANTS, POSITIONS, build, detected  # noqa: E402
from server.db import engine, reset_engine  # noqa: E402
from server.main import create_app  # noqa: E402
from server.services import guardian_evidence as ge  # noqa: E402

STATE_KINDS = {"dead_character_activity", "absent_character_activity", "lost_object_activity"}


def _findings(client, pid, pred):
    return [f for f in client.get(f"/api/projects/{pid}/continuity").json()["findings"] if pred(f)]


def _model_pass(pid: str, errors: list[str]) -> None:
    try:
        with Session(engine()) as s:
            agent = ge.guardian_agent(s, pid)
            ge.run_check(s, pid, "bench", agent)
    except Exception as e:  # noqa: BLE001 - a failed model call is a miss, reported below
        errors.append(f"{type(e).__name__}: {e}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-model", action="store_true", help="skip the model pass")
    args = ap.parse_args()

    reset_engine()
    errors: list[str] = []
    det_hits: dict[tuple[str, str], bool] = {}
    model_hits: dict[tuple[str, str], bool] = {}
    with TestClient(create_app()) as client:
        for plant in PLANTS:
            for position in POSITIONS:
                pid, at = build(client, plant, position, title=f"{plant.subtype}-{position}")
                det = _findings(client, pid, lambda f: f["kind"] in STATE_KINDS)
                det_hits[(plant.subtype, position)] = any(detected(f, plant, at) for f in det)
                if not args.no_model:
                    _model_pass(pid, errors)
                    ev = _findings(client, pid, lambda f: f["kind"].startswith("evidence_"))
                    model_hits[(plant.subtype, position)] = any(detected(f, plant, at) for f in ev)
        # Clean seed: every finding here is a false positive.
        fp_model = 0
        pid, _ = build(client, None, title="clean-seed")
        fp_det = len(_findings(client, pid, lambda f: f["kind"] in STATE_KINDS))

        if not args.no_model:
            _model_pass(pid, errors)
            fp_model = len(_findings(client, pid, lambda f: f["kind"].startswith("evidence_")))

    def rate(hits, keys):
        vals = [hits[k] for k in keys if k in hits]
        return sum(vals) / len(vals) if vals else float("nan")

    print("Recall by subtype (deterministic | model), across early, middle and late")
    print(f"{'subtype':<22}{'det':>8}{'model':>10}{'  early':>9}{'middle':>9}{'late':>8}")
    for plant in PLANTS:
        keys = [(plant.subtype, p) for p in POSITIONS]
        d_s = f"{rate(det_hits, keys):.2f}" if plant.deterministic else "n/a"
        m_s = "-" if args.no_model else f"{rate(model_hits, keys):.2f}"
        cells = []
        for p in POSITIONS:
            k = (plant.subtype, p)
            det_mark = "D" if det_hits.get(k) else "-"
            mod_mark = "M" if model_hits.get(k) else "-"
            cells.append(det_mark if args.no_model else det_mark + mod_mark)
        print(f"{plant.subtype:<22}{d_s:>8}{m_s:>10}  {cells[0]:>6}{cells[1]:>8}{cells[2]:>8}")

    print("\nRecall by position (deterministic over its subtypes, model over all subtypes)")
    for p in POSITIONS:
        d = rate(det_hits, [(pl.subtype, p) for pl in PLANTS if pl.deterministic])
        m = rate(model_hits, [(pl.subtype, p) for pl in PLANTS])
        print(f"  {p:<8} deterministic {d:.2f}   model {'-' if args.no_model else f'{m:.2f}'}")

    print(f"\nClean seed false positives: deterministic {fp_det}"
          + ("" if args.no_model else f", model {fp_model}"))
    if errors:
        print(f"\nModel pass errors ({len(errors)}), counted as misses:")
        for e in sorted(set(errors))[:5]:
            print("  " + e)
    reset_engine()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
