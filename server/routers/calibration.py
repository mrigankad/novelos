"""Calibrated judge: how often the pairwise judge agrees with the author's accept and reject."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from ..agents import judge
from ..db import get_session
from ..models import Project

router = APIRouter(tags=["calibration"])


@router.get("/projects/{project_id}/judge/agreement")
def judge_agreement(project_id: str, session: Session = Depends(get_session)):
    if not session.get(Project, project_id):
        raise HTTPException(404, "Project not found")
    return judge.agreement(session, project_id)
