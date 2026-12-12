"""Find and replace across a book's chapters.

The preview and the write use the same scan, so what the author ticks is what is written. Each
chapter in a preview carries a digest of its text; a replace only goes ahead when every digest
still matches, and all chapters are written in one transaction or none are."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from sqlalchemy import update
from sqlmodel import Session, col, select

from ..models import Chapter, ChapterVersion
from ..models.base import now
from . import book as svc

# Above this the preview stops, and replacing is refused: nobody can check that many lines.
MAX_MATCHES = 2000
CONTEXT_CHARS = 70
SNAPSHOT_NOTE = "Before find and replace"
_QUOTES = {"'": "['‘’]", "‘": "['‘’]", "’": "['‘’]",
           '"': '["“”]', "“": '["“”]', "”": '["“”]'}


class Changed(Exception):
    """One or more chapters no longer hold the text the caller saw."""

    def __init__(self, numbers: list[int]):
        super().__init__(f"Chapters changed: {numbers}")
        self.numbers = numbers


@dataclass(frozen=True)
class Options:
    query: str
    replacement: str = ""
    match_case: bool = False
    whole_word: bool = True
    keep_capitals: bool = True


def digest(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def pattern(o: Options) -> re.Pattern[str]:
    """The query taken literally. Straight and curly quotes match each other."""
    body = "".join(_QUOTES.get(ch) or re.escape(ch) for ch in o.query)
    if o.whole_word:
        # Only guard an end that is a word character, so a query such as "Mr." still matches.
        body = (r"(?<!\w)" if re.match(r"\w", o.query) else "") + body + (r"(?!\w)" if re.search(r"\w\Z", o.query) else "")
    return re.compile(body, 0 if o.match_case else re.IGNORECASE)


def replacement_for(found: str, o: Options) -> str:
    """The text to write for one match. With keep_capitals, ORCHARD gives GROVE and Orchard gives
    Grove; a lower-case match takes the replacement exactly as typed."""
    new = o.replacement
    if not o.keep_capitals or not new:
        return new
    letters = [c for c in found if c.isalpha()]
    if len(letters) > 1 and all(c.isupper() for c in letters):
        return new.upper()
    if letters and letters[0].isupper():
        return new[0].upper() + new[1:]
    return new


def _context(text: str, start: int, end: int) -> tuple[str, str]:
    """The rest of the line on each side, cut at a word and marked when it was cut."""
    left = text[text.rfind("\n", 0, start) + 1:start]
    stop = text.find("\n", end)
    right = text[end:stop if stop >= 0 else len(text)]
    if len(left) > CONTEXT_CHARS:
        left = "…" + left[-CONTEXT_CHARS:].partition(" ")[2]
    if len(right) > CONTEXT_CHARS:
        right = right[:CONTEXT_CHARS].rpartition(" ")[0] + "…"
    return left, right


def _chapters(session: Session, project_id: str) -> list[Chapter]:
    return list(session.exec(select(Chapter).where(col(Chapter.project_id) == project_id)
                             .order_by(col(Chapter.number))).all())


def find(session: Session, project_id: str, o: Options) -> dict:
    rx = pattern(o)
    out: list[dict] = []
    total = 0
    for ch in _chapters(session, project_id):
        matches = []
        for m in rx.finditer(ch.text or ""):
            total += 1
            if total > MAX_MATCHES:
                break
            before, after = _context(ch.text, m.start(), m.end())
            matches.append({"start": m.start(), "before": before, "found": m.group(),
                            "replacement": replacement_for(m.group(), o), "after": after})
        if matches:
            out.append({"id": ch.id, "number": ch.number, "title": ch.title, "digest": digest(ch.text),
                        "matches": matches})
        if total > MAX_MATCHES:
            break
    return {"total": min(total, MAX_MATCHES), "truncated": total > MAX_MATCHES, "chapters": out}


def _apply(rx: re.Pattern[str], text: str, starts: set[int], o: Options) -> str:
    def one(m: re.Match[str]) -> str:
        return replacement_for(m.group(), o) if m.start() in starts else m.group()

    return rx.sub(one, text)


def _write(session: Session, ch: Chapter, text: str) -> bool:
    """Write only while the chapter still holds the text we read (an agent or a tab may save meanwhile)."""
    res = session.execute(update(Chapter).where(col(Chapter.id) == ch.id, col(Chapter.text) == ch.text)
                          .values(text=text, word_count=svc.word_count(text), doc={}, updated_at=now())
                          .execution_options(synchronize_session=False))
    return res.rowcount == 1  # type: ignore[attr-defined]  # an UPDATE returns a CursorResult at runtime


def replace(session: Session, project_id: str, o: Options, picks: dict[str, tuple[str, set[int]]]) -> dict:
    """Apply the picked matches. `picks` maps chapter id to (digest seen, match starts).

    Raises Changed, having written nothing, when a chapter differs from what the author saw."""
    rx = pattern(o)
    chapters = {c.id: c for c in _chapters(session, project_id)}
    stale = [chapters[cid].number if cid in chapters else 0 for cid, (seen, _starts) in picks.items()
             if cid not in chapters or digest(chapters[cid].text) != seen]
    if stale:
        raise Changed(sorted(n for n in stale if n))
    changes: list[dict] = []
    replaced = 0
    for cid, (_seen, starts) in picks.items():
        ch = chapters[cid]
        found = {m.start() for m in rx.finditer(ch.text)}
        if not starts <= found:
            raise ValueError("A picked match is not in the chapter.")
        text = _apply(rx, ch.text, starts, o)
        if text == ch.text:
            continue
        v = svc.snapshot(session, ch, note=SNAPSHOT_NOTE)
        session.flush()
        changes.append({"chapter_id": cid, "number": ch.number, "version_id": v.id, "digest": digest(text)})
        if not _write(session, ch, text):
            number = ch.number
            session.rollback()
            raise Changed([number])
        replaced += len(starts)
    session.commit()
    return {"replaced": replaced, "changes": changes}


def undo(session: Session, project_id: str, changes: list[tuple[str, str]]) -> list[int]:
    """Put back the text kept before a replace. `changes` holds (version id, digest of the replaced
    text). All or nothing: raises Changed when a chapter was edited since."""
    pairs: list[tuple[Chapter, ChapterVersion]] = []
    stale: list[int] = []
    for version_id, after in changes:
        v = session.get(ChapterVersion, version_id)
        ch = session.get(Chapter, v.chapter_id) if v else None
        if v is None or ch is None or ch.project_id != project_id or v.note != SNAPSHOT_NOTE:
            raise LookupError("Version not found")
        if digest(ch.text) != after:
            stale.append(ch.number)
        pairs.append((ch, v))
    if stale:
        raise Changed(sorted(stale))
    numbers = [ch.number for ch, _v in pairs]
    for ch, v in pairs:
        if not _write(session, ch, v.text):
            number = ch.number
            session.rollback()
            raise Changed([number])
    session.commit()
    return numbers
