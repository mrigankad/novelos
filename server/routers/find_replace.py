"""Find and replace across the manuscript: preview, replace the ticked matches, undo."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from .. import events
from ..db import get_session
from ..services import find_replace as fr
from .projects import get_project

router = APIRouter(tags=["find and replace"])
P = "/projects/{project_id}"


class FindIn(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    replacement: str = Field(default="", max_length=500)
    match_case: bool = False
    whole_word: bool = True
    keep_capitals: bool = True

    def options(self) -> fr.Options:
        return fr.Options(self.query, self.replacement, self.match_case, self.whole_word, self.keep_capitals)


class MatchOut(BaseModel):
    start: int
    before: str
    found: str
    replacement: str
    after: str


class ChapterMatches(BaseModel):
    id: str
    number: int
    title: str
    digest: str
    matches: list[MatchOut]


class FindOut(BaseModel):
    total: int
    truncated: bool
    chapters: list[ChapterMatches]


class Pick(BaseModel):
    id: str
    digest: str
    starts: list[int] = Field(min_length=1)


class ReplaceIn(FindIn):
    chapters: list[Pick] = Field(min_length=1)


class Change(BaseModel):
    chapter_id: str
    number: int
    version_id: str
    digest: str


class ReplaceOut(BaseModel):
    replaced: int
    changes: list[Change]


class UndoItem(BaseModel):
    version_id: str
    digest: str


class UndoIn(BaseModel):
    changes: list[UndoItem] = Field(min_length=1)


class UndoOut(BaseModel):
    chapters: list[int]


def _conflict(e: fr.Changed, since: str) -> HTTPException:
    if not e.numbers:
        return HTTPException(409, f"A chapter was removed since {since}.")
    names = ", ".join(str(n) for n in e.numbers)
    return HTTPException(409, f"Chapter{'s' if len(e.numbers) > 1 else ''} {names} changed since {since}.")


def _published(project_id: str, numbers: list[int]) -> None:
    for n in numbers:
        events.publish(project_id, "chapter.updated", {"number": n, "replaced": True})


@router.post(P + "/find", response_model=FindOut)
def find(project_id: str, body: FindIn, session: Session = Depends(get_session)):
    get_project(session, project_id)
    return fr.find(session, project_id, body.options())


@router.post(P + "/replace", response_model=ReplaceOut)
def replace(project_id: str, body: ReplaceIn, session: Session = Depends(get_session)):
    project = get_project(session, project_id)
    if sum(len(c.starts) for c in body.chapters) > fr.MAX_MATCHES:
        raise HTTPException(422, f"Replace at most {fr.MAX_MATCHES} matches at a time.")
    picks = {c.id: (c.digest, set(c.starts)) for c in body.chapters}
    project.updated_at = fr.now()
    session.add(project)
    try:
        out = fr.replace(session, project_id, body.options(), picks)
    except fr.Changed as e:
        raise _conflict(e, "this preview") from None
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    _published(project_id, [c["number"] for c in out["changes"]])
    return out


@router.post(P + "/replace/undo", response_model=UndoOut)
def undo(project_id: str, body: UndoIn, session: Session = Depends(get_session)):
    get_project(session, project_id)
    try:
        numbers = fr.undo(session, project_id, [(c.version_id, c.digest) for c in body.changes])
    except fr.Changed as e:
        raise _conflict(e, "the replace") from None
    except LookupError:
        raise HTTPException(404, "Version not found") from None
    _published(project_id, numbers)
    return {"chapters": numbers}
