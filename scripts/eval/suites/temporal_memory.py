"""Temporal memory: does recall answer "as of chapter N" with the fact that was true then?

Loads the fixture book's facts into server.agents.memory (bi-temporal rows; retcons go through
supersede()). For each question it asks memory.recall with as_of=N and scores the ranking:

  exact match   the top-ranked memory is the gold fact (same text)
  hit@3         the gold fact is among the top three
  leaks         recalled memories that were not valid at chapter N (should be zero)

Retrieval only: no model is called, so the provider does not change these numbers. The point is to
check the memory layer that an answer would be built on.
"""

from __future__ import annotations

from ..fixtures import TEMPORAL_FACTS, TEMPORAL_QUESTIONS
from ..isolation import isolated_data_dir
from ..meter import Meter


def _valid_at(m, as_of):
    if as_of is None:
        return m.valid_to_chapter is None
    return m.valid_from_chapter <= as_of and (m.valid_to_chapter is None or m.valid_to_chapter > as_of)


def _ratio(num: int, den: int):
    return round(num / den, 3) if den else None


def run(meter: Meter) -> dict:  # noqa: ARG001 - retrieval only, no model calls
    from sqlmodel import Session, SQLModel

    from server import models  # noqa: F401 - registers every table on SQLModel.metadata
    from server.agents import memory as mem
    from server.db import engine
    from server.models import Project

    rows = []
    exact = hits = leaks = 0
    para_exact = para_total = 0
    with isolated_data_dir():
        SQLModel.metadata.create_all(engine())
        with Session(engine()) as s:
            project = Project(title="Eval fixture: temporal memory")
            s.add(project)
            s.commit()
            pid = project.id

            ids: dict[str, str] = {}
            for fact in TEMPORAL_FACTS:
                if fact.get("retcon_of"):
                    new = mem.supersede(s, pid, ids[fact["retcon_of"]], fact["content"], fact["chapter"])
                else:
                    new = mem.remember(s, pid, "fact", fact["content"], chapter=fact["chapter"])
                ids[fact["key"]] = new.id
            content_by_key = {f["key"]: f["content"] for f in TEMPORAL_FACTS}

            for case in TEMPORAL_QUESTIONS:
                picked = mem.recall(s, pid, case["q"], as_of=case["as_of"], k=5, touch=False)
                gold = content_by_key[case["gold"]]
                top = picked[0].content if picked else ""
                hit3 = gold in [m.content for m in picked[:3]]
                leak = sum(1 for m in picked if not _valid_at(m, case["as_of"]))
                exact += top == gold
                hits += hit3
                leaks += leak
                if case.get("paraphrase"):
                    para_total += 1
                    para_exact += top == gold
                as_of_txt = "now" if case["as_of"] is None else f"ch {case['as_of']}"
                kind = "paraphrase" if case.get("paraphrase") else "lexical"
                rows.append([case["q"], as_of_txt, case["gold"], kind, top, "yes" if top == gold else "no",
                             "yes" if hit3 else "no", leak])

    n = len(TEMPORAL_QUESTIONS)
    summary = {
        "facts": len(TEMPORAL_FACTS),
        "retcons": sum(1 for f in TEMPORAL_FACTS if f.get("retcon_of")),
        "questions": n,
        "exact match": _ratio(exact, n),
        "exact match (lexical)": _ratio(exact - para_exact, n - para_total),
        "exact match (paraphrase)": _ratio(para_exact, para_total),
        "hit@3": _ratio(hits, n),
        "leaks": leaks,
    }
    return {
        "summary": summary,
        "columns": ["question", "as of", "gold fact", "kind", "top-1 recalled", "exact", "hit@3", "leaks"],
        "rows": rows,
        "notes": ["Exact match compares the top-ranked recalled text with the gold fact's text."],
    }
