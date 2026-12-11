"""First-run import: one tracked job that writes the chapters, proposes Codex entries and
records memory facts for every chapter.

    run = onboard.start(book, filename, title=..., author=..., genre=...)

The project row is created by the router (status "importing") so the Run has a home. The job
then writes the chapters (status "revising" when done), runs the Codex extraction pass
(extract.py, one model call) and one facts call per chapter. Progress is written to
Run.output as {"step", "done", "total"} and announced with run.updated. A failing model step
does not undo the import; it is listed in output["errors"].
"""

from __future__ import annotations

from typing import Callable, Optional

from sqlmodel import Session, select

from .. import events, jobs, llm
from ..db import engine, session_scope
from ..importer.parse import ParsedBook
from ..models import Agent, Chapter, ChapterVersion, Project, Run
from ..models.base import now
from . import context, extract
from . import memory as mem

SYNC = False  # tests flip this to run the job inline
MAX_FACT_PROSE = 12_000  # characters of one chapter sent to the facts call
FACTS_SPEC = ("List up to 5 new, specific story facts established in this chapter, one per line "
              "starting with '- '. Reply with the list only.")


def _bullets(text: str) -> list[str]:
    return [ln.strip()[1:].strip() for ln in (text or "").splitlines()
            if ln.strip().startswith(("-", "*")) and ln.strip()[1:].strip()]


def _progress(project_id: str, run_id: str, step: str, done: int, total: int, errors: list[str]) -> None:
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is not None:
            run.output = {"step": step, "done": done, "total": total, "errors": list(errors)}
            s.add(run)
    events.publish(project_id, "run.updated", {"id": run_id, "status": "running", "step": step,
                                               "done": done, "total": total})


def _write_chapters(project_id: str, book: ParsedBook, filename: str) -> int:
    with session_scope() as s:
        project = s.get(Project, project_id)
        for n, c in enumerate(book.chapters, 1):
            ch = Chapter(project_id=project_id, number=n, title=c.title, act=c.act, text=c.text,
                         word_count=c.words, status="drafted" if c.text.strip() else "planned",
                         target_words=max(c.words, 1000))
            s.add(ch)
            s.flush()
            s.add(ChapterVersion(chapter_id=ch.id, kind="snapshot", text=c.text, word_count=c.words,
                                 note=f"Imported from {filename or 'manuscript'}"))
        if project is not None:
            project.status = "revising"
            project.updated_at = now()
            s.add(project)
    return len(book.chapters)


def _facts(project_id: str, agent_id: Optional[str], run_id: str, errors: list[str]) -> int:
    """One facts call per chapter; each fact is stored as a memory tied to its chapter."""
    with session_scope() as s:
        chapters = [(c.number, c.text) for c in s.exec(select(Chapter).where(Chapter.project_id == project_id)
                                                       .order_by(Chapter.number)).all() if c.text.strip()]
    stored = 0
    for i, (number, text) in enumerate(chapters, 1):
        jobs.check(run_id)
        _progress(project_id, run_id, "facts", i - 1, len(chapters), errors)
        try:
            with session_scope() as s:
                agent = s.get(Agent, agent_id) if agent_id else None
                raw, _route, _model = llm.complete(
                    s, "You extract canon facts from fiction. Reply only with a bulleted list.",
                    f"{FACTS_SPEC}\n\n{text[:MAX_FACT_PROSE]}", agent=agent)
                facts = _bullets(raw)[:5]
                for f in facts:
                    mem.remember(s, project_id, "fact", f, chapter=number, source=f"import:chapter:{number}",
                                 importance=0.6, commit=False)
                s.commit()
                stored += len(facts)
        except jobs.Cancelled:
            raise
        except Exception as e:  # noqa: BLE001 - one chapter's failure should not stop the rest
            errors.append(f"Facts for chapter {number}: {type(e).__name__}: {e}")
    _progress(project_id, run_id, "facts", len(chapters), len(chapters), errors)
    return stored


IMPORT_FAILED = "import_failed"


def abandon_import(project_id: str) -> None:
    """The import did not finish (failed, cancelled, or interrupted by a restart). The project leaves
    "importing" so it is never stuck there, and is marked import_failed. Chapters already written are
    kept, not removed: the failed screen offers Retry and Delete and the author decides. A project
    whose import already completed (status revising) is left alone."""
    with session_scope() as s:
        project = s.get(Project, project_id)
        if project is None or project.status != "importing":
            return
        project.status = IMPORT_FAILED
        project.updated_at = now()
        s.add(project)


def _work(project_id: str, book: ParsedBook, filename: str, agent_id: Optional[str]) -> Callable[[str], dict]:
    def fn(run_id: str) -> dict:
        try:
            return _run(run_id)
        except BaseException:
            abandon_import(project_id)
            raise

    def _run(run_id: str) -> dict:
        errors: list[str] = []
        total = len(book.chapters)
        _progress(project_id, run_id, "chapters", 0, total, errors)
        written = _write_chapters(project_id, book, filename)
        _progress(project_id, run_id, "chapters", written, total, errors)
        jobs.check(run_id)

        proposals = 0
        _progress(project_id, run_id, "codex", 0, 1, errors)
        try:
            with session_scope() as s:
                agent = extract.architect(s, project_id)
                extract_agent = agent.id if agent else None
            if extract_agent:
                out = extract._work(project_id, None, extract_agent)(run_id)  # noqa: SLF001
                proposals = int(out.get("proposals", 0))
        except jobs.Cancelled:
            raise
        except Exception as e:  # noqa: BLE001
            errors.append(f"Codex extraction: {type(e).__name__}: {e}")
        _progress(project_id, run_id, "codex", 1, 1, errors)
        jobs.check(run_id)

        facts = _facts(project_id, agent_id, run_id, errors)
        return {"chapters": written, "words": book.words, "proposals": proposals, "facts": facts,
                "errors": errors}
    return fn


def start(project_id: str, book: ParsedBook, filename: str) -> Run:
    with Session(engine()) as s:
        agent = extract.architect(s, project_id)
        agent_id = agent.id if agent else None
    fn = _work(project_id, book, filename, agent_id)
    inp = {"filename": filename, "chapters": len(book.chapters), "detected_by": book.detected_by}
    if not SYNC:
        return jobs.submit(project_id, "import", fn, agent_id=agent_id, input=inp)
    with Session(engine()) as s:
        run = Run(project_id=project_id, agent_id=agent_id, task="import", input=inp)
        s.add(run)
        s.commit()
        s.refresh(run)
        s.expunge(run)
    jobs._execute(run.id, project_id, fn)  # noqa: SLF001 - inline mode for tests
    return run

