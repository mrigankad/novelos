"""get_metadata survives a concurrent insert of the same project's metadata row."""

from sqlmodel import Session

from server.db import engine
from server.models import BookMetadata
from server.publish import releases


def test_get_metadata_recovers_from_unique_race(project, monkeypatch):
    pid = project["id"]
    with Session(engine()) as s:
        real_exec = s.exec
        calls = {"n": 0}

        def racing_exec(stmt, *a, **kw):
            calls["n"] += 1
            if calls["n"] == 1:  # first lookup sees nothing; another request inserts meanwhile
                with Session(engine()) as other:
                    other.add(BookMetadata(project_id=pid))
                    other.commit()

                class Empty:
                    def first(self):
                        return None
                return Empty()
            return real_exec(stmt, *a, **kw)

        monkeypatch.setattr(s, "exec", racing_exec)
        m = releases.get_metadata(s, pid)
        assert m.project_id == pid
