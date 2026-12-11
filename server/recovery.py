"""Startup recovery: work that was in flight when the server stopped.

Jobs run on an in-process thread pool, so an interrupted job lost its thread. Two cases:

- A resumable job (its task is in jobs.RESUMABLE and it saved a checkpoint) is re-queued and
  continues from that checkpoint. Re-queueing is an atomic state change, so a second recovery
  pass cannot resume the same run twice. A run is resumed at most jobs.MAX_RESUMES times.
- Anything else is marked failed with a message the UI shows next to a Retry action
  (POST /runs/{id}/retry re-submits it with the same input).
"""

from __future__ import annotations

from sqlmodel import Session, select

from . import jobs
from .db import engine
from .models import Project, ResearchTask, Run
from .models.base import now

INTERRUPTED = "Interrupted: the Novel OS server restarted while this was running. Retry it."
GAVE_UP = (" It was resumed " + str(jobs.MAX_RESUMES) + " times after restarts and still did not finish. "
           "Retry it to start again.")


def recover_interrupted(*, inline: bool = False) -> dict:
    """Re-queue resumable runs, fail the rest, fail interrupted research tasks.

    inline=True runs the resumed jobs on this thread (tests). Returns counts."""
    import server.agents.onboard  # noqa: F401 - registers the job builders
    import server.agents.runtime  # noqa: F401

    to_resume: list[str] = []
    with Session(engine()) as s:
        runs = s.exec(select(Run).where(Run.status.in_(("queued", "running")))).all()
        failed = 0
        for r in runs:
            if jobs.resumable(r) and r.resume_count < jobs.MAX_RESUMES:
                if jobs.claim_for_resume(r.id, r.status, r.resume_count):
                    to_resume.append(r.id)
                continue  # re-queued here, or another pass won the race
            r.status, r.finished_at = "failed", now()
            r.error = INTERRUPTED + (GAVE_UP if jobs.resumable(r) else "")
            s.add(r)
            failed += 1
            if r.task == "import":  # a first-run import cut short must not leave its book "importing"
                project = s.get(Project, r.project_id)
                if project is not None and project.status == "importing":
                    project.status = "import_failed"
                    project.updated_at = now()
                    s.add(project)
        tasks = s.exec(select(ResearchTask).where(
            ResearchTask.status.in_(("queued", "browsing", "synthesizing")))).all()
        for t in tasks:
            t.status, t.progress, t.finished_at = "failed", INTERRUPTED, now()
            s.add(t)
        s.commit()
    for rid in to_resume:
        jobs.resume(rid, inline=inline)
    return {"runs": failed, "research": len(tasks), "resumed": len(to_resume)}
