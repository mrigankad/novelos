"""Continuity state machine and evidence-grounded Guardian findings."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel

from .base import created_field, fk, id_field, json_field


class EntityState(SQLModel, table=True):
    """A state change for a Codex character or item, at a chapter. Author-made rows only;
    inferred states are derived from the text at check time (services/continuity.py)."""

    id: str = id_field()
    project_id: str = fk("project")
    codex_entry_id: str = fk("codexentry")
    # active | lost | destroyed | dead | absent
    state: str = "active"
    chapter: int = Field(index=True)
    note: str = ""
    created_at: datetime = created_field()


class GuardianFinding(SQLModel, table=True):
    """A cross-chapter conflict found by the evidence pass. spans holds the verbatim
    quotes as [{"chapter": n, "quote": "..."}]; a finding without them is never stored."""

    id: str = id_field()
    project_id: str = fk("project")
    key: str = Field(index=True)
    severity: str = "warning"
    kind: str = "evidence_conflict"
    message: str = ""
    chapter_a: int = 0
    chapter_b: int = 0
    spans: list = json_field([])
    run_id: str = ""
    created_at: datetime = created_field()


class ContinuityScan(SQLModel, table=True):
    """Persisted per-chapter scan (which Codex entries a chapter names, and the state events it
    implies). Keyed by chapter, a content hash of its text, and the Codex signature it was scanned
    under. Derived data: it can always be rebuilt from the chapter and the Codex, so it is
    ephemeral in backups. Rows for a chapter are pruned when the chapter or the Codex changes."""

    __tablename__ = "continuityscan"
    __table_args__ = (UniqueConstraint("chapter_id", "content_hash", "codex_sig", name="uq_continuityscan_key"),)
    id: str = id_field()
    project_id: str = fk("project")
    chapter_id: str = fk("chapter")
    chapter_number: int = 0
    content_hash: str = Field(max_length=32)
    codex_sig: str = Field(max_length=32)
    matched: list = json_field([])
    events: list = json_field([])
    created_at: datetime = created_field()


class ContinuityCodexSnapshot(SQLModel, table=True):
    """The Codex inputs behind one signature: [[entry id, kind, names], ...]. Lets a scan made
    under an older Codex be checked against the current one by diffing the entries, so a rename
    only rescans the chapters that mention the renamed names. Ephemeral, like ContinuityScan."""

    __tablename__ = "continuitycodexsnapshot"
    __table_args__ = (UniqueConstraint("project_id", "codex_sig", name="uq_continuitycodexsnapshot_key"),)
    id: str = id_field()
    project_id: str = fk("project")
    codex_sig: str = Field(max_length=32)
    entries: list = json_field([])
    created_at: datetime = created_field()
