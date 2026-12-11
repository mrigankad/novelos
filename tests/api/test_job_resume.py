"""Jobs survive a restart: a crash mid-draft or mid-import resumes from its checkpoint, a resumed
run never runs twice, resumes are capped, and a failed run can be retried."""

import re

import pytest
from sqlmodel import Session, select

from server import jobs, llm, recovery
from server.agents import onboard, runtime
from server.db import engine
from server.importer.parse import ParsedBook, ParsedChapter
from server.models import Chapter, ChapterVersion, Memory, Project, Run

BEATS = [{"text": f"Beat {n} happens", "words": 250} for n in range(1, 5)]
CH1 = "Iris Vane walked to Saltmarsh Abbey at dawn. Brother Tomas waited by the gate."
CH2 = "Later, Tomas led her through Saltmarsh Abbey. The bells rang for Iris Vane."


class Crash(BaseException):
    """Stands in for the process dying. Nothing in the job catches it, so the run stays 'running'."""


@pytest.fixture(autouse=True)
def sync_jobs(monkeypatch):
    monkeypatch.setattr(runtime, "SYNC", True)
    monkeypatch.setattr(onboard, "SYNC", True)
    monkeypatch.setenv("NOVEL_OS_NO_EMBED", "1")


def draft_stub(monkeypatch, log, *, crash_on=None, fail_on=None):
    """Beats are drafted in order. crash_on / fail_on: that beat raises once (a crash, or a model error)."""
    state = {"crash": crash_on, "fail": fail_on}

    def complete(session, system, user, *, agent=None, max_tokens=None):
        route = llm.Route("fake", "fake-1")
        if "extract canon facts" in system:
            return "- Iris has the letter", route, "fake-1"
        if "re-plan the remaining" in system:
            return "KEEP", route, "fake-1"
        m = re.search(r"You are drafting beat (\d) of (\d+)", user)
        if m:
            n = int(m.group(1))
            if state["crash"] == n:
                state["crash"] = None
                raise Crash(f"beat {n}")
            if state["fail"] == n:
                state["fail"] = None
                raise RuntimeError("model timed out")
            log.append(n)
            return f"Segment {n} is written here.", route, "fake-1"
        return "Whole chapter prose.", route, "fake-1"

    monkeypatch.setattr(llm, "complete", complete)


def scribe_with_chapter(pid):
    with Session(engine()) as s:
        s.add(Chapter(project_id=pid, number=1, title="Ch 1", target_words=1000, beats=BEATS))
        p = s.get(Project, pid)
        p.bible = {"draft_candidates": 1}
        s.add(p)
        s.commit()
        return next(a.id for a in runtime.ensure_cast(s, pid) if a.role == "scribe")


def draft_runs(pid):
    with Session(engine()) as s:
        return s.exec(select(Run).where(Run.project_id == pid, Run.task == "draft")).all()


def test_crash_after_beat_two_resumes_and_each_beat_lands_once(client, project, monkeypatch):
    pid = project["id"]
    scribe = scribe_with_chapter(pid)
    log = []
    draft_stub(monkeypatch, log, crash_on=3)

    with pytest.raises(Crash):
        runtime.run_task(pid, scribe, "draft", 1)
    run_id = draft_runs(pid)[0].id
    with Session(engine()) as s:
        run = s.get(Run, run_id)
        assert run.status == "running"  # the process died here
        assert run.checkpoint["draft"]["next"] == 2
        assert len(run.checkpoint["draft"]["segments"]) == 2
    assert log == [1, 2]

    # Restart: the run is re-queued and continues from beat 3.
    assert recovery.recover_interrupted(inline=True) == {"runs": 0, "research": 0, "resumed": 1}
    with Session(engine()) as s:
        run = s.get(Run, run_id)
        assert run.status == "done" and run.resume_count == 1
        ch = s.exec(select(Chapter).where(Chapter.project_id == pid)).one()
        assert ch.status == "drafted"
        for n in range(1, 5):
            assert ch.text.count(f"Segment {n} is written here.") == 1
        drafts = s.exec(select(ChapterVersion).where(ChapterVersion.chapter_id == ch.id,
                                                     ChapterVersion.kind == "draft")).all()
        assert len(drafts) == 1
        facts = s.exec(select(Memory).where(Memory.project_id == pid, Memory.kind == "fact")).all()
        assert len(facts) == 1
    assert log == [1, 2, 3, 4]  # beats 1 and 2 were not drafted again

    # A second recovery pass finds nothing left to do.
    assert recovery.recover_interrupted(inline=True) == {"runs": 0, "research": 0, "resumed": 0}


def test_a_run_is_resumed_once_when_two_passes_race(client, project):
    pid = project["id"]
    with Session(engine()) as s:
        run = Run(project_id=pid, task="draft", status="running", checkpoint={"draft": {"next": 1}})
        s.add(run)
        s.commit()
        rid = run.id

    assert jobs.claim_for_resume(rid, "running", 0) is True
    # The loser of the race sees the state it read is stale and does nothing.
    assert jobs.claim_for_resume(rid, "running", 0) is False

    calls = []

    def fn(run_id):
        calls.append(run_id)
        return {}

    jobs._execute(rid, pid, fn)  # noqa: SLF001
    jobs._execute(rid, pid, fn)  # noqa: SLF001 - second executor: the run is no longer queued
    assert calls == [rid]


def test_resumes_are_capped_at_two(client, project, monkeypatch):
    pid = project["id"]
    scribe = scribe_with_chapter(pid)
    inp = {"instruction": "", "thread_id": None, "hops": 0, "pipeline": [], "pipeline_index": 0,
           "pipeline_total": 0}
    with Session(engine()) as s:
        s.add(Run(project_id=pid, agent_id=scribe, task="draft", chapter=1, status="running", input=inp,
                  checkpoint={"draft": {"next": 1}}, resume_count=jobs.MAX_RESUMES))
        s.commit()

    assert recovery.recover_interrupted(inline=True) == {"runs": 1, "research": 0, "resumed": 0}
    run = draft_runs(pid)[0]
    assert run.status == "failed" and run.resume_count == jobs.MAX_RESUMES
    assert run.error.startswith(recovery.INTERRUPTED) and "resumed 2 times" in run.error


def test_a_crash_between_chapters_resumes_the_import(client, project, monkeypatch):
    pid = project["id"]
    log = []

    def complete(session, system, user, *, agent=None, max_tokens=None):
        log.append(system[:20])
        if "## Candidates" in user:
            return "[]", llm.Route("fake", "fake-1"), "fake-1"
        return "- Iris is brave.\n- Tomas keeps the gate.", llm.Route("fake", "fake-1"), "fake-1"

    monkeypatch.setattr(llm, "complete", complete)
    real_mark = onboard._mark

    def crash_while_writing_chapter_two(s, run_id, data):
        if data.get("written") == 2:
            raise Crash("power cut")
        real_mark(s, run_id, data)

    monkeypatch.setattr(onboard, "_mark", crash_while_writing_chapter_two)
    book = ParsedBook(chapters=[ParsedChapter(title="Arrival", act=1, text=CH1, words=12),
                                ParsedChapter(title="Bells", act=1, text=CH2, words=13)],
                      detected_by="test")
    with pytest.raises(Crash):
        onboard.start(pid, book, "book.txt")

    with Session(engine()) as s:
        run = s.exec(select(Run).where(Run.project_id == pid, Run.task == "import")).one()
        assert run.status == "running" and run.checkpoint["written"] == 1
        assert len(s.exec(select(Chapter).where(Chapter.project_id == pid)).all()) == 1
        run_id = run.id

    monkeypatch.setattr(onboard, "_mark", real_mark)
    assert recovery.recover_interrupted(inline=True)["resumed"] == 1

    with Session(engine()) as s:
        run = s.get(Run, run_id)
        assert run.status == "done", run.error
        assert run.output["chapters"] == 2 and run.output["errors"] == []
        chapters = s.exec(select(Chapter).where(Chapter.project_id == pid).order_by(Chapter.number)).all()
        assert [c.number for c in chapters] == [1, 2]
        for c in chapters:
            snaps = s.exec(select(ChapterVersion).where(ChapterVersion.chapter_id == c.id)).all()
            assert len(snaps) == 1
        facts = s.exec(select(Memory).where(Memory.project_id == pid, Memory.kind == "fact")).all()
        assert sorted(m.chapter for m in facts) == [1, 1, 2, 2]  # each chapter's facts stored once
        assert s.get(Project, pid).status == "revising"


def test_failed_draft_is_retried_with_the_same_input_and_keeps_its_beats(client, project, monkeypatch):
    pid = project["id"]
    scribe = scribe_with_chapter(pid)
    log = []
    draft_stub(monkeypatch, log, fail_on=3)

    runtime.run_task(pid, scribe, "draft", 1)  # a model error: the run fails, nothing is raised
    failed = next(r for r in client.get(f"/api/projects/{pid}/runs").json() if r["task"] == "draft")
    assert failed["status"] == "failed" and failed["retryable"] is True
    assert "model timed out" in failed["error"]

    r = client.post(f"/api/projects/{pid}/runs/{failed['id']}/retry")
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["id"] != failed["id"] and new["status"] == "done"
    assert (new["task"], new["chapter"], new["agent_id"]) == ("draft", 1, scribe)
    assert log == [1, 2, 3, 4]
    with Session(engine()) as s:
        ch = s.exec(select(Chapter).where(Chapter.project_id == pid)).one()
        for n in range(1, 5):
            assert ch.text.count(f"Segment {n} is written here.") == 1

    # Only a failed run can be retried.
    assert client.post(f"/api/projects/{pid}/runs/{new['id']}/retry").status_code == 409


def test_retry_refuses_a_run_it_cannot_rebuild(client, project):
    pid = project["id"]
    with Session(engine()) as s:
        s.add(Run(project_id=pid, task="check", status="failed", error="boom", input={"pass": "evidence"}))
        s.commit()
    run = client.get(f"/api/projects/{pid}/runs").json()[0]
    assert run["retryable"] is False
    assert client.post(f"/api/projects/{pid}/runs/{run['id']}/retry").status_code == 409
