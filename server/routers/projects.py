"""Projects (books) and the live event stream. Pattern for every other router."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, func, select

from .. import events
from ..config import settings
from ..db import get_session
from ..models import Chapter, CoverDesign, Project
from ..models.base import now

router = APIRouter(tags=["projects"])


class ProjectIn(BaseModel):
    title: str
    author: str = ""
    genre: str = ""
    premise: str = ""
    target_words: int = 90_000


class ProjectPatch(BaseModel):
    title: Optional[str] = None
    author: Optional[str] = None
    genre: Optional[str] = None
    premise: Optional[str] = None
    bible: Optional[dict] = None
    target_words: Optional[int] = None
    status: Optional[str] = None
    quiet_mode: Optional[bool] = None


class ProjectOut(BaseModel):
    id: str
    title: str
    author: str
    genre: str
    premise: str
    bible: dict
    status: str
    target_words: int
    quiet_mode: bool = True
    word_count: int = 0
    chapter_count: int = 0
    # Selected cover design (or the newest), for Library thumbnails.
    cover: Optional[dict] = None
    updated_at: str


def get_project(session: Session, project_id: str) -> Project:
    p = session.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    return p


def _covers(session: Session, ids: list[str]) -> dict[str, dict]:
    """One query for every book's cover: the selected design, else the newest."""
    if not ids:
        return {}
    rows = session.exec(select(CoverDesign).where(CoverDesign.project_id.in_(ids))
                        .order_by(CoverDesign.selected.desc(), CoverDesign.created_at.desc())).all()
    out: dict[str, dict] = {}
    for c in rows:
        out.setdefault(c.project_id, {
            "media_id": c.front_media_id,
            "background": (c.colors or {}).get("background") or "",
            "text": (c.colors or {}).get("text") or "",
        })
    return out


def _totals(session: Session, ids: list[str]) -> dict[str, tuple[int, int]]:
    """One query for every book's (word_count, chapter_count)."""
    if not ids:
        return {}
    rows = session.exec(
        select(Chapter.project_id, func.coalesce(func.sum(Chapter.word_count), 0), func.count(Chapter.id))
        .where(Chapter.project_id.in_(ids)).group_by(Chapter.project_id)
    ).all()
    return {pid: (int(words), int(count)) for pid, words, count in rows}


def _out(session: Session, p: Project, cover: Optional[dict] = None,
         totals: Optional[tuple[int, int]] = None) -> ProjectOut:
    if totals is None:
        words, count = session.exec(
            select(func.coalesce(func.sum(Chapter.word_count), 0), func.count(Chapter.id))
            .where(Chapter.project_id == p.id)
        ).one()
        totals = (int(words), int(count))
    words, count = totals
    return ProjectOut(**p.model_dump(exclude={"created_at", "updated_at"}),
                      word_count=int(words), chapter_count=int(count), cover=cover,
                      updated_at=p.updated_at.isoformat())


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(session: Session = Depends(get_session)):
    rows = session.exec(select(Project).order_by(Project.updated_at.desc())).all()
    covers = _covers(session, [p.id for p in rows])
    totals = _totals(session, [p.id for p in rows])
    return [_out(session, p, covers.get(p.id), totals.get(p.id, (0, 0))) for p in rows]


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectIn, session: Session = Depends(get_session)):
    p = Project(**body.model_dump())
    session.add(p)
    session.commit()
    session.refresh(p)
    return _out(session, p)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def read_project(project_id: str, session: Session = Depends(get_session)):
    return _out(session, get_project(session, project_id))


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: str, body: ProjectPatch, session: Session = Depends(get_session)):
    p = get_project(session, project_id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    p.updated_at = now()
    session.add(p)
    session.commit()
    session.refresh(p)
    events.publish(project_id, "project.updated", {"id": project_id})
    return _out(session, p)


class DraftCandidatesIn(BaseModel):
    n: int = Field(ge=1, le=4)


@router.put("/projects/{project_id}/draft-candidates", response_model=ProjectOut)
def set_draft_candidates(project_id: str, body: DraftCandidatesIn, session: Session = Depends(get_session)):
    """Candidates per beat for best-of-N drafting (1 = no rerank, up to 4). Stored in bible."""
    p = get_project(session, project_id)
    p.bible = {**(p.bible or {}), "draft_candidates": body.n}
    p.updated_at = now()
    session.add(p)
    session.commit()
    session.refresh(p)
    events.publish(project_id, "project.updated", {"id": project_id})
    return _out(session, p)


def project_files_dir(project_id: str) -> Optional[Path]:
    """The directory holding a project's media, covers and audio (<media_dir>/<project>/, with
    audio under audio/). None unless it resolves to a folder strictly inside the media dir, which
    itself sits inside the data dir: a crafted id can never point the delete elsewhere."""
    cfg = settings()
    data_root = cfg.data_dir.resolve()
    media_root = cfg.media_dir.resolve()
    if not project_id or project_id in (".", ".."):
        return None
    target = (media_root / project_id).resolve()
    if target == media_root or media_root not in target.parents or data_root not in target.parents:
        return None
    return target


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str, session: Session = Depends(get_session)):
    project = get_project(session, project_id)
    session.delete(project)
    session.commit()
    # Rows are gone; now the files. A failure here leaves orphan files, never a broken book.
    target = project_files_dir(project_id)
    if target is not None and target.exists():
        shutil.rmtree(target, ignore_errors=True)


@router.get("/projects/{project_id}/events")
async def project_events(project_id: str):
    """Server-Sent Events: run.updated, chapter.updated, message.created, memory.created..."""
    return StreamingResponse(events.stream(project_id), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
