"""Agent writes never destroy prose: the text is kept first, and a chapter the author edited mid-run
is not overwritten; the agent's output is proposed instead."""

import pytest
from sqlmodel import Session, select

from server import llm
from server.agents import runtime
from server.db import engine
from server.models import Chapter, ChapterVersion, Message

REVISED = "[REVISED_CHAPTER]\nAgent prose.\n[/REVISED_CHAPTER]\n[EDITOR_STATE_UPDATE]\nImprovements_Made:\n  - tighter\n[/EDITOR_STATE_UPDATE]"
DRAFT = "Iris walked the orchard at dawn.\n\n[SCRIBE_STATE_UPDATE]\nCharacters_Present:\n  - Iris\n[/SCRIBE_STATE_UPDATE]"


@pytest.fixture(autouse=True)
def sync_jobs(monkeypatch):
    monkeypatch.setattr(runtime, "SYNC", True)
    monkeypatch.setenv("NOVEL_OS_NO_EMBED", "1")


def fake(monkeypatch, reply):
    def complete(session, system, user, *, agent=None, max_tokens=None):
        text = reply(agent)
        return text, llm.Route("fake", "fake-1"), "fake-1"

    def complete_streaming(session, system, user, *, on_text, agent=None, max_tokens=None):
        text, route, model = complete(session, system, user, agent=agent, max_tokens=max_tokens)
        on_text(text)
        return text, route, model

    monkeypatch.setattr(llm, "complete", complete)
    monkeypatch.setattr(llm, "complete_streaming", complete_streaming)


def add_chapter(pid, text):
    with Session(engine()) as s:
        ch = Chapter(project_id=pid, number=1, title="One", text=text, status="drafted")
        s.add(ch)
        s.commit()
        return ch.id


def author_edits(chid, text):
    """What the author's own save looks like, made while an agent run is in flight."""
    with Session(engine()) as s:
        ch = s.get(Chapter, chid)
        ch.text = text
        s.add(ch)
        s.commit()


def versions(chid):
    with Session(engine()) as s:
        return s.exec(select(ChapterVersion).where(ChapterVersion.chapter_id == chid)
                      .order_by(ChapterVersion.created_at)).all()


def test_an_agent_overwrite_keeps_the_previous_text_as_a_snapshot(client, project, monkeypatch):
    pid = project["id"]
    chid = add_chapter(pid, "Author prose.")
    cast = client.get(f"/api/projects/{pid}/agents").json()
    editor = next(a for a in cast if a["role"] == "editor")
    client.patch(f"/api/projects/{pid}/agents/{editor['id']}", json={"autonomy": "autopilot"})
    fake(monkeypatch, lambda agent: REVISED if agent.role == "editor" else "[CONTINUITY_REPORT]\nStatus: PASS\n[/CONTINUITY_REPORT]")
    client.post(f"/api/projects/{pid}/chapters/1/tasks/edit")
    with Session(engine()) as s:
        assert s.get(Chapter, chid).text == "Agent prose."
    snaps = [v for v in versions(chid) if v.note == "Before agent change"]
    assert len(snaps) == 1 and snaps[0].kind == "snapshot" and snaps[0].text == "Author prose."


def test_no_duplicate_snapshot_when_the_latest_version_already_holds_the_text(client, project, monkeypatch):
    pid = project["id"]
    chid = add_chapter(pid, "Author prose.")
    with Session(engine()) as s:
        s.add(ChapterVersion(chapter_id=chid, kind="snapshot", text="Author prose.", word_count=2, note="manual"))
        s.commit()
    cast = client.get(f"/api/projects/{pid}/agents").json()
    editor = next(a for a in cast if a["role"] == "editor")
    client.patch(f"/api/projects/{pid}/agents/{editor['id']}", json={"autonomy": "autopilot"})
    fake(monkeypatch, lambda agent: REVISED)
    client.post(f"/api/projects/{pid}/chapters/1/tasks/edit")
    assert [v for v in versions(chid) if v.note == "Before agent change"] == []


def test_a_draft_does_not_overwrite_an_edit_made_during_the_run(client, project, monkeypatch):
    pid = project["id"]
    chid = add_chapter(pid, "Old text.")

    def reply(agent):
        if agent.role == "scribe":
            author_edits(chid, "Author edit made mid-run.")  # the author saves while the Scribe writes
            return DRAFT
        return "[SCRIBE_STATE_UPDATE]\n[/SCRIBE_STATE_UPDATE]"

    fake(monkeypatch, reply)
    client.post(f"/api/projects/{pid}/chapters/1/tasks/draft")
    with Session(engine()) as s:
        assert s.get(Chapter, chid).text == "Author edit made mid-run."
    vs = versions(chid)
    draft = [v for v in vs if v.kind == "draft"]
    assert len(draft) == 1 and draft[0].note.startswith("Proposed, not applied")
    assert "Iris walked" in draft[0].text
    assert [v for v in vs if v.note == "Before agent change"] == []  # nothing was overwritten, so nothing to keep
    tid = client.get(f"/api/projects/{pid}/chapters/1/thread").json()["id"]
    props = [m for m in client.get(f"/api/projects/{pid}/threads/{tid}/messages").json() if m["intent"] == "proposal"]
    assert props and props[-1]["actions"][0]["version_id"] == draft[0].id
    # the author can still accept the proposal, which keeps the author's text in history
    client.post(f"/api/projects/{pid}/threads/{tid}/messages/{props[-1]['id']}/actions/accept")
    with Session(engine()) as s:
        assert "Iris walked" in s.get(Chapter, chid).text
    assert any(v.note == "Before agent change" and v.text == "Author edit made mid-run." for v in versions(chid))


def test_an_autopilot_edit_made_stale_by_the_author_is_proposed_not_applied(client, project, monkeypatch):
    pid = project["id"]
    chid = add_chapter(pid, "Old text.")
    cast = client.get(f"/api/projects/{pid}/agents").json()
    editor = next(a for a in cast if a["role"] == "editor")
    client.patch(f"/api/projects/{pid}/agents/{editor['id']}", json={"autonomy": "autopilot"})

    def reply(agent):
        if agent.role == "editor":
            author_edits(chid, "Author edit made mid-run.")
            return REVISED
        return "[CONTINUITY_REPORT]\nStatus: PASS\n[/CONTINUITY_REPORT]"

    fake(monkeypatch, reply)
    client.post(f"/api/projects/{pid}/chapters/1/tasks/edit")
    with Session(engine()) as s:
        assert s.get(Chapter, chid).text == "Author edit made mid-run."
        msgs = s.exec(select(Message).where(Message.intent == "proposal")).all()
    assert msgs and "did not overwrite" in msgs[-1].body
    assert any(v.note.startswith("Proposed, not applied") and v.text == "Agent prose." for v in versions(chid))


def test_the_conditional_write_is_the_guard(client, project):
    """A direct unit check on _set_text: the write only lands while the chapter still holds `expected`."""
    pid = project["id"]
    chid = add_chapter(pid, "Start.")
    with Session(engine()) as s:
        ch = s.get(Chapter, chid)
        assert runtime._set_text(s, ch, "Agent.", expected="Start.") is True
    with Session(engine()) as s:
        ch = s.get(Chapter, chid)
        assert runtime._set_text(s, ch, "Late agent.", expected="Start.") is False
        assert s.get(Chapter, chid).text == "Agent."
