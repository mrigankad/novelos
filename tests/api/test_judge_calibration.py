"""Calibrated judge end to end: a proposal is judged when it is made, the author's accept or reject
is recorded, and the endpoint reports how often the two agreed."""

import pytest
from sqlmodel import Session, select

from server import llm
from server.agents import judge, runtime
from server.db import engine
from server.models import Chapter, ChapterVersion, Project, VersionDecision


@pytest.fixture(autouse=True)
def sync_jobs(monkeypatch):
    monkeypatch.setattr(runtime, "SYNC", True)
    monkeypatch.setenv("NOVEL_OS_NO_EMBED", "1")


def fake(monkeypatch, judge_mode):
    """The editor always proposes 'New text here.'. The judge prefers the proposal or the
    current text, as judge_mode says; "garbled" gives it nothing usable."""
    def complete(session, system, user, *, agent=None, max_tokens=None):
        route = llm.Route("fake", "fake-1")
        if judge.PAIR_SYSTEM in system:
            if judge_mode == "garbled":
                return "hmm", route, "fake-1"
            in_a = "New text here." in user.split("## Version B")[0]
            want_new = judge_mode == "proposed"
            return f"PREFER: {'A' if in_a == want_new else 'B'}", route, "fake-1"
        if agent and agent.role == "editor":
            return ("[REVISED_CHAPTER]\nNew text here.\n[/REVISED_CHAPTER]\n[EDITOR_STATE_UPDATE]\n"
                    "Improvements_Made:\n  - tighter\n[/EDITOR_STATE_UPDATE]"), route, "fake-1"
        return "Nothing.", route, "fake-1"

    monkeypatch.setattr(llm, "complete", complete)


def propose_and_answer(client, pid, n, answer):
    client.post(f"/api/projects/{pid}/chapters/{n}/tasks/edit")
    tid = client.get(f"/api/projects/{pid}/chapters/{n}/thread").json()["id"]
    msgs = client.get(f"/api/projects/{pid}/threads/{tid}/messages").json()
    prop = [m for m in msgs if m["intent"] == "proposal"][-1]
    client.post(f"/api/projects/{pid}/threads/{tid}/messages/{prop['id']}/actions/{answer}")


def add_chapters(pid, n):
    with Session(engine()) as s:
        for i in range(1, n + 1):
            s.add(Chapter(project_id=pid, number=i, title=f"Ch {i}", text=f"Old text {i}."))
        s.commit()


def test_the_author_answer_is_matched_to_the_judge_verdict(client, project, monkeypatch):
    pid = project["id"]
    add_chapters(pid, 3)
    fake(monkeypatch, "proposed")
    propose_and_answer(client, pid, 1, "accept")   # judge backed it, author accepted: agree
    fake(monkeypatch, "current")
    propose_and_answer(client, pid, 2, "reject")   # judge kept current, author rejected: agree
    fake(monkeypatch, "proposed")
    propose_and_answer(client, pid, 3, "reject")   # judge backed it, author rejected: disagree

    with Session(engine()) as s:
        rows = s.exec(select(VersionDecision).where(VersionDecision.project_id == pid)).all()
        assert sorted((r.chapter, r.judge_prefers, r.decision) for r in rows) == [
            (1, "proposed", "accept"), (2, "current", "reject"), (3, "proposed", "reject")]
    body = client.get(f"/api/projects/{pid}/judge/agreement").json()
    assert body["proposals"] == 3 and body["judged"] == 3 and body["pending"] == 0
    assert body["agreements"] == 2 and body["agreement_rate"] == 0.667
    assert body["accepted_when_judge_proposed"] == 0.5
    assert body["rejected_when_judge_kept_current"] == 1.0


def test_a_proposal_with_no_judge_answer_is_recorded_but_not_scored(client, project, monkeypatch):
    pid = project["id"]
    add_chapters(pid, 1)
    fake(monkeypatch, "garbled")
    propose_and_answer(client, pid, 1, "accept")
    body = client.get(f"/api/projects/{pid}/judge/agreement").json()
    assert body == {"proposals": 1, "pending": 0, "decided": 1, "judged": 0, "agreements": 0,
                    "agreement_rate": None, "accepted_when_judge_proposed": None,
                    "rejected_when_judge_kept_current": None}


def test_an_open_proposal_is_pending(client, project, monkeypatch):
    pid = project["id"]
    add_chapters(pid, 1)
    fake(monkeypatch, "proposed")
    client.post(f"/api/projects/{pid}/chapters/1/tasks/edit")
    body = client.get(f"/api/projects/{pid}/judge/agreement").json()
    assert body["proposals"] == 1 and body["pending"] == 1 and body["agreement_rate"] is None


def test_agreement_for_an_unknown_project_is_404(client):
    assert client.get("/api/projects/nope/judge/agreement").status_code == 404


def test_a_proposal_stores_its_version(client, project, monkeypatch):
    pid = project["id"]
    add_chapters(pid, 1)
    fake(monkeypatch, "proposed")
    client.post(f"/api/projects/{pid}/chapters/1/tasks/edit")
    with Session(engine()) as s:
        row = s.exec(select(VersionDecision)).one()
        assert s.get(ChapterVersion, row.version_id).kind == "edit"
        assert s.get(Project, pid) is not None
