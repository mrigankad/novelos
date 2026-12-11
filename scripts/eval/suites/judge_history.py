"""Judge: how often does the pairwise judge agree with the author's accept or reject?

A synthetic history of proposals is built from fixtures.JUDGE_BASE. Half the proposals remove filler
words from the current text (the author keeps the clean version), and half add filler to it (the author
keeps the current one). A seeded share of the author labels is flipped on purpose, so the history is
not trivially solvable; those flips are known only because the data is synthetic.

Each case goes through judge.pairwise (the production slot-swapping judge) with the meter as its model.
The verdicts are stored as VersionDecision rows and scored with judge.agreement, the same function the
studio's agreement endpoint uses. Rows are never written to a database.
"""

from __future__ import annotations

import random

from ..fixtures import JUDGE_BASE, JUDGE_CASES, JUDGE_FILLERS, JUDGE_NOISE, JUDGE_SEED
from ..meter import Meter


def _with_fillers(text: str, rng: random.Random) -> str:
    words = text.split()
    for _ in range(2):
        words.insert(rng.randrange(1, len(words)), rng.choice(JUDGE_FILLERS))
    return " ".join(words)


def judge_cases() -> list[dict]:
    rng = random.Random(JUDGE_SEED)
    cases = []
    for i in range(JUDGE_CASES):
        clean = JUDGE_BASE[i % len(JUDGE_BASE)]
        filled = _with_fillers(clean, rng)
        tightening = rng.random() < 0.5
        if tightening:  # the revision removes the filler: the author should accept
            current, proposed, author_keeps_proposal = filled, clean, True
        else:  # the revision adds filler: the author should reject
            current, proposed, author_keeps_proposal = clean, filled, False
        flipped = rng.random() < JUDGE_NOISE
        if flipped:
            author_keeps_proposal = not author_keeps_proposal
        cases.append({
            "id": f"case-{i:02d}",
            "kind": "tightening" if tightening else "padding",
            "current": current,
            "proposed": proposed,
            "author": "accept" if author_keeps_proposal else "reject",
            "flipped": flipped,
        })
    return cases


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _History:
    """Just enough of a Session for judge.agreement: exec(...) returns every stored row."""

    def __init__(self, rows):
        self._rows = rows

    def exec(self, _stmt):
        return _Rows(self._rows)


def run(meter: Meter) -> dict:
    from server.agents import judge
    from server.models import VersionDecision

    cases = judge_cases()
    rows, table = [], []
    for case in cases:
        verdict = judge.pairwise(meter.complete, case["current"], case["proposed"], seed=case["id"])
        row = VersionDecision(project_id="eval", version_id=case["id"], chapter=0, agent_id="eval",
                              judge_prefers=verdict, decision=case["author"])
        rows.append(row)
        agrees = (verdict == judge.PROPOSED) == (case["author"] == "accept") if verdict else None
        table.append([case["id"], case["kind"], case["author"], verdict or "none",
                      "n/a" if agrees is None else ("yes" if agrees else "no"),
                      "yes" if case["flipped"] else "no"])

    stats = judge.agreement(_History(rows), "eval")
    flips = sum(1 for c in cases if c["flipped"])
    summary = {
        "cases": len(cases),
        "author labels flipped on purpose": flips,
        "judged": stats["judged"],
        "agreement rate": stats["agreement_rate"],
        "accepted when judge proposed": stats["accepted_when_judge_proposed"],
        "rejected when judge kept current": stats["rejected_when_judge_kept_current"],
        "no usable verdict": len(cases) - stats["judged"],
    }
    notes = [
        "Agreement is judge.agreement over the verdicts. Flipped labels cap it below 1.0 by construction.",
        "A judge that always answers the same slot would score about half here; slot swapping is what prevents it.",
    ]
    return {
        "summary": summary,
        "columns": ["case", "kind", "author", "judge", "agrees", "label flipped"],
        "rows": table,
        "notes": notes,
    }
