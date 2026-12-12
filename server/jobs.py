"""Background job runner for agent work.

LLM calls block for seconds to minutes, so they run on a thread pool. Each job
is tracked as a Run row and announces progress on the event bus.

    run = jobs.submit(project_id, "draft", fn, agent_id=..., chapter=3, input={...})
    # fn(run_id) -> dict output; raise to fail.
"""

from __future__ import annotations

import threading
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast

from sqlalchemy import update
from sqlalchemy.engine import CursorResult
from sqlmodel import Session, col

from . import events
from .db import engine, session_scope
from .models import Run
from .models.base import now

_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="novel-os-agent")

# ---- checkpoints, resume and retry -------------------------------------------------------
# A job that saves a checkpoint (Run.checkpoint) can continue after a server restart. Only the
# tasks in RESUMABLE are re-queued at boot; every other interrupted run is failed with a Retry.
# A builder rebuilds a job's function from its Run row, so the same code runs the first time,
# on resume and on retry. Retry re-submits with the same input (and the checkpoint, so a failed
# draft continues from its last saved beat).

RESUMABLE = frozenset({"draft", "import"})
MAX_RESUMES = 2

Builder = Callable[[Run], Callable[[str], dict]]
_builders: dict[str, tuple[Builder, Callable[[Run], bool]]] = {}


def register(task: str, build: Builder, accepts: Callable[[Run], bool] = lambda r: True) -> None:
    """Teach the runner how to rebuild a task's function from its Run row. accepts() says whether
    a run with this task name really belongs to this builder (the name alone is not enough)."""
    _builders[task] = (build, accepts)


def can_rebuild(run: Run) -> bool:
    entry = _builders.get(run.task)
    return bool(entry and entry[1](run))


def can_retry(run: Run) -> bool:
    return can_rebuild(run)


def resumable(run: Run) -> bool:
    return run.task in RESUMABLE and bool(run.checkpoint) and can_rebuild(run)


def saved(run_id: str) -> dict:
    """The run's checkpoint as saved so far ({} when there is none)."""
    with session_scope() as s:
        run = s.get(Run, run_id)
        return dict(run.checkpoint or {}) if run is not None else {}


def checkpoint(run_id: str, data: dict) -> None:
    """Merge data into the run's checkpoint. Call it at each point a restart may resume from."""
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is not None:
            run.checkpoint = {**(run.checkpoint or {}), **data}
            s.add(run)

# ---- cooperative cancellation ----------------------------------------------------------
# A running job can't be killed from outside, so cancel() raises a flag and the
# job checks it (jobs.check(run_id)) between steps and inside streaming callbacks.

_cancelled: set[str] = set()
_cancel_lock = threading.Lock()


class Cancelled(Exception):
    """Raised inside a job when the author stopped its run."""


def request_cancel(run_id: str) -> None:
    with _cancel_lock:
        _cancelled.add(run_id)


def is_cancelled(run_id: str) -> bool:
    with _cancel_lock:
        return run_id in _cancelled


def check(run_id: str) -> None:
    """Raise Cancelled if this run was stopped."""
    if is_cancelled(run_id):
        raise Cancelled(run_id)


def cancel(run_id: str) -> str | None:
    """Stop a run. Queued runs become cancelled at once; running runs are flagged
    and stop at their next check. Returns the run's status afterwards (None if missing)."""
    with session_scope() as s:
        run = s.get(Run, run_id)
        if not run:
            return None
        project_id, status = run.project_id, run.status
        if status == "queued":
            run.status = "cancelled"
            run.error = "Stopped by the author"
            run.finished_at = now()
            s.add(run)
    if status == "queued":
        request_cancel(run_id)  # in case a worker picks it up concurrently
        events.publish(project_id, "run.updated", {"id": run_id, "status": "cancelled"})
        return "cancelled"
    if status == "running":
        request_cancel(run_id)
        events.publish(project_id, "run.updated", {"id": run_id, "status": "running", "cancelling": True})
    return status


def submit(project_id: str, task: str, fn: Callable[[str], dict], *, agent_id: str | None = None,
           chapter: int | None = None, input: dict | None = None,
           checkpoint: dict | None = None) -> Run:
    with Session(engine()) as s:
        run = Run(project_id=project_id, agent_id=agent_id, task=task, chapter=chapter, input=input or {},
                  checkpoint=dict(checkpoint or {}))
        s.add(run)
        s.commit()
        s.refresh(run)
    events.publish(project_id, "run.updated", {"id": run.id, "status": run.status, "task": task})
    _pool.submit(_execute, run.id, project_id, fn)
    return run


def _dispatch(run: Run, fn: Callable[[str], dict], inline: bool) -> None:
    if inline:
        _execute(run.id, run.project_id, fn)
    else:
        _pool.submit(_execute, run.id, run.project_id, fn)


def retry(old: Run, *, inline: bool = False) -> Run:
    """Re-submit a failed run with the same input. Returns the new run."""
    with Session(engine()) as s:
        new = Run(project_id=old.project_id, agent_id=old.agent_id, task=old.task, chapter=old.chapter,
                  input=dict(old.input or {}), checkpoint=dict(old.checkpoint or {}))
        s.add(new)
        s.commit()
        s.refresh(new)
        s.expunge(new)
    events.publish(new.project_id, "run.updated", {"id": new.id, "status": "queued", "task": new.task})
    _dispatch(new, _builders[new.task][0](new), inline)
    return _load(new.id)


def _load(run_id: str) -> Run:
    with Session(engine()) as s:
        run = s.get(Run, run_id)
        if run is None:
            raise LookupError(f"run {run_id} not found")
        s.expunge(run)
        return run


def resume(run_id: str, *, inline: bool = False) -> None:
    """Continue a run that claim_for_resume() re-queued."""
    run = _load(run_id)
    _dispatch(run, _builders[run.task][0](run), inline)


def claim_for_resume(run_id: str, status: str, resume_count: int) -> bool:
    """Atomic re-queue: succeeds only if the run is still in the state we read and its resume
    count is the one we read. A second recovery pass (or a second worker) loses the race."""
    with session_scope() as s:
        res = cast("CursorResult[Any]", s.execute(update(Run).where(
            col(Run.id) == run_id, col(Run.status) == status, col(Run.resume_count) == resume_count).values(
            status="queued", resume_count=resume_count + 1, error="", finished_at=None)))
        return res.rowcount == 1


def _set(run_id: str, **fields) -> Run:
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None:
            raise LookupError(f"run {run_id} not found")
        for k, v in fields.items():
            setattr(run, k, v)
        s.add(run)
        s.flush()
        s.refresh(run)
        s.expunge(run)
        return run


def _execute(run_id: str, project_id: str, fn: Callable[[str], dict]) -> None:
    # Claim the run atomically: only one executor may move it from queued to running.
    with session_scope() as s:
        claimed = cast("CursorResult[Any]", s.execute(update(Run).where(
            col(Run.id) == run_id, col(Run.status) == "queued").values(status="running"))).rowcount
    if not claimed:
        with session_scope() as s:
            run = s.get(Run, run_id)
            stopped = run is None or run.status == "cancelled"
        if stopped:
            with _cancel_lock:
                _cancelled.discard(run_id)
        return  # stopped while queued, or another executor already owns it
    events.publish(project_id, "run.updated", {"id": run_id, "status": "running"})
    try:
        check(run_id)
        out = fn(run_id) or {}
        _set(run_id, status="done", output=out, finished_at=now())
        events.publish(project_id, "run.updated", {"id": run_id, "status": "done"})
    except Cancelled:
        _set(run_id, status="cancelled", error="Stopped by the author", finished_at=now())
        events.publish(project_id, "run.updated", {"id": run_id, "status": "cancelled"})
    except Exception as e:
        traceback.print_exc()
        _set(run_id, status="failed", error=f"{type(e).__name__}: {e}", finished_at=now())
        events.publish(project_id, "run.updated", {"id": run_id, "status": "failed", "error": str(e)})
    finally:
        with _cancel_lock:
            _cancelled.discard(run_id)


def run_inline(fn: Callable[[str], dict], run_id: str = "inline") -> dict:
    """Tests: execute synchronously."""
    return fn(run_id)
