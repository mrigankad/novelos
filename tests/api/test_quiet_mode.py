"""Quiet mode: a per-project setting; idle-triggered suggestions are recorded as such."""

from __future__ import annotations

import pytest
from sqlmodel import Session, select

from server.agents import suggest as sg
from server.db import engine
from server.models import Run
from server import llm
from server.models import Chapter

TEXT = ("Iris walked very slowly across the old wooden bridge. The river below was loud and angry. "
        "She really, truly did not want to look down at the water.")
GOOD = [{"quote": "walked very slowly", "replacement": "crept", "reason": "Stronger verb.", "kind": "tighten"}]


def fake_llm(monkeypatch, items):
    import json

    def complete(session, system, user, *, agent=None, max_tokens=None):
        return json.dumps(items), llm.Route("fake", "fake-1"), "fake-1"

    monkeypatch.setattr(llm, "complete", complete)


def add_chapter(pid):
    with Session(engine()) as s:
        s.add(Chapter(project_id=pid, number=1, title="Bridge", text=TEXT, word_count=len(TEXT.split())))
        s.commit()


@pytest.fixture(autouse=True)
def sync_jobs(monkeypatch):
    monkeypatch.setattr(sg, "SYNC", True)
    monkeypatch.setenv("NOVEL_OS_NO_EMBED", "1")


def test_quiet_mode_defaults_on_and_toggles(client, project):
    pid = project["id"]
    assert client.get(f"/api/projects/{pid}").json()["quiet_mode"] is True
    r = client.patch(f"/api/projects/{pid}", json={"quiet_mode": False})
    assert r.status_code == 200 and r.json()["quiet_mode"] is False
    assert client.get(f"/api/projects/{pid}").json()["quiet_mode"] is False
    client.patch(f"/api/projects/{pid}", json={"quiet_mode": True})
    assert client.get(f"/api/projects/{pid}").json()["quiet_mode"] is True


def test_idle_trigger_is_recorded_on_the_run(client, project, monkeypatch):
    pid = project["id"]
    add_chapter(pid)
    fake_llm(monkeypatch, GOOD)
    r = client.post(f"/api/projects/{pid}/chapters/1/suggestions", json={"trigger": "idle"})
    assert r.status_code == 202
    with Session(engine()) as s:
        run = s.get(Run, r.json()["run_id"])
        assert run.input["trigger"] == "idle"


def test_unknown_trigger_is_rejected(client, project, monkeypatch):
    pid = project["id"]
    add_chapter(pid)
    fake_llm(monkeypatch, GOOD)
    r = client.post(f"/api/projects/{pid}/chapters/1/suggestions", json={"trigger": "always"})
    assert r.status_code == 422


def test_default_trigger_is_manual(client, project, monkeypatch):
    pid = project["id"]
    add_chapter(pid)
    fake_llm(monkeypatch, GOOD)
    r = client.post(f"/api/projects/{pid}/chapters/1/suggestions", json={"focus": ""})
    with Session(engine()) as s:
        run = s.exec(select(Run).where(Run.id == r.json()["run_id"])).one()
        assert run.input["trigger"] == "manual"
