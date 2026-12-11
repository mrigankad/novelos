"""Studio setting: candidates per beat, saved through a typed endpoint into bible.draft_candidates."""

from sqlmodel import Session

from server.agents import runtime
from server.db import engine
from server.models import Project


def test_setting_round_trips_into_bible(client, project):
    pid = project["id"]
    r = client.put(f"/api/projects/{pid}/draft-candidates", json={"n": 3})
    assert r.status_code == 200
    assert r.json()["bible"]["draft_candidates"] == 3
    with Session(engine()) as s:
        assert runtime.candidate_count(s, pid) == 3


def test_setting_keeps_the_rest_of_the_bible(client, project):
    pid = project["id"]
    client.patch(f"/api/projects/{pid}", json={"bible": {"tone": "dry"}})
    client.put(f"/api/projects/{pid}/draft-candidates", json={"n": 1})
    bible = client.get(f"/api/projects/{pid}").json()["bible"]
    assert bible == {"tone": "dry", "draft_candidates": 1}


def test_out_of_range_values_are_rejected(client, project):
    pid = project["id"]
    for n in (0, 5, -1):
        assert client.put(f"/api/projects/{pid}/draft-candidates", json={"n": n}).status_code == 422
    assert client.put(f"/api/projects/{pid}/draft-candidates", json={"n": "x"}).status_code == 422
    with Session(engine()) as s:
        assert runtime.candidate_count(s, pid) == runtime.DEFAULT_CANDIDATES


def test_unknown_project_is_404(client):
    assert client.put("/api/projects/nope/draft-candidates", json={"n": 2}).status_code == 404


def test_candidate_count_clamps_stored_values(client, project):
    pid = project["id"]
    with Session(engine()) as s:
        p = s.get(Project, pid)
        p.bible = {"draft_candidates": 9}
        s.add(p)
        s.commit()
        assert runtime.candidate_count(s, pid) == 4
