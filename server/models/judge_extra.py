"""Calibration: what the pairwise judge predicted for each proposed version, and what the author did."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel

from .base import created_field, fk, id_field


class VersionDecision(SQLModel, table=True):
    """One row per agent proposal (ask mode). judge_prefers is what the pairwise judge said at
    proposal time: "proposed" (the revision reads better), "current" (keep the chapter as it is),
    or "" when the judge gave no usable answer. decision is "accept" or "reject" once the author
    has answered, and "" while the proposal is still open."""

    id: str = id_field()
    project_id: str = fk("project")
    version_id: str = Field(foreign_key="chapterversion.id", index=True, unique=True, ondelete="CASCADE")
    chapter: int = Field(default=0, index=True)
    agent_id: str = ""
    judge_prefers: str = ""
    decision: str = Field(default="", index=True)
    created_at: datetime = created_field()
    decided_at: Optional[datetime] = None
