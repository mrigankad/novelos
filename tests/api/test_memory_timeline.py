"""Bi-temporal memory: retcons close facts instead of deleting them, and recall can cut at a chapter."""

from __future__ import annotations

import pytest
from sqlmodel import Session

from server.agents import context as ctx
from server.agents import memory as mem
from server.agents import runtime
from server.db import engine


@pytest.fixture(autouse=True)
def no_embed(monkeypatch):
    monkeypatch.setenv("NOVEL_OS_NO_EMBED", "1")


def eye_timeline(pid):
    """Synthetic book: Iris's eye colour is retconned twice. Returns the memory ids."""
    with Session(engine()) as s:
        grey = mem.remember(s, pid, "fact", "Iris has grey eyes.", chapter=1, importance=0.6)
        mem.remember(s, pid, "fact", "The orchard gate is painted green.", chapter=2, importance=0.6)
        hazel = mem.supersede(s, pid, grey.id, "Iris has hazel eyes.", at_chapter=3)
        brown = mem.supersede(s, pid, hazel.id, "Iris has brown eyes.", at_chapter=5)
        return {"grey": grey.id, "hazel": hazel.id, "brown": brown.id}


EXPECTED_EYES = {1: "grey", 2: "grey", 3: "hazel", 4: "hazel", 5: "brown", 6: "brown"}


def test_recall_at_each_chapter_cut_sees_only_facts_valid_then(client, project):
    pid = project["id"]
    ids = eye_timeline(pid)
    with Session(engine()) as s:
        for cut, colour in EXPECTED_EYES.items():
            got = mem.recall(s, pid, "What colour are Iris's eyes?", as_of=cut, k=10, touch=False)
            eyes = [m for m in got if "eyes" in m.content]
            assert len(eyes) == 1, (cut, [m.content for m in eyes])
            assert eyes[0].id == ids[colour], cut
            assert colour in eyes[0].content
            # the unrelated fact is valid from chapter 2 onwards only
            gate = [m for m in got if "gate" in m.content]
            assert bool(gate) == (cut >= 2), cut
        # before anything was written, nothing about Iris is valid
        assert not [m for m in mem.recall(s, pid, "Iris eyes", as_of=0, k=10, touch=False) if "eyes" in m.content]
        # the present (no cut) shows only the current colour
        now_eyes = [m.content for m in mem.recall(s, pid, "Iris eyes", k=10, touch=False) if "eyes" in m.content]
        assert now_eyes == ["Iris has brown eyes."]


def test_retcon_closes_the_old_fact_and_keeps_it(client, project):
    pid = project["id"]
    ids = eye_timeline(pid)
    with Session(engine()) as s:
        grey = s.get(mem.Memory, ids["grey"])
        hazel = s.get(mem.Memory, ids["hazel"])
        assert grey.valid_from_chapter == 1 and grey.valid_to_chapter == 3 and grey.superseded_by == ids["hazel"]
        assert hazel.valid_from_chapter == 3 and hazel.valid_to_chapter == 5
        assert grey.created_at is not None and grey.created_at <= hazel.created_at
    # the API lists current facts by default and superseded history on request
    current = client.get(f"/api/projects/{pid}/memory", params={"q": "eyes"}).json()
    assert [m["content"] for m in current] == ["Iris has brown eyes."]
    history = client.get(f"/api/projects/{pid}/memory", params={"state": "superseded"}).json()
    assert {m["id"] for m in history} == {ids["grey"], ids["hazel"]}
    grey_row = next(m for m in history if m["id"] == ids["grey"])
    assert grey_row["valid_to_chapter"] == 3 and grey_row["superseded_by"] == ids["hazel"]
    assert client.get(f"/api/projects/{pid}/memory", params={"state": "all"}).json().__len__() == 4
    assert client.get(f"/api/projects/{pid}/memory", params={"state": "nope"}).status_code == 422


def test_superseding_rules_are_enforced(client, project):
    pid = project["id"]
    ids = eye_timeline(pid)
    with Session(engine()) as s:
        with pytest.raises(ValueError):
            mem.supersede(s, pid, ids["grey"], "Again.", at_chapter=4)  # already closed
        with pytest.raises(ValueError):
            mem.supersede(s, pid, ids["brown"], "Too early.", at_chapter=2)  # before it starts
    r = client.post(f"/api/projects/{pid}/memory/{ids['brown']}/supersede",
                    json={"content": "Iris has black eyes.", "chapter": 7})
    assert r.status_code == 201 and r.json()["valid_from_chapter"] == 7
    r = client.post(f"/api/projects/{pid}/memory/{ids['grey']}/supersede",
                    json={"content": "x", "chapter": 9})
    assert r.status_code == 409
    assert client.post(f"/api/projects/{pid}/memory/{ids['brown']}/supersede",
                       json={"content": "  ", "chapter": 8}).status_code == 422


def test_recall_endpoint_takes_a_cut(client, project):
    pid = project["id"]
    eye_timeline(pid)
    rows = client.post(f"/api/projects/{pid}/memory/recall",
                       json={"query": "Iris eyes", "as_of": 4, "k": 5}).json()
    assert [m["content"] for m in rows if "eyes" in m["content"]] == ["Iris has hazel eyes."]


def test_agent_context_uses_the_chapter_being_written(client, project):
    pid = project["id"]
    eye_timeline(pid)
    with Session(engine()) as s:
        agent = runtime.ensure_cast(s, pid)[1]  # Scribe
        for chapter, colour in ((3, "hazel"), (5, "brown")):
            pack = ctx.build(s, pid, agent, "draft", chapter, "Describe Iris's eyes.")
            eyes = [m.content for m in pack.memories if "eyes" in m.content]
            assert eyes == [f"Iris has {colour} eyes."], chapter
        # author rulings bind only the current version of a decision
        rule = mem.remember(s, pid, "decision", "Iris keeps her eyes closed in the photograph.", chapter=1)
        mem.supersede(s, pid, rule.id, "Iris opens her eyes in the photograph.", at_chapter=2)
        rulings = [m.content for m in ctx.author_rulings(s, pid, agent.id)]
        assert "Iris opens her eyes in the photograph." in rulings  # the current ruling binds
        assert "Iris keeps her eyes closed in the photograph." not in rulings  # the retconned one does not
