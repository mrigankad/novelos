"""Persisted continuity scan cache: a restart or a Codex rename rescans only what changed."""

import pytest
from sqlmodel import Session, select

from server import db
from server.models import ContinuityCodexSnapshot, ContinuityScan
from server.services import continuity as cont

CHAR = {"kind": "character", "name": "Old Harlan", "role": "supporting"}
ITEM = {"kind": "item", "name": "brass compass", "role": ""}
TEXTS = [
    "The orchard was quiet. Old Harlan walked the rows with a lantern.",
    "Rain fell on the roof all night. Nobody spoke at breakfast.",
    "Old Harlan died in the frost before dawn. The brass compass was lost.",
]


@pytest.fixture(autouse=True)
def _empty_memo():
    cont._SCAN_CACHE.clear()
    yield
    cont._SCAN_CACHE.clear()


@pytest.fixture
def book(client, project):
    pid = project["id"]
    entry_ids = {}
    for c in (CHAR, ITEM):
        entry_ids[c["name"]] = client.post(f"/api/projects/{pid}/codex", json=c).json()["id"]
    for i, text in enumerate(TEXTS, 1):
        client.post(f"/api/projects/{pid}/chapters", json={"title": f"Chapter {i}", "text": text})
    return pid, entry_ids


def _count_scans(monkeypatch):
    calls = []
    real = cont._scan_one

    def counting(*args, **kwargs):
        calls.append(args[1])  # chapter number
        return real(*args, **kwargs)

    monkeypatch.setattr(cont, "_scan_one", counting)
    return calls


def _findings(pid):
    with Session(db.engine()) as s:
        return cont.continuity_findings(s, pid)


def _records(pid, *, persisted):
    """Per-chapter scans, through the saved scans (persisted=True) or from scratch with no store.
    The memo is emptied first in both cases, so only the saved scans can help the first."""
    cont._SCAN_CACHE.clear()
    with Session(db.engine()) as s:
        entries = s.exec(select(cont.CodexEntry).where(cont.CodexEntry.project_id == pid)).all()
        chapters = s.exec(select(cont.Chapter).where(cont.Chapter.project_id == pid)
                          .order_by(cont.Chapter.number)).all()
        return cont._scan_chapters(entries, chapters, store=(s, pid) if persisted else None)


def _persisted(pid):
    with Session(db.engine()) as s:
        scan = [(r.chapter_number, r.codex_sig) for r in s.exec(
            select(ContinuityScan).where(ContinuityScan.project_id == pid))]
        snaps = s.exec(select(ContinuityCodexSnapshot).where(ContinuityCodexSnapshot.project_id == pid)).all()
    return scan, snaps


def test_scans_are_saved_and_a_restart_rescans_nothing(client, book, monkeypatch):
    pid, _ids = book
    first = _findings(pid)
    scan, snaps = _persisted(pid)
    assert len(scan) == len(TEXTS) and len(snaps) == 1
    assert len({sig for _n, sig in scan}) == 1

    cont._SCAN_CACHE.clear()  # what a restart does
    calls = _count_scans(monkeypatch)
    again = _findings(pid)
    assert calls == []
    assert again == first


def test_only_an_edited_chapter_rescans_after_a_restart(client, book, monkeypatch):
    pid, _ids = book
    _findings(pid)
    client.patch(f"/api/projects/{pid}/chapters/2", json={
        "text": "Rain fell on the roof all night. The brass compass was found under the stairs."})
    cont._SCAN_CACHE.clear()
    calls = _count_scans(monkeypatch)
    got = _records(pid, persisted=True)
    assert calls == [2]
    assert got == _records(pid, persisted=False)


def test_codex_rename_rescans_only_chapters_that_name_it(client, book, monkeypatch):
    pid, ids = book
    _findings(pid)
    # "Old Harlan" appears in chapters 1 and 3. Chapter 2 names nothing and must be reused.
    client.patch(f"/api/projects/{pid}/codex/{ids['Old Harlan']}", json={"name": "Elder Harlan"})
    cont._SCAN_CACHE.clear()
    calls = _count_scans(monkeypatch)
    got = _records(pid, persisted=True)
    assert sorted(calls) == [1, 3]
    assert got == _records(pid, persisted=False)
    _scan, snaps = _persisted(pid)
    assert len(snaps) == 1  # older Codex snapshots are pruned


def test_reuse_is_only_for_an_unchanged_chapter_number(client, book, monkeypatch):
    pid, _ids = book
    _findings(pid)
    with Session(db.engine()) as s:
        chapters = s.exec(select(cont.Chapter).where(cont.Chapter.project_id == pid)).all()
        ch2 = next(c for c in chapters if c.number == 2)
        ch2.number = 9  # same text, different number: its events would carry the wrong chapter
        s.add(ch2)
        s.commit()
    calls = _count_scans(monkeypatch)
    got = _records(pid, persisted=True)
    assert 9 in calls
    assert got == _records(pid, persisted=False)
