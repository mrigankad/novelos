"""Backup table classification, and restore refusing malformed or hostile files with a 400."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile

import pytest
from sqlmodel import Session, SQLModel

from server.db import engine
from server.importer import backup
from server.models.book import Media, Project
from server.publish import media as store

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def _book(**extra) -> dict:
    book = {"format_version": backup.FORMAT_VERSION, "project": {"id": "p1", "title": "T"}}
    book.update(extra)
    return book


def _file(book: dict, media: dict[str, bytes] | None = None) -> bytes:
    members = {backup.BOOK_JSON: json.dumps(book).encode()}
    for name, data in (media or {}).items():
        members[name] = data
    return _zip(members)


# ----------------------------------------------------------------- classification

def test_every_table_is_classified():
    from server import models  # noqa: F401  (registers every table)
    tables = set(SQLModel.metadata.tables)
    classified = set(backup.TABLE_CLASSES)
    assert not tables - classified, f"unclassified tables (add them to TABLE_CLASSES): {sorted(tables - classified)}"
    assert not classified - tables, f"classified tables that no longer exist: {sorted(classified - tables)}"


def test_classes_agree_with_restore_order():
    in_order = {m.__table__.name for _k, m, _o in backup.TABLES}
    project_or_instance = {t for t, c in backup.TABLE_CLASSES.items() if c in (backup.PROJECT, backup.INSTANCE)}
    assert in_order - {"project"} == project_or_instance - {"project"}
    assert not {t for t, c in backup.TABLE_CLASSES.items() if c == backup.EPHEMERAL} & in_order
    assert set(backup.TABLE_CLASSES.values()) <= {backup.PROJECT, backup.INSTANCE, backup.EPHEMERAL}


def test_only_derived_tables_are_ephemeral():
    """Runs, rendered audio files and continuity scan caches are rebuilt, so they are never exported."""
    assert {t for t, c in backup.TABLE_CLASSES.items() if c == backup.EPHEMERAL} == {
        "run", "continuityscan", "continuitycodexsnapshot"}


def test_restore_order_puts_parents_first():
    seen: set[str] = {"project"}
    for _key, model, _owner in backup.TABLES:
        name = model.__table__.name
        for col in model.__table__.columns:
            for fk in col.foreign_keys:
                target = fk.column.table.name
                if target in backup.TABLE_CLASSES and backup.TABLE_CLASSES[target] != backup.EPHEMERAL:
                    assert target in seen, f"{name}.{col.name} points at {target}, which is restored later"
        seen.add(name)


# ----------------------------------------------------------------- hostile input

def test_format_version_is_checked(client):
    book = _book()
    book["format_version"] = 99
    r = client.post("/api/projects/restore", files={"file": ("b.zip", _file(book))})
    assert r.status_code == 400


@pytest.mark.parametrize("project", [None, "x", ["p"], {"title": "no id"}, {"id": ["list"]}, {"id": ""}])
def test_missing_or_bad_project_section_is_a_400(client, project):
    book = _book()
    book["project"] = project
    r = client.post("/api/projects/restore", files={"file": ("b.zip", _file(book))})
    assert r.status_code == 400, r.text


def test_missing_project_key_is_a_400(client):
    book = {"format_version": backup.FORMAT_VERSION}
    r = client.post("/api/projects/restore", files={"file": ("b.zip", _file(book))})
    assert r.status_code == 400


@pytest.mark.parametrize("rows", [["not a dict"], [{"id": ["x"]}], [{"id": "a"}, {"id": "a"}]])
def test_bad_rows_are_a_400(client, rows):
    r = client.post("/api/projects/restore", files={"file": ("b.zip", _file(_book(chapters=rows)))})
    assert r.status_code == 400, r.text


def test_wrong_column_type_is_a_400_and_writes_nothing(client):
    before = len(client.get("/api/projects").json())
    book = _book(chapters=[{"id": "c1", "project_id": "p1", "number": "not-a-number"}])
    r = client.post("/api/projects/restore", files={"file": ("b.zip", _file(book))})
    assert r.status_code == 400
    assert len(client.get("/api/projects").json()) == before


def _media_book(sha: str, ctype: str = "image/png") -> dict:
    return _book(media=[{"id": "m1", "project_id": "p1", "sha256": sha, "content_type": ctype, "size": 3,
                         "filename": "x.png"}])


@pytest.mark.parametrize("sha", ["../../../evil", "A" * 64, "f" * 63, "f" * 65, "g" * 64, ""])
def test_media_sha_must_be_64_lowercase_hex(client, sha):
    data = _file(_media_book(sha), {"media/m1.png": b"abc"})
    r = client.post("/api/projects/restore", files={"file": ("b.zip", data)})
    assert r.status_code == 400, r.text


def test_media_bytes_must_match_recorded_sha(client):
    sha = hashlib.sha256(b"something else").hexdigest()
    data = _file(_media_book(sha), {"media/m1.png": b"abc"})
    r = client.post("/api/projects/restore", files={"file": ("b.zip", data)})
    assert r.status_code == 400
    assert "sha256" in r.json()["detail"]


def test_failed_restore_leaves_no_media_files_behind(client):
    media_root = store.settings().media_dir
    before = {p for p in media_root.rglob("*") if p.is_file()}
    sha = hashlib.sha256(PNG).hexdigest()
    book = _book(media=[{"id": "m1", "project_id": "p1", "sha256": sha, "content_type": "image/png", "size": len(PNG),
                         "filename": "p.png"}],
                 chapters=[{"id": "c1", "project_id": "p1", "number": "bad"}])  # fails after the media is staged
    r = client.post("/api/projects/restore", files={"file": ("b.zip", _file(book, {"media/m1.png": PNG}))})
    assert r.status_code == 400
    after = {p for p in media_root.rglob("*") if p.is_file()}
    assert after == before
    assert not [p for p in media_root.iterdir() if p.name.startswith(".restore-")]


def test_restore_writes_media_to_its_hash_path(client):
    sha = hashlib.sha256(PNG).hexdigest()
    book = _book(media=[{"id": "m1", "project_id": "p1", "sha256": sha, "content_type": "image/png",
                         "size": len(PNG), "filename": "p.png"}])
    r = client.post("/api/projects/restore", files={"file": ("b.zip", _file(book, {"media/m1.png": PNG}))})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    with Session(engine()) as s:
        m = s.exec(__import__("sqlmodel").select(Media).where(Media.project_id == pid)).one()
        assert store.file_path(m).read_bytes() == PNG
        assert store.file_path(m).parent == store.settings().media_dir / pid


# ----------------------------------------------------------------- legacy format 1

def test_format_1_file_still_restores(client):
    book = {"format_version": 1, "project": {"id": "old", "title": "Old Book", "bible": {}, "status": "drafting"},
            "chapters": [{"id": "c1", "project_id": "old", "number": 1, "title": "One", "text": "Hi.",
                          "doc": {}, "beats": []}],
            "agents": [{"id": "a1", "project_id": "old", "role": "scribe", "name": "S"}],
            "versions": [{"id": "v1", "chapter_id": "c1", "kind": "snapshot", "text": "Hi.",
                          "produced_by": "agent:a1"}]}
    r = client.post("/api/projects/restore", files={"file": ("old.novelos.zip", _file(book))})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert r.json()["title"] == "Old Book"
    with Session(engine()) as s:
        from sqlmodel import select

        from server.models.agents import Agent
        from server.models.book import Chapter, ChapterVersion
        ch = s.exec(select(Chapter).where(Chapter.project_id == pid)).one()
        v = s.exec(select(ChapterVersion).where(ChapterVersion.chapter_id == ch.id)).one()
        a = s.exec(select(Agent).where(Agent.project_id == pid)).one()
        assert v.produced_by == f"agent:{a.id}" and a.id != "a1"
        assert s.get(Project, pid).quiet_mode is True  # missing columns take their defaults


# ----------------------------------------------------------------- audio

def test_audio_track_without_file_is_skipped(client):
    book = _book(audio_tracks=[{"id": "t1", "project_id": "p1", "chapter": 1, "provider": "x", "voice": "y",
                                "duration_s": 1.0, "size": 3, "path": "", "text_sha": "s"}])
    r = client.post("/api/projects/restore", files={"file": ("b.zip", _file(book))})
    assert r.status_code == 201, r.text
    with Session(engine()) as s:
        from sqlmodel import select

        from server.models.audio_extra import AudioTrack
        assert s.exec(select(AudioTrack).where(AudioTrack.project_id == r.json()["id"])).all() == []


def test_audio_file_is_restored_under_the_new_track_id(client):
    book = _book(audio_tracks=[{"id": "t1", "project_id": "p1", "chapter": 1, "provider": "x", "voice": "y",
                                "duration_s": 1.0, "size": 3, "path": "/home/someone/secret/t1.mp3",
                                "text_sha": "s"}])
    data = _file(book, {"audio/t1.mp3": b"ID3audio"})
    r = client.post("/api/projects/restore", files={"file": ("b.zip", data)})
    assert r.status_code == 201, r.text
    with Session(engine()) as s:
        from sqlmodel import select

        from server.models.audio_extra import AudioTrack
        t = s.exec(select(AudioTrack).where(AudioTrack.project_id == r.json()["id"])).one()
        assert "secret" not in t.path and t.id != "t1"
        assert open(t.path, "rb").read() == b"ID3audio"


def test_export_never_includes_local_audio_paths(client):
    from server.models.audio_extra import AudioTrack
    with Session(engine()) as s:
        p = Project(title="Audio")
        s.add(p)
        s.commit()
        pid = p.id
        track_file = store.project_dir(pid) / "audio" / "a.mp3"
        track_file.parent.mkdir(parents=True, exist_ok=True)
        track_file.write_bytes(b"ID3")
        s.add(AudioTrack(project_id=pid, chapter=1, path=str(track_file), text_sha="x"))
        s.commit()
        data = backup.build_backup(s, pid)
    raw = zipfile.ZipFile(io.BytesIO(data)).read(backup.BOOK_JSON).decode()
    assert str(track_file) not in raw and "audio/" not in raw.replace('"audio_tracks"', "")
    assert any(n.startswith("audio/") for n in zipfile.ZipFile(io.BytesIO(data)).namelist())
