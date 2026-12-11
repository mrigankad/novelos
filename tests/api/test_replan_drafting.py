"""Revisable plan in the draft loop: a re-plan after a beat changes only what is still ahead,
and the change is posted to the chapter thread."""

import re

import pytest
from sqlmodel import Session, select

from server import llm
from server.agents import runtime
from server.db import engine
from server.models import Chapter, Message, Project, Run

SPLIT = ("- Iris finds the letter | ~150 words\n"
         "- Iris reads it aloud | ~150 words\n"
         "- The river drops | ~300 words\n")


@pytest.fixture(autouse=True)
def sync_jobs(monkeypatch):
    monkeypatch.setattr(runtime, "SYNC", True)
    monkeypatch.setenv("NOVEL_OS_NO_EMBED", "1")


def stub(monkeypatch, log, replies):
    def complete(session, system, user, *, agent=None, max_tokens=None):
        route = llm.Route("fake", "fake-1")
        if "extract canon facts" in system:
            return "- Iris has the letter", route, "fake-1"
        if "re-plan the remaining" in system:
            log.append(("replan", user))
            return (replies.pop(0) if replies else "KEEP"), route, "fake-1"
        m = re.search(r"You are drafting beat (\d) of (\d+)", user)
        if m:
            log.append(("draft", int(m.group(1)), int(m.group(2))))
            return f"Segment {m.group(1)} of {m.group(2)} is written here.", route, "fake-1"
        return "Whole chapter prose.", route, "fake-1"

    monkeypatch.setattr(llm, "complete", complete)


def test_a_replan_after_a_beat_splits_only_the_beats_ahead(client, project, monkeypatch):
    pid = project["id"]
    with Session(engine()) as s:
        s.add(Chapter(project_id=pid, number=1, title="Ch 1", target_words=1000, beats=[
            {"text": "Tomas grafts the first branch", "words": 400},
            {"text": "Iris finds the letter", "words": 300},
            {"text": "The river drops", "words": 300}]))
        p = s.get(Project, pid)
        p.bible = {"draft_candidates": 1}
        s.add(p)
        s.commit()
        scribe = runtime.ensure_cast(s, pid)[1].id
    log = []
    stub(monkeypatch, log, [SPLIT])
    run = runtime.run_task(pid, scribe, "draft", 1)

    drafts = [x for x in log if x[0] == "draft"]
    # beat 1 of 3, then the re-plan split the next beat, so the chapter is now four beats
    assert drafts == [("draft", 1, 3), ("draft", 2, 4), ("draft", 3, 4), ("draft", 4, 4)]

    with Session(engine()) as s:
        saved = s.get(Run, run.id).output
        assert saved["beat_report"]["beats"][0]["text"] == "Tomas grafts the first branch"
        assert len(saved["beat_report"]["beats"]) == 4
        assert saved["replans"][0]["after_beat"] == 1
        assert saved["beat_report"]["beats"][0]["budget"] == 400
        notes = s.exec(select(Message).where(Message.body.contains("Re-planned after beat 1"))).all()
    assert len(notes) == 1 and notes[0].intent == "note"
    assert "added 'Iris reads it aloud'" in notes[0].body


def test_keep_leaves_the_plan_and_posts_nothing(client, project, monkeypatch):
    pid = project["id"]
    with Session(engine()) as s:
        s.add(Chapter(project_id=pid, number=1, title="Ch 1", target_words=900, beats=[
            {"text": "Tomas grafts the first branch", "words": 300},
            {"text": "Iris finds the letter", "words": 300},
            {"text": "The river drops", "words": 300}]))
        p = s.get(Project, pid)
        p.bible = {"draft_candidates": 1}
        s.add(p)
        s.commit()
        scribe = runtime.ensure_cast(s, pid)[1].id
    log = []
    stub(monkeypatch, log, [])
    run = runtime.run_task(pid, scribe, "draft", 1)
    assert [x[0] for x in log].count("replan") == 2  # asked after beats 1 and 2, said KEEP both times
    with Session(engine()) as s:
        assert "replans" not in (s.get(Run, run.id).output or {})
        assert s.exec(select(Message).where(Message.body.contains("Re-planned"))).all() == []
