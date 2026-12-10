"""Evidence-grounded Guardian: a model pass in three stages (after ConStory-Checker, arXiv 2603.05890).

1. Extract: each written chapter yields factual claims (character, timeline, place, object),
   each with a quote copied from that chapter.
2. Pair: claims about the same subject in different chapters that say different things
   become candidate conflicts. Pairing is deterministic; the model does not choose pairs.
3. Adjudicate: the model decides each pair and cites an evidence chain.

Every quote is checked against the text it cites. A claim with a quote that is not verbatim
is dropped at stage 1, and a finding with any unverifiable quote is dropped at stage 3. Stored
findings keep their quoted spans and chapter numbers, and are read by services/continuity.py.
Models are called only through server.llm.complete; the run is a job (jobs.submit).
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Optional

from sqlmodel import Session, select

from .. import jobs, llm
from ..models import Agent, Chapter, GuardianFinding

CLAIM_TYPES = ("character", "timeline", "place", "object")
SUBTYPES = ("negated_fact", "timeline", "location_jump", "object", "character")
SEVERITIES = ("critical", "warning", "info")
MAX_PAIRS = 60

EXTRACT_SYSTEM = """STAGE: extract
You extract verifiable factual claims from ONE chapter of a novel: who a character is or what they
have, where someone or something is, when something happened, and what an object is or where it is.
Return ONLY a JSON array. Each item:
{"type": "character|timeline|place|object", "subject": "<the entity, named as in the text>",
 "claim": "<the fact in a few words>", "quote": "<one sentence copied verbatim from the chapter>"}
Copy every quote character for character from the chapter. Skip opinions and dialogue filler.
Return [] when the chapter states no checkable facts."""

ADJUDICATE_SYSTEM = """STAGE: adjudicate
You decide whether two claims from DIFFERENT chapters of one novel contradict each other.
Count these as conflicts: a negated fact, a changed value, impossible timing, a location that cannot
be reached in the time given, an object in two places, a character acting after a stated end.
Do not count compatible differences (tired in one scene, rested in another).
Return ONLY a JSON object:
{"conflict": true|false, "severity": "critical|warning|info",
 "kind": "negated_fact|timeline|location_jump|object|character",
 "message": "one sentence saying what contradicts what",
 "evidence": [{"chapter": <number>, "quote": "<sentence copied verbatim from that chapter>"}]}
The evidence must quote both claims, each verbatim from its chapter."""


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


def extract_claims(session: Session, agent: Optional[Agent], chapter: Chapter) -> list[dict]:
    raw, _route, _model = llm.complete(session, EXTRACT_SYSTEM,
                                       f"Chapter {chapter.number}:\n\n{chapter.text}", agent=agent)
    items = _parse(raw, "[", "]")
    if not isinstance(items, list):
        return []
    out = []
    for it in items:
        if not isinstance(it, dict) or it.get("type") not in CLAIM_TYPES:
            continue
        subject, claim, quote = (str(it.get(k) or "").strip() for k in ("subject", "claim", "quote"))
        if not subject or not claim or not verbatim(quote, chapter.text):
            continue  # not verbatim in the chapter it cites: dropped
        out.append({"type": it["type"], "subject": subject, "claim": claim, "quote": quote,
                    "chapter": chapter.number})
    return out


def _subject_key(c: dict) -> tuple[str, str]:
    return c["type"], _norm(c["subject"]).lower()


def pair_claims(claims: list[dict], limit: int = MAX_PAIRS) -> list[tuple[dict, dict]]:
    """Candidate conflicts: same type and subject, different chapters, different wording."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for c in claims:
        groups.setdefault(_subject_key(c), []).append(c)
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


def adjudicate(session: Session, agent: Optional[Agent], a: dict, b: dict,
               texts: dict[int, str]) -> tuple[Optional[dict], bool]:
    """Returns (finding or None, unverified). unverified is True when the model cited a quote
    that is not verbatim in the chapter it names."""
    user =(f"Claim A (chapter {a['chapter']}, {a['type']}, subject {a['subject']}): {a['claim']}\n"
            f"Quote A: {a['quote']}\n\n"
            f"Claim B (chapter {b['chapter']}, {b['type']}, subject {b['subject']}): {b['claim']}\n"
            f"Quote B: {b['quote']}")
    raw, _route, _model = llm.complete(session, ADJUDICATE_SYSTEM, user, agent=agent)
    verdict = _parse(raw, "{", "}")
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
            ch = int(ev.get("chapter"))
        except (TypeError, ValueError):
            return None, True
        quote = str(ev.get("quote") or "")
        if ch not in texts or not verbatim(quote, texts[ch]):
            return None, True  # any unverifiable quote drops the finding
        spans.append({"chapter": ch, "quote": _norm(quote)})
    # Keep the first occurrence of each quote, in order.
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
    digest = hashlib.sha1(f"{a['type']}|{_subject_key(a)[1]}|{lo}|{hi}|{subtype}".encode()).hexdigest()[:12]
    finding = {"key": f"evidence:{digest}", "severity": severity, "kind": f"evidence_{subtype}",
               "message": message, "chapter_a": lo, "chapter_b": hi, "spans": unique}
    return finding, False


def run_check(session: Session, project_id: str, run_id: str = "", agent: Optional[Agent] = None) -> dict:
    """The whole pass for a project. Replaces the project's stored evidence findings."""
    chapters = session.exec(select(Chapter).where(Chapter.project_id == project_id)
                            .order_by(Chapter.number)).all()
    written = [c for c in chapters if c.word_count > 0 and c.text.strip()]
    texts = {c.number: c.text for c in written}
    claims: list[dict] = []
    for c in written:
        if run_id:
            jobs.check(run_id)
        claims.extend(extract_claims(session, agent, c))
    pairs = pair_claims(claims)
    found, dropped = [], 0
    for a, b in pairs:
        if run_id:
            jobs.check(run_id)
        f, unverified = adjudicate(session, agent, a, b, texts)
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


def guardian_agent(session: Session, project_id: str) -> Optional[Agent]:
    return session.exec(select(Agent).where(Agent.project_id == project_id, Agent.role == "guardian")).first()


