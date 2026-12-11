"""A quick-reply action runs once: a second request that raced the first finds nothing to claim."""

import pytest
from sqlmodel import Session

from server import db
from server.agents import runtime
from server.models import Message, Thread


def _message(pid: str, actions: list) -> str:
    with Session(db.engine()) as s:
        t = Thread(project_id=pid, title="room", kind="direct")
        s.add(t)
        s.commit()
        s.refresh(t)
        m = Message(thread_id=t.id, sender="system", body="Approve?", actions=actions)
        s.add(m)
        s.commit()
        return m.id


def test_two_requests_on_the_same_card_run_the_action_once(client, project):
    pid = project["id"]
    mid = _message(pid, [{"label": "Skip", "action": "dismiss"}])
    s1, s2 = Session(db.engine()), Session(db.engine())
    try:
        m1 = s1.get(Message, mid)  # both requests read the card before either acts
        m2 = s2.get(Message, mid)
        assert runtime.execute_action(s1, pid, m1, "dismiss")["note"] == "Skipped."
        with pytest.raises(ValueError):
            runtime.execute_action(s2, pid, m2, "dismiss")
    finally:
        s1.close()
        s2.close()
    with Session(db.engine()) as s:
        assert s.get(Message, mid).actions == []


def test_the_second_click_over_http_gets_a_409(client, project):
    pid = project["id"]
    mid = _message(pid, [{"label": "Skip", "action": "dismiss"}])
    with Session(db.engine()) as s:
        tid = s.get(Message, mid).thread_id
    url = f"/api/projects/{pid}/threads/{tid}/messages/{mid}/actions/dismiss"
    assert client.post(url).status_code == 200
    assert client.post(url).status_code == 409


def test_a_failed_action_puts_its_quick_replies_back(client, project):
    pid = project["id"]
    actions = [{"label": "Approve", "action": "run", "hops": 1, "task": "chat"}]
    mid = _message(pid, actions)  # no handoff target recorded, so the action fails
    with Session(db.engine()) as s:
        m = s.get(Message, mid)
        with pytest.raises(ValueError):
            runtime.execute_action(s, pid, m, "run")
    with Session(db.engine()) as s:
        assert s.get(Message, mid).actions == actions
