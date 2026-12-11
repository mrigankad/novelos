"""First-use seeding is idempotent: the release rows and the agent cast are created once."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from server import db
from server.agents import runtime
from server.models import Agent, Release
from server.publish import releases


def test_release_rows_are_unique_per_project_and_store(client, project):
    with Session(db.engine()) as s:
        rows = releases.ensure_seeded(s, project["id"])
        assert len(rows) == len(releases.STORES)
        s.add(Release(project_id=project["id"], store=releases.STORES[0], checklist={}))
        with pytest.raises(IntegrityError):
            s.commit()


def test_seeding_releases_twice_creates_no_duplicates(client, project):
    with Session(db.engine()) as s:
        first = releases.ensure_seeded(s, project["id"])
    with Session(db.engine()) as s:
        again = releases.ensure_seeded(s, project["id"])
        assert len(again) == len(first) == len(releases.STORES)
        assert len(s.exec(select(Release).where(Release.project_id == project["id"])).all()) == len(releases.STORES)


def test_a_lost_release_race_returns_the_rows_the_winner_wrote(client, project, monkeypatch):
    pid = project["id"]
    with Session(db.engine()) as winner:
        releases.ensure_seeded(winner, pid)  # the other request has already seeded everything
    with Session(db.engine()) as s:
        # this request's first read saw nothing, as if it raced the winner
        real = releases._release_rows
        calls = {"n": 0}

        def stale_first(session, project_id):
            calls["n"] += 1
            return {} if calls["n"] == 1 else real(session, project_id)

        monkeypatch.setattr(releases, "_release_rows", stale_first)
        rows = releases.ensure_seeded(s, pid)
    assert len(rows) == len(releases.STORES)


def test_concurrent_cast_seeding_creates_one_cast(client, project):
    pid = project["id"]

    def seed(_):
        with Session(db.engine()) as s:
            return len(runtime.ensure_cast(s, pid))

    with Session(db.engine()) as s:
        assert s.exec(select(Agent).where(Agent.project_id == pid)).all() == []  # a new book has no cast yet
    with ThreadPoolExecutor(max_workers=6) as pool:
        sizes = list(pool.map(seed, range(6)))
    assert set(sizes) == {len(runtime.DEFAULT_CAST)}
    with Session(db.engine()) as s:
        agents = s.exec(select(Agent).where(Agent.project_id == pid)).all()
    assert len(agents) == len(runtime.DEFAULT_CAST)
