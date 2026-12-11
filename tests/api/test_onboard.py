"""First-run import: one tracked job writes chapters, Codex proposals and memory facts."""

from __future__ import annotations

import json

import pytest
from sqlmodel import Session, select

from server import llm
from server.agents import extract as ex
from server.agents import onboard
from server.db import engine
from server.models import Chapter, Memory, Project

CH1 = ("Iris Vane walked to Saltmarsh Abbey at dawn. Brother Tomas waited by the gate. "
       "\"You came,\" said Tomas. Iris Vane nodded.")
CH2 = "Later, Tomas led her through Saltmarsh Abbey. The bells of Saltmarsh Abbey rang. Iris Vane listened."
DOC = f"Chapter 1: Arrival\n\n{CH1}\n\nChapter 2: Bells\n\n{CH2}\n"


@pytest.fixture(autouse=True)
def sync_jobs(monkeypatch):
    monkeypatch.setattr(ex, "SYNC", True)
    monkeypatch.setattr(onboard, "SYNC", True)
    monkeypatch.setenv("NOVEL_OS_NO_EMBED", "1")


def fake_llm(monkeypatch, fail=False):
    def complete(session, system, user, *, agent=None, max_tokens=None):
        if fail:
            raise RuntimeError("no model configured")
        if "## Candidates" in user:
            names = [line[2:].split(" (seen")[0] for line in user.split("## Candidates\n", 1)[1].splitlines()
                     if line.startswith("- ")]
            reply = [{"name": n, "kind": "character", "summary": f"{n}.", "first_chapter": 1,
                      "evidence_quote": "Brother Tomas waited by the gate."} for n in names]
            return json.dumps(reply), llm.Route("fake", "fake-1"), "fake-1"
        return "- Iris is brave.\n- Tomas keeps the gate.", llm.Route("fake", "fake-1"), "fake-1"

    monkeypatch.setattr(llm, "complete", complete)


def upload(client, name="book.txt", data=DOC.encode(), **fields):
    return client.post("/api/projects/import/start", files={"file": (name, data, "text/plain")}, data=fields)


def run_of(client, pid, rid):
    return client.get(f"/api/projects/{pid}/runs/{rid}").json()


def test_start_writes_chapters_proposals_and_facts_in_one_job(client, monkeypatch):
    fake_llm(monkeypatch)
    r = upload(client, title="The Abbey")
    assert r.status_code == 202, r.text
    body = r.json()
    pid = body["project"]["id"]
    assert body["project"]["title"] == "The Abbey"
    run = run_of(client, pid, body["run_id"])
    assert run["task"] == "import" and run["status"] == "done"
    assert run["output"]["chapters"] == 2
    assert run["output"]["facts"] == 4
    assert run["output"]["proposals"] >= 1
    assert run["output"]["errors"] == []
    with Session(engine()) as s:
        assert s.get(Project, pid).status == "revising"
        assert len(s.exec(select(Chapter).where(Chapter.project_id == pid)).all()) == 2
        facts = s.exec(select(Memory).where(Memory.project_id == pid, Memory.kind == "fact")).all()
        assert {m.chapter for m in facts} == {1, 2}
    assert client.get(f"/api/projects/{pid}/codex/proposals").json()


def test_a_failing_model_keeps_the_import(client, monkeypatch):
    fake_llm(monkeypatch, fail=True)
    r = upload(client)
    pid, rid = r.json()["project"]["id"], r.json()["run_id"]
    run = run_of(client, pid, rid)
    assert run["status"] == "done"
    assert run["output"]["chapters"] == 2
    assert any("Codex extraction" in e for e in run["output"]["errors"])
    assert sum("Facts for chapter" in e for e in run["output"]["errors"]) == 2


def test_bad_file_creates_nothing(client, monkeypatch):
    fake_llm(monkeypatch)
    before = len(client.get("/api/projects").json())
    r = upload(client, name="book.pdf", data=b"%PDF-1.4")
    assert r.status_code == 400
    assert len(client.get("/api/projects").json()) == before


def test_preview_still_reports_without_writing(client, monkeypatch):
    fake_llm(monkeypatch)
    before = len(client.get("/api/projects").json())
    r = client.post("/api/projects/import/preview", files={"file": ("book.txt", DOC.encode(), "text/plain")})
    assert r.status_code == 200 and len(r.json()["chapters"]) == 2
    assert len(client.get("/api/projects").json()) == before


def test_a_crashed_import_does_not_leave_the_book_importing(client, monkeypatch):
    fake_llm(monkeypatch)

    def boom(project_id, book, filename):
        raise RuntimeError("disk full")

    monkeypatch.setattr(onboard, "_write_chapters", boom)
    r = upload(client, title="Doomed")
    pid, rid = r.json()["project"]["id"], r.json()["run_id"]
    assert run_of(client, pid, rid)["status"] == "failed"
    with Session(engine()) as s:
        assert s.get(Project, pid).status == "import_failed"
        assert s.exec(select(Chapter).where(Chapter.project_id == pid)).all() == []


def test_a_cancelled_import_is_not_stuck_importing(client, monkeypatch):
    fake_llm(monkeypatch)
    from server import jobs

    def stop(project_id, book, filename):
        raise jobs.Cancelled("stopped by author")

    monkeypatch.setattr(onboard, "_write_chapters", stop)
    r = upload(client)
    pid = r.json()["project"]["id"]
    with Session(engine()) as s:
        assert s.get(Project, pid).status == "import_failed"


def test_an_interrupted_import_is_recovered_out_of_importing(client, monkeypatch):
    from server import recovery
    from server.models import Run
    from server.models.base import now

    with Session(engine()) as s:
        p = Project(title="Cut short", status="importing")
        s.add(p)
        s.commit()
        s.refresh(p)
        s.add(Run(project_id=p.id, task="import", status="running", input={}, output={}))
        s.commit()
        pid = p.id
    recovery.recover_interrupted()
    with Session(engine()) as s:
        assert s.get(Project, pid).status == "import_failed"
