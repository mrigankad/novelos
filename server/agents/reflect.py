"""Chapter reflections: higher-level takeaways written after a chapter is accepted.

Method after Generative Agents (Park et al., arXiv 2304.03442): after a stretch of
experience, the agent asks what follows from it and stores the answers as memories
with an importance score. Here the experience is an accepted chapter. The job writes
at most three reflections of kind "reflection"; they then compete in normal recall
ranking like any other memory (importance, recency, chapter proximity, keywords).

    schedule(project_id, chapter) -> Run    # queued through jobs; never blocks a request
"""

from __future__ import annotations

import re
from typing import Optional

from sqlmodel import Session, select

from .. import llm
from ..db import session_scope
from ..models import Memory
from . import memory as mem
from . import runtime

MAX_REFLECTIONS = 3
PROMPT = (
    "You are the Architect on a novel-writing team. The author has just accepted a chapter. "
    "Write at most three reflections: higher-level insights a careful editor would draw from this "
    "chapter about characters, motives, relationships or the book's direction. Each reflection is one "
    "sentence, specific to this book, and must not restate plot events line by line.\n"
    "Reply with one line per reflection in exactly this form and nothing else:\n"
    "- [score 1-10] reflection text\n"
    "The score is how much this would matter to continuing the book (10 = central, 1 = trivia)."
)
# "- [score 7] text", "- [7/10] text" or "- 7. text". A bare "- 2024 was..." is not a score.
_LINE = re.compile(r"^\s*[-*]\s*(?:\[\s*(?:score\s*)?(\d{1,2})(?:\s*/\s*10)?\s*\]|(?:score\s*)?(\d{1,2})\s*[:.)-])\s*(.+?)\s*$",
                   re.I)


def parse_reflections(text: str) -> list[tuple[float, str]]:
    """(importance 0..1, text) for each well-formed line, at most MAX_REFLECTIONS."""
    out: list[tuple[float, str]] = []
    for line in (text or "").splitlines():
        m = _LINE.match(line)
        if not m:
            continue
        score = max(1, min(10, int(m.group(1) or m.group(2))))
        body = m.group(3).strip()
        if body:
            out.append((score / 10.0, body))
        if len(out) >= MAX_REFLECTIONS:
            break
    return out


def schedule(project_id: str, chapter: int):
    """Queue the reflection job for an accepted chapter. Returns the Run."""
    def fn(run_id: str) -> dict:
        with session_scope() as s:
            return reflect_chapter(s, project_id, chapter, run_id)

    return runtime._submit(project_id, "reflect", fn, agent_id=None, chapter=chapter,  # noqa: SLF001
                           input={"chapter": chapter})


def reflect_chapter(s: Session, project_id: str, chapter: int, run_id: Optional[str] = None) -> dict:
    ch = runtime.get_chapter(s, project_id, chapter)
    if ch is None or not (ch.text or "").strip():
        return {"reflections": [], "skipped": "chapter has no text"}
    facts = [m.content for m in s.exec(select(Memory).where(
        Memory.project_id == project_id, Memory.chapter == chapter, Memory.kind == "fact",
        Memory.valid_to_chapter == None)).all()][:12]  # noqa: E711
    user = (f"Chapter {chapter}{': ' + ch.title if ch.title else ''}\n\n"
            + ("Facts established:\n" + "\n".join(f"- {f}" for f in facts) + "\n\n" if facts else "")
            + f"Text:\n{ch.text[-8000:]}")
    agent = runtime.pick_agent(s, project_id, "plan")
    text, _route, _model = llm.complete(s, PROMPT, user, agent=agent)
    parsed = parse_reflections(text)

    # A re-accepted chapter replaces its earlier reflections (closed, not deleted).
    src = f"reflection:chapter:{chapter}"
    for old in s.exec(select(Memory).where(Memory.project_id == project_id, Memory.kind == "reflection",
                                           Memory.source == src, Memory.valid_to_chapter == None)).all():  # noqa: E711
        old.valid_to_chapter = chapter
        s.add(old)
    s.commit()
    saved = []
    for importance, body in parsed:
        m = mem.remember(s, project_id, "reflection", body, chapter=chapter, source=src, importance=importance,
                         commit=False)
        saved.append({"id": m.id, "importance": importance, "content": body})
    s.commit()
    return {"reflections": saved}
