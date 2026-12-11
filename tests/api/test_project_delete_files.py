"""Deleting a project removes its media, audio and cover files, and only ever inside the media dir."""

from server.config import settings
from server.routers.projects import project_files_dir


def test_deleting_a_project_removes_its_media_audio_and_cover_files(client):
    pid = client.post("/api/projects", json={"title": "Doomed"}).json()["id"]
    base = settings().media_dir / pid
    (base / "audio").mkdir(parents=True)
    (base / "audio" / "chapter-001.mp3").write_bytes(b"x")
    (base / "abc123.png").write_bytes(b"y")  # a cover or media file
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    assert not base.exists()


def test_a_neighbouring_project_keeps_its_files(client):
    keep = client.post("/api/projects", json={"title": "Keep"}).json()["id"]
    gone = client.post("/api/projects", json={"title": "Gone"}).json()["id"]
    (settings().media_dir / keep).mkdir(parents=True, exist_ok=True)
    (settings().media_dir / keep / "cover.png").write_bytes(b"z")
    client.delete(f"/api/projects/{gone}")
    assert (settings().media_dir / keep / "cover.png").exists()


def test_the_delete_path_never_leaves_the_media_dir(client):
    root = settings().media_dir.resolve()
    assert project_files_dir("..") is None
    assert project_files_dir(".") is None
    assert project_files_dir("") is None
    assert project_files_dir("../../x") is None  # resolves outside the media dir: refused
    assert project_files_dir("ok-id") == (root / "ok-id").resolve()
