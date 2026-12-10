"""Continuity state machine and evidence-grounded Guardian findings."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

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
