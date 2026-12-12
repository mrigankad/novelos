"""Evidence-grounded Guardian: a model pass in three stages (after ConStory-Checker, arXiv 2603.05890).

1. Extract: each written chapter is split into numbered sentences. The model lists the factual
   claims (character, timeline, place, object) and cites the sentence number that states each one.
   The quote is the sentence itself, so it is verbatim by construction.
2. Pair: claims about the same subject in different chapters that say different things become
   candidate conflicts. Subjects are matched to Codex entries where possible, so "Harlan" and
   "Old Harlan" are one subject. Pairing is deterministic; the model does not choose pairs.
3. Adjudicate: the model decides each pair and cites an evidence chain by chapter and sentence.

A finding is kept only when every quote in it is verbatim in the chapter it cites. Any model-written
quote that is not verbatim makes the finding unverified and it is dropped (counted in the summary).
Stored findings keep their quoted spans and chapter numbers, and are read by services/continuity.py.
Models are called only through server.llm.complete; the run is a job (jobs.submit).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from typing import Any

from sqlmodel import Session, col, select

from .. import jobs, llm
from ..models import Agent, Chapter, CodexEntry, GuardianFinding
from .continuity import _pattern, _sentences

CLAIM_TYPES = ("character", "timeline", "place", "object")
SUBTYPES = ("negated_fact", "timeline", "location_jump", "object", "character")
SEVERITIES = ("critical", "warning", "info")
MAX_PAIRS = 60

EXTRACT_SYSTEM = """STAGE: extract
You extract verifiable factual claims from ONE chapter of a novel. The chapter is given as numbered
sentences. Facts to pick up: who a character is, what they have or know, where someone or something is,
when something happened or how long it took, and what an object is or where it is. Include every
sentence that states such a fact, even when it is one clause inside a longer sentence.
Return ONLY a JSON array. Each item:
{"type": "character|timeline|place|object", "subject": "<the entity, named as in the text>",
 "claim": "<the fact in a few words>", "sentence": <the number of the sentence that states it>}
Return [] when the chapter states no checkable facts."""

ADJUDICATE_SYSTEM = """STAGE: adjudicate
You are given numbered PAIRS. In each pair, two claims come from DIFFERENT chapters of one novel.
For each pair, decide whether the two claims contradict each other.
Count these as conflicts: a negated fact, a changed value, impossible timing, a location that cannot
be reached in the time given, an object in two places, a character acting after a stated end.
Do not count compatible differences (tired in one scene, rested in another).
Return ONLY a JSON array with one object per pair:
{"pair": <pair number>, "conflict": true|false, "severity": "critical|warning|info",
 "kind": "negated_fact|timeline|location_jump|object|character",
 "message": "one sentence saying what contradicts what",
 "evidence": [{"chapter": <number>, "sentence": <number>}, ...]}
When conflict is true, the evidence cites the sentence of each claim by chapter and sentence number."""

PAIRS_PER_CALL = 8


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def verbatim(quote: str, text: str) -> bool:
    """True when the quote appears in the text exactly (whitespace runs may differ)."""
    q = _norm(quote)
    return bool(q) and q in _norm(text)


def _parse(raw: str, opener: str, closer: str):
    start, end = raw.find(opener), raw.rfind(closer)
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(raw[start:end + 1])
    except (ValueError, TypeError):
        return None


def _numbered(text: str) -> tuple[list[str], str]:
    sents = _sentences(text)
    body = "\n".join(f"[{i}] {s}" for i, s in enumerate(sents, 1))
    return sents, body


def _sentence(sents: list[str], index) -> str | None:
    try:
        i = int(index)
    except (TypeError, ValueError):
        return None
    return sents[i - 1] if 1 <= i <= len(sents) else None


def extract_claims(session: Session, agent: Agent | None, chapter: Chapter) -> list[dict]:
    sents, body = _numbered(chapter.text)
    raw, _route, _model = llm.complete(session, EXTRACT_SYSTEM,
                                       f"Chapter {chapter.number}, sentences:\n\n{body}", agent=agent)
    items = _parse(raw, "[", "]")
    if not isinstance(items, list):
        return []
    out = []
    for it in items:
        if not isinstance(it, dict) or it.get("type") not in CLAIM_TYPES:
            continue
        subject, claim = (str(it.get(k) or "").strip() for k in ("subject", "claim"))
        quote = _sentence(sents, it.get("sentence"))
        if not subject or not claim or quote is None or not verbatim(quote, chapter.text):
            continue  # no sentence it cites: dropped
        out.append({"type": it["type"], "subject": subject, "claim": claim, "quote": quote,
                    "chapter": chapter.number, "index": int(it["sentence"])})
    return out


def canonical_subject(subject: str, entries: list[CodexEntry]) -> str:
    """The Codex entry id the subject names, or the normalised subject text."""
    for e in entries:
        if _pattern(e).search(subject):
            return f"codex:{e.id}"
    return _norm(subject).lower()


def _subject_key(c: dict, entries: Sequence[CodexEntry] = ()) -> tuple[str, str]:
    return c["type"], canonical_subject(c["subject"], list(entries))


def pair_claims(claims: list[dict], entries: Sequence[CodexEntry] = (), limit: int = MAX_PAIRS
                ) -> list[tuple[dict, dict]]:
    """Candidate conflicts: same type and subject, different chapters, different wording."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for c in claims:
        groups.setdefault(_subject_key(c, entries), []).append(c)
    pairs = []
    for key in sorted(groups):
        items = sorted(groups[key], key=lambda c: c["chapter"])
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                if a["chapter"] == b["chapter"]:
                    continue
                if _norm(a["claim"]).lower() == _norm(b["claim"]).lower():
                    continue
                pairs.append((a, b))
                if len(pairs) >= limit:
                    return pairs
    return pairs


def _pair_text(a: dict, b: dict) -> str:
    return (f"Claim A (chapter {a['chapter']}, {a['type']}, subject {a['subject']}): {a['claim']}\n"
            f"Sentence A (chapter {a['chapter']}, sentence {a['index']}): {a['quote']}\n"
            f"Claim B (chapter {b['chapter']}, {b['type']}, subject {b['subject']}): {b['claim']}\n"
            f"Sentence B (chapter {b['chapter']}, sentence {b['index']}): {b['quote']}")


def adjudicate_batch(session: Session, agent: Agent | None, pairs: list[tuple[dict, dict]],
                     sentences: dict[int, list[str]], entries: Sequence[CodexEntry] = ()
                     ) -> list[tuple[dict | None, bool]]:
    """One model call decides up to PAIRS_PER_CALL pairs. Per pair returns (finding or None, unverified);
    unverified is True when the model cited something that is not a verbatim sentence of the chapter it names."""
    out: list[tuple[dict | None, bool]] = []
    for start in range(0, len(pairs), PAIRS_PER_CALL):
        chunk = pairs[start:start + PAIRS_PER_CALL]
        user = "\n\n".join(f"PAIR {k}\n{_pair_text(a, b)}" for k, (a, b) in enumerate(chunk, 1))
        raw, _route, _model = llm.complete(session, ADJUDICATE_SYSTEM, user, agent=agent)
        verdicts = _parse(raw, "[", "]")
        by_pair: dict[int, dict] = {}
        for v in verdicts if isinstance(verdicts, list) else []:
            try:
                by_pair.setdefault(int(v.get("pair")), v)
            except (AttributeError, TypeError, ValueError):
                continue
        for k, (a, b) in enumerate(chunk, 1):
            out.append(_finding_from_verdict(by_pair.get(k), a, b, sentences, entries))
    return out


def _finding_from_verdict(verdict, a: dict, b: dict, sentences: dict[int, list[str]],
                          entries: Sequence[CodexEntry]) -> tuple[dict | None, bool]:
    if not isinstance(verdict, dict) or verdict.get("conflict") is not True:
        return None, False
    evidence = verdict.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return None, True
    spans = [{"chapter": a["chapter"], "quote": a["quote"]}, {"chapter": b["chapter"], "quote": b["quote"]}]
    for ev in evidence:
        if not isinstance(ev, dict):
            return None, True
        try:
            ev_chapter: Any = ev.get("chapter")
            ch = int(ev_chapter)
        except (TypeError, ValueError):
            return None, True
        quote = _sentence(sentences.get(ch, []), ev.get("sentence"))
        if quote is None or not verbatim(quote, " ".join(sentences.get(ch, []))):
            return None, True  # any unverifiable citation drops the finding
        spans.append({"chapter": ch, "quote": quote})
    seen, unique = set(), []
    for sp in spans:
        k = (sp["chapter"], sp["quote"])
        if k not in seen:
            seen.add(k)
            unique.append(sp)
    subtype = verdict.get("kind") if verdict.get("kind") in SUBTYPES else "character"
    severity = verdict.get("severity") if verdict.get("severity") in SEVERITIES else "warning"
    message = str(verdict.get("message") or "").strip() or f"{a['subject']}: claims conflict across chapters."
    lo, hi = sorted((a["chapter"], b["chapter"]))
    subject_id = _subject_key(a, entries)[1]
    digest = hashlib.sha1(f"{a['type']}|{subject_id}|{lo}|{hi}|{subtype}".encode(), usedforsecurity=False).hexdigest()[:12]
    finding = {"key": f"evidence:{digest}", "severity": severity, "kind": f"evidence_{subtype}",
               "message": message, "chapter_a": lo, "chapter_b": hi, "spans": unique}
    return finding, False


def run_check(session: Session, project_id: str, run_id: str = "", agent: Agent | None = None) -> dict:
    """The whole pass for a project. Replaces the project's stored evidence findings."""
    chapters = session.exec(select(Chapter).where(Chapter.project_id == project_id)
                            .order_by(col(Chapter.number))).all()
    entries = session.exec(select(CodexEntry).where(CodexEntry.project_id == project_id)).all()
    written = [c for c in chapters if c.word_count > 0 and c.text.strip()]
    sentences = {c.number: _sentences(c.text) for c in written}
    claims: list[dict] = []
    for c in written:
        if run_id:
            jobs.check(run_id)
        claims.extend(extract_claims(session, agent, c))
    pairs = pair_claims(claims, entries)
    if run_id:
        jobs.check(run_id)
    found, dropped = [], 0
    for f, unverified in adjudicate_batch(session, agent, pairs, sentences, entries):
        if unverified:
            dropped += 1
        elif f is not None:
            found.append(f)
    for old in session.exec(select(GuardianFinding).where(GuardianFinding.project_id == project_id)).all():
        session.delete(old)
    seen_keys = set()
    for f in found:
        if f["key"] in seen_keys:
            continue
        seen_keys.add(f["key"])
        session.add(GuardianFinding(project_id=project_id, run_id=run_id, **f))
    session.commit()
    return {"chapters": len(written), "claims": len(claims), "pairs": len(pairs),
            "findings": len(seen_keys), "dropped": dropped}


def guardian_agent(session: Session, project_id: str) -> Agent | None:
    return session.exec(select(Agent).where(Agent.project_id == project_id, Agent.role == "guardian")).first()
