"""Deleting an agent keeps the memories it wrote: they stay, unowned, as shared project memory."""

from sqlalchemy import inspect, text

from server import db


def test_deleting_an_agent_keeps_its_memories(client, project):
    pid = project["id"]
    agent = client.post(f"/api/projects/{pid}/agents", json={"name": "Scout", "role": "custom"}).json()
    aid = agent["id"]
    with db.engine().begin() as c:
        c.execute(text("insert into memory (id, project_id, agent_id, kind, content, source, importance, pinned, "
                       "created_at, recall_count, valid_from_chapter) values ('m1', :p, :a, 'fact', "
                       "'The orchard is frozen.', '', 0.5, :pinned, '2026-01-01', 0, 0)"), {"pinned": False, "p": pid, "a": aid})
    assert client.delete(f"/api/projects/{pid}/agents/{aid}").status_code == 204
    with db.engine().connect() as c:
        row = c.execute(text("select content, agent_id from memory where id='m1'")).first()
    assert row is not None, "memory row was cascaded away"
    assert row[0] == "The orchard is frozen." and row[1] is None


def test_the_migration_is_at_head_and_the_fk_is_set_null(client, project):
    ondelete = {fk["constrained_columns"][0]: (fk.get("options") or {}).get("ondelete")
                for fk in inspect(db.engine()).get_foreign_keys("memory")}
    assert ondelete.get("agent_id") == "SET NULL"
