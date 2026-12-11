"""Outline-controlled drafting: budgeted beats, beat-by-beat drafting, and the post-draft check."""

from __future__ import annotations

import pytest
from sqlmodel import Session

from server import llm
from server.agents import outline
from server.agents import runtime
from server.db import engine
from server.models import Chapter, Run


@pytest.fixture(autouse=True)
def sync_jobs(monkeypatch):
    monkeypatch.setattr(runtime, "SYNC", True)
    monkeypatch.setenv("NOVEL_OS_NO_EMBED", "1")


PLAN = ("SYNOPSIS: Tomas and Iris clear the orchard before the frost.\n"
        "BEATS:\n"
        "- Tomas grafts the first branch in the cold | ~400 words\n"
        "- Iris finds the letter under the sink | ~300 words\n"
        "- The river drops and the gate sticks\n")

SEGMENTS = {
    "grafts": "Tomas grafts the first branch while the cold bites his hands. The knife slips twice, then the scion takes.",
    "letter": "Iris finds the letter under the sink and reads the first line twice before she sits down.",
    "river": "The river drops overnight and the gate sticks on its hinge.",
}


def stub(monkeypatch, draft_log):
    """Plan replies with PLAN; each beat-draft call returns the segment for its beat."""
    def complete(session, system, user, *, agent=None, max_tokens=None):
        if "extract canon facts" in system:
            return "- Iris has the letter", llm.Route("fake", "fake-1"), "fake-1"
        if "Plan this chapter" in user:
            return PLAN, llm.Route("fake", "fake-1"), "fake-1"
        if "re-plan the remaining" in system:
            return "KEEP", llm.Route("fake", "fake-1"), "fake-1"
        draft_log.append(user)
        for key, seg in SEGMENTS.items():
            if f"beat {[k for k in SEGMENTS].index(key) + 1} of 3" in user:
                return seg, llm.Route("fake", "fake-1"), "fake-1"
        return "Whole chapter prose, no beats.", llm.Route("fake", "fake-1"), "fake-1"

    monkeypatch.setattr(llm, "complete", complete)


def set_candidates(pid, n):
    from server.models import Project
    with Session(engine()) as s:
        p = s.get(Project, pid)
        p.bible = {**(p.bible or {}), "draft_candidates": n}
        s.add(p)
        s.commit()


def scribe(pid):
    with Session(engine()) as s:
        return runtime.ensure_cast(s, pid)[1].id  # Scribe


def chapter(pid, n=1, **kw):
    with Session(engine()) as s:
        s.add(Chapter(project_id=pid, number=n, title=f"Ch {n}", **kw))
        s.commit()


def test_beats_keep_word_budgets_that_add_up_to_the_target():
    items = outline.budgeted_beats(outline.parse_beats(
        ["- A beat (~400 words)", "- B | 300 words", "- C"]), 1000)
    assert [i["words"] for i in items] == [400, 300, 300]
    assert sum(i["words"] for i in items) == 1000
    # stored string beats (older books) still work and get an even share
    old = outline.budgeted_beats(["one", "two"], 1000)
    assert [i["words"] for i in old] == [500, 500]
    # budgets are scaled when the planner's numbers miss the target
    scaled = outline.budgeted_beats([{"text": "x", "words": 100}, {"text": "y", "words": 100}], 1000)
    assert sum(i["words"] for i in scaled) == 1000


def test_check_scores_coverage_and_length_per_beat():
    items = outline.budgeted_beats([{"text": "Tomas grafts the first branch", "words": 20},
                                    {"text": "Iris finds the letter", "words": 20}], 40)
    rep = outline.check_beats(items, ["Tomas grafts the first branch in the cold, clean and quick.",
                                      "The weather changes."])
    first, second = rep["beats"]
    assert first["coverage"] == 1.0 and first["words"] == 11 and first["error"] == round(-9 / 20, 3)
    assert second["coverage"] == 0.0 and second["error"] < 0  # missed the beat entirely
    assert rep["target_words"] == 40 and rep["words"] == first["words"] + second["words"]
    assert rep["mean_coverage"] == 0.5


def test_plan_stores_budgeted_beats(client, project, monkeypatch):
    pid = project["id"]
    chapter(pid, 1, target_words=1000)
    stub(monkeypatch, [])
    with Session(engine()) as s:
        architect = runtime.ensure_cast(s, pid)[0].id
    runtime.run_task(pid, architect, "plan", 1)
    ch = client.get(f"/api/projects/{pid}/chapters/1").json()
    assert ch["beats"][0] == {"text": "Tomas grafts the first branch in the cold", "words": 400}
    assert sum(b["words"] for b in ch["beats"]) == 1000
    assert len(ch["beats"]) == 3


def test_draft_goes_beat_by_beat_with_budgets_and_records_the_check(client, project, monkeypatch):
    pid = project["id"]
    chapter(pid, 1, target_words=1000, beats=[
        {"text": "Tomas grafts the first branch in the cold", "words": 400},
        {"text": "Iris finds the letter under the sink", "words": 300},
        {"text": "The river drops and the gate sticks", "words": 300},
    ])
    set_candidates(pid, 1)  # one candidate per beat: the plain outline path
    log = []
    stub(monkeypatch, log)
    run = runtime.run_task(pid, scribe(pid), "draft", 1)
    assert len(log) == 3  # one request per beat, not one for the whole chapter
    assert "Length for this beat: about 400 words" in log[0] and "beat 1 of 3" in log[0]
    assert "Draft so far" not in log[0] and "Draft so far" in log[1]
    assert "Tomas grafts" in log[0].split("## Your task")[1] and "Iris finds" not in log[0].split("## Your task")[1]
    assert "grafts" in log[1].split("Draft so far")[1]

    with Session(engine()) as s:
        saved = s.get(Run, run.id)
        rep = saved.output["beat_report"]
    assert [b["beat"] for b in rep["beats"]] == [1, 2, 3]
    assert all(b["coverage"] == 1.0 for b in rep["beats"])
    assert rep["beats"][0]["budget"] == 400 and rep["beats"][0]["words"] == len(SEGMENTS["grafts"].split())
    assert rep["beats"][1]["error"] == round((len(SEGMENTS["letter"].split()) - 300) / 300, 3)
    assert saved.output["words"] > 0 and saved.output["facts"] == ["Iris has the letter"]
    text = client.get(f"/api/projects/{pid}/chapters/1").json()["text"]
    assert "Tomas grafts" in text and "The river drops" in text
    assert text.index("Tomas") < text.index("Iris") < text.index("The river")


def test_chapter_without_beats_still_drafts_in_one_request(client, project, monkeypatch):
    pid = project["id"]
    chapter(pid, 2)
    log = []
    stub(monkeypatch, log)
    run = runtime.run_task(pid, scribe(pid), "draft", 2)
    assert len(log) == 1
    with Session(engine()) as s:
        assert "beat_report" not in (s.get(Run, run.id).output or {})


def test_beat_context_shows_budgets(client, project, monkeypatch):
    pid = project["id"]
    chapter(pid, 3, target_words=900, beats=[{"text": "The river drops", "words": 450}, "Gate sticks"])
    with Session(engine()) as s:
        from server.agents import context as ctx
        pack = ctx.build(s, pid, runtime.ensure_cast(s, pid)[1], "draft", 3, "")
    assert "- The river drops (about 450 words)" in pack.user and "- Gate sticks" in pack.user
