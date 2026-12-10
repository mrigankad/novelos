"""Chapter reflections: written when a chapter is committed, ranked like any other memory."""

from __future__ import annotations

import pytest
from sqlmodel import Session, select

from server import llm
from server.agents import memory as mem
from server.agents import reflect
from server.agents import runtime
from server.db import engine
from server.models import Memory, Run


@pytest.fixture(autouse=True)
def sync_jobs(monkeypatch):
    monkeypatch.setattr(runtime, "SYNC", True)
    monkeypatch.setenv("NOVEL_OS_NO_EMBED", "1")


def stub_reflections(monkeypatch, reply):
    """Stub LLM: `reply` is a string or a callable(user) -> string. Returns the call log."""
    calls = []

    def complete(session, system, user, *, agent=None, max_tokens=None):
        calls.append({"system": system, "user": user})
        text = reply(user) if callable(reply) else reply
        return text, llm.Route("fake", "fake-1"), "fake-1"

    monkeypatch.setattr(llm, "complete", complete)
    return calls


REFLECTIONS = (
    "Here are my reflections:\n"
    "- [score 8] Iris is hiding the letter because she fears being the one who left.\n"
    "- [3/10] Tomas notices the weather before anyone else does.\n"
    "- [9] The orchard is now a debt, not an inheritance.\n"
    "- [6] A fourth line the model should not have added.\n"
)


def test_parser_reads_scores_and_caps_at_three():
    got = reflect.parse_reflections(REFLECTIONS)
    assert [round(i, 1) for i, _ in got] == [0.8, 0.3, 0.9]
    assert got[0][1].startswith("Iris is hiding")
    assert reflect.parse_reflections("- 2024 was a year\n- no score here") == []
    assert reflect.parse_reflections("- [12] capped")[0][0] == 1.0


def _chapter(pid, n, text):
    from server.models import Chapter
    with Session(engine()) as s:
        s.add(Chapter(project_id=pid, number=n, title=f"Ch {n}", text=text, status="drafted"))
        s.commit()


def _patch_status(client, pid, n, status):
    return client.patch(f"/api/projects/{pid}/chapters/{n}", json={"status": status})


def test_committing_a_chapter_writes_reflections_that_recall_ranks(client, project, monkeypatch):
    pid = project["id"]
    _chapter(pid, 4, "Iris found the letter under the sink and said nothing to Tomas about it.")
    with Session(engine()) as s:
        mem.remember(s, pid, "fact", "Iris found a letter under the sink.", chapter=4)
    calls = stub_reflections(monkeypatch, REFLECTIONS)

    assert _patch_status(client, pid, 4, "drafting").status_code == 200
    assert calls == []  # not committed yet: no reflection

    assert _patch_status(client, pid, 4, "final").status_code == 200
    assert len(calls) == 1
    assert "Iris found a letter under the sink." in calls[0]["user"]  # facts from the chapter are in the prompt

    with Session(engine()) as s:
        rows = list(s.exec(select(Memory).where(Memory.kind == "reflection")).all())
        assert len(rows) == 3
        assert {r.chapter for r in rows} == {4}
        assert all(r.valid_to_chapter is None for r in rows)
        assert sorted(round(r.importance, 1) for r in rows) == [0.3, 0.8, 0.9]
        runs = s.exec(select(Run).where(Run.task == "reflect")).all()
        assert len(runs) == 1 and runs[0].status == "done"
        assert len(runs[0].output["reflections"]) == 3
        got = mem.recall(s, pid, "Why is Iris hiding the letter?", chapter=4, k=12, touch=False)
        assert any(m.kind == "reflection" and "hiding the letter" in m.content for m in got)

    # Committing again (after a re-edit) replaces the earlier reflections instead of piling up.
    _patch_status(client, pid, 4, "revising")
    _patch_status(client, pid, 4, "final")
    with Session(engine()) as s:
        active = s.exec(select(Memory).where(Memory.kind == "reflection", Memory.valid_to_chapter == None)).all()  # noqa: E711
        closed = s.exec(select(Memory).where(Memory.kind == "reflection", Memory.valid_to_chapter != None)).all()  # noqa: E711
        assert len(active) == 3 and len(closed) == 3


def test_reflection_job_skips_empty_chapters_and_bad_replies(client, project, monkeypatch):
    pid = project["id"]
    _chapter(pid, 1, "")
    stub_reflections(monkeypatch, "I have nothing to add.")
    _patch_status(client, pid, 1, "final")
    with Session(engine()) as s:
        run = s.exec(select(Run).where(Run.task == "reflect")).first()
        assert run.status == "done" and run.output == {"reflections": [], "skipped": "chapter has no text"}
    _chapter(pid, 2, "Tomas plants the grafts in the cold.")
    stub_reflections(monkeypatch, "I have nothing to add.")
    _patch_status(client, pid, 2, "final")
    with Session(engine()) as s:
        assert s.exec(select(Memory).where(Memory.kind == "reflection")).first() is None


def test_reflect_chapter_direct(project, monkeypatch):
    pid = project["id"]
    _chapter(pid, 7, "Long text about the river and the drought.")
    stub_reflections(monkeypatch, REFLECTIONS)
    with Session(engine()) as s:
        out = reflect.reflect_chapter(s, pid, 7)
        assert len(out["reflections"]) == 3
        assert all(r["id"] for r in out["reflections"])
