"""Continuity extras: entity states (author-set) and the evidence-grounded Guardian pass."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from .. import events, jobs
from ..db import get_session, session_scope
from ..models import Agent, CodexEntry, EntityState
from ..services import guardian_evidence
from ..services.continuity import STATES, state_report
from .projects import get_project

router = APIRouter(tags=["continuity"])
P = "/projects/{project_id}"


class EntityStateIn(BaseModel):
    codex_entry_id: str
    state: str
    chapter: int
    note: str = ""


class EntityStateOut(BaseModel):
    id: str
    codex_entry_id: str
    state: str
    chapter: int
    note: str


@router.get(P + "/continuity/states")
def get_states(project_id: str, session: Session = Depends(get_session)):
    get_project(session, project_id)
    return state_report(session, project_id)


@router.post(P + "/continuity/states", response_model=EntityStateOut, status_code=201)
def set_state(project_id: str, body: EntityStateIn, session: Session = Depends(get_session)):
    get_project(session, project_id)
    if body.state not in STATES:
        raise HTTPException(422, f"state must be one of {', '.join(STATES)}")
    if body.chapter < 1:
        raise HTTPException(422, "chapter must be 1 or later")
    entry = session.get(CodexEntry, body.codex_entry_id)
    if entry is None or entry.project_id != project_id:
        raise HTTPException(404, "Codex entry not found")
    row = EntityState(project_id=project_id, codex_entry_id=entry.id, state=body.state,
                      chapter=body.chapter, note=body.note)
    session.add(row)
    session.commit()
    session.refresh(row)
    events.publish(project_id, "codex.updated", {"state": entry.id})
    return EntityStateOut(id=row.id, codex_entry_id=row.codex_entry_id, state=row.state,
                          chapter=row.chapter, note=row.note)


@router.delete(P + "/continuity/states/{state_id}", status_code=204)
def delete_state(project_id: str, state_id: str, session: Session = Depends(get_session)):
    row = session.exec(select(EntityState).where(EntityState.id == state_id,
                                                 EntityState.project_id == project_id)).first()
    if row is None:
        raise HTTPException(404, "State not found")
    session.delete(row)
    session.commit()
    events.publish(project_id, "codex.updated", {"state": state_id, "deleted": True})


@router.post(P + "/continuity/evidence", status_code=202)
def start_evidence_check(project_id: str, session: Session = Depends(get_session)):
    """Run the three-stage evidence pass as a job. Findings appear in GET /continuity when it ends."""
    get_project(session, project_id)
    agent = guardian_evidence.guardian_agent(session, project_id)
    agent_id = agent.id if agent else None

    def job(run_id: str) -> dict:
        with session_scope() as s:
            ag = s.get(Agent, agent_id) if agent_id else None
            out = guardian_evidence.run_check(s, project_id, run_id, ag)
        events.publish(project_id, "codex.updated", {"continuity": "evidence"})
        return out

    run = jobs.submit(project_id, "check", job, agent_id=agent_id, input={"pass": "evidence"})
    return {"run_id": run.id, "status": run.status}
