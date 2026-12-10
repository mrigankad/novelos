"""Restore caps: zip bombs, oversized members, runaway row counts are refused before import."""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from server.importer import backup
from server.importer.backup import RestoreError


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def _book(**extra) -> bytes:
    book = {"format_version": backup.FORMAT_VERSION, "project": {"id": "p1", "title": "T"}}
    book.update(extra)
    return json.dumps(book).encode()


def test_zip_bomb_is_rejected_without_inflating_it(client, project):
    # 200 MB of zeros compresses to ~200 KB: the classic bomb shape.
    bomb = _zip({backup.BOOK_JSON: _book(), "media/m1.png": b"\0" * (200 * 1024 * 1024)})
    assert len(bomb) < 2 * 1024 * 1024
    r = client.post("/api/projects/restore", files={"file": ("b.novelos.zip", bomb)})
    assert r.status_code == 400
    assert "too large" in r.json()["detail"].lower()


def test_member_over_limit_is_rejected(monkeypatch):
    monkeypatch.setattr(backup, "MAX_MEMBER_BYTES", 1000)
    import zipfile as zf
    data = _zip({backup.BOOK_JSON: _book(), "media/m1.png": b"x" * 5000})
    z = zf.ZipFile(io.BytesIO(data))
    with pytest.raises(RestoreError):
        backup._read_member(z, "media/m1.png", backup._Budget())


def test_total_budget_is_shared_across_members(monkeypatch):
    monkeypatch.setattr(backup, "MAX_TOTAL_BYTES", 3000)
    data = _zip({"a.bin": b"x" * 2000, "b.bin": b"y" * 2000})
    z = zipfile.ZipFile(io.BytesIO(data))
    budget = backup._Budget()
    backup._read_member(z, "a.bin", budget)
    with pytest.raises(RestoreError):
        backup._read_member(z, "b.bin", budget)


def test_declared_size_is_checked_before_reading(monkeypatch):
    monkeypatch.setattr(backup, "MAX_MEMBER_BYTES", 1000)
    data = _zip({"media/big.png": b"x" * 5000})
    z = zipfile.ZipFile(io.BytesIO(data))
    budget = backup._Budget()
    with pytest.raises(RestoreError):
        backup._read_member(z, "media/big.png", budget)
    assert budget.used == 0  # refused on the header, nothing inflated


def test_row_count_cap_rejects_before_import(client, monkeypatch):
    monkeypatch.setattr(backup, "MAX_ROWS_PER_TABLE", 2)
    rows = [{"id": str(i), "title": "c"} for i in range(3)]
    data = _zip({backup.BOOK_JSON: _book(chapters=rows)})
    r = client.post("/api/projects/restore", files={"file": ("b.novelos.zip", data)})
    assert r.status_code == 400
    assert "too many" in r.json()["detail"].lower()


def test_malformed_table_section_is_rejected(client):
    data = _zip({backup.BOOK_JSON: _book(chapters={"not": "a list"})})
    r = client.post("/api/projects/restore", files={"file": ("b.novelos.zip", data)})
    assert r.status_code == 400
