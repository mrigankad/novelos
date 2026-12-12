"""Continuity checks over the database. Owner: manuscript area.

Other areas call continuity_findings(); the Guardian agent and the MCP server use it.
Ported from core/continuity_engine.py, but reading DB rows instead of the JSON StoryState.

Entity state machine (after SCORE, arXiv 2503.23512): every Codex character and item can be
active, lost, destroyed, dead or absent, changed at a chapter. States are inferred from the
text where a sentence states the change plainly (see infer_states) and can be set by the
author (EntityState rows). A later chapter that uses an entity while it is in a non-active
state, with no return or recovery before that chapter, is flagged.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from collections import OrderedDict
from collections.abc import Sequence

from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, col, select

from ..models import (
    Chapter,
    CodexEntry,
    ContinuityCodexSnapshot,
    ContinuityExemption,
    ContinuityScan,
    EntityState,
    GuardianFinding,
    PlotThread,
)

DORMANT_THREAD_GAP_CHAPTERS = 3
ABSENT_CHARACTER_GAP_CHAPTERS = 5
DEAD_WORDS = {"dead", "killed", "deceased", "died"}
GONE_WORDS = {"lost", "destroyed", "gone", "missing", "sold"}
_EVENT_CHAPTER_FACTS = ("died_chapter", "death_chapter", "lost_chapter", "destroyed_chapter",
                        "status_chapter", "since_chapter")
_SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}

# ---- entity states ----------------------------------------------------------------------
STATES = ("active", "lost", "destroyed", "dead", "absent")
# Which non-active states each Codex kind can take. Other kinds are only set by the author.
STATE_KINDS = {"character": ("dead", "absent"), "item": ("lost", "destroyed")}
_STATE_CUES = {
    "dead": re.compile(r"\b(?:died|dies|dead(?! (?:tired|calm|quiet|silence|set|on|right|end|asleep|drunk|sober|certain))"
                       r"|killed|deceased|buried|funeral|corpse|murdered|perished)\b", re.IGNORECASE),
    "absent": re.compile(r"\b(?:left town|went abroad|was away|went away|gone away|departed|was absent)\b", re.IGNORECASE),
    "lost": re.compile(r"\b(?:lost|misplaced|vanished|disappeared|stolen)\b", re.IGNORECASE),
    "destroyed": re.compile(r"\b(?:destroyed|shattered|smashed|burned|burnt|ruined|demolished|crushed)\b", re.IGNORECASE),
}
_RECOVERY_CUE = re.compile(r"\b(?:returned|came back|comes back|reappeared|recovered|restored|rebuilt|reforged|"
                           r"repaired|resurrected|retrieved|reclaimed|found|discovered|unearthed)\b", re.IGNORECASE)
# A hedged or negated sentence asserts nothing: "did not die", "nearly died", "if she is killed".
_HEDGE_CUE = re.compile(r"\b(?:not|never|no|nor|without|nearly|almost|unless|if|whether|maybe|perhaps)\b|n't\b",
                        re.IGNORECASE)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_STATE_KIND = {"dead": "dead_character_activity", "absent": "absent_character_activity",
               "lost": "lost_object_activity", "destroyed": "lost_object_activity"}


def _finding(key: str, severity: str, kind: str, message: str, *, chapter: int | None = None,
             entity: str | None = None, suggestion: str = "", fix: dict | None = None,
             spans: list | None = None) -> dict:
    return {"key": key, "severity": severity, "kind": kind, "message": message, "chapter": chapter,
            "entity": entity, "suggestion": suggestion, "fix": fix, "spans": spans or []}


def _names(e: CodexEntry) -> list[str]:
    names = [e.name] + [a for a in (e.aliases or []) if isinstance(a, str)]
    if e.kind == "character" and " " in e.name.strip():
        names.append(e.name.split()[0])  # "Iris Vale" is usually just "Iris" in prose
    return [n.strip() for n in names if n and len(n.strip()) >= 3]


def _pattern(e: CodexEntry) -> re.Pattern:
    alts = sorted({re.escape(n) for n in _names(e)}, key=len, reverse=True)
    return re.compile(r"(?<![\w])(" + "|".join(alts) + r")(?![\w])", re.IGNORECASE)


_WORD_RUN = re.compile(r"\w+")


class _Mentions:
    """Which entries a text names, without running every entry's pattern on every sentence.

    A match of a name is a substring match, and a casefolded substring of the text. So an entry
    can only match when one of its names is a casefolded substring of the text, and the text has
    the token of that name's longest word run (each maximal word run of a name is a whole token
    of any text it matches, by the lookarounds in `_pattern`). Both checks are cheap, and only
    the entries that pass both run the exact pattern. An entry with a name that has no word
    characters always runs the pattern. Results equal running `_pattern(e).search(text)` for
    every entry; it is only much cheaper.
    """

    def __init__(self, entries: list[CodexEntry]):
        self.entries = list(entries)
        self.pats = [_pattern(e) for e in self.entries]
        self.folded: list[list[str]] = []  # per entry: its names, casefolded
        self.by_token: dict[str, list[int]] = {}
        self.always: list[int] = []
        for i, e in enumerate(self.entries):
            names = [n.casefold() for n in _names(e)]
            self.folded.append(names)
            keys: set[str] = set()
            unindexable = False
            for n in _names(e):
                runs = _WORD_RUN.findall(n)
                if not runs:
                    unindexable = True
                    break
                keys.add(max(runs, key=len).casefold())
            if unindexable:
                self.always.append(i)
            else:
                for k in keys:
                    self.by_token.setdefault(k, []).append(i)

    def matches(self, text: str) -> list[CodexEntry]:
        """The entries whose pattern matches somewhere in text, in entry order."""
        if not text:
            return []
        folded = text.casefold()
        toks = set(_WORD_RUN.findall(folded))
        idx = set(self.always)
        for tok in toks:
            for i in self.by_token.get(tok, ()):
                if i not in idx and any(n in folded for n in self.folded[i]):
                    idx.add(i)
        return [self.entries[i] for i in sorted(idx) if self.pats[i].search(text)]


def _int(v) -> int | None:
    try:
        return int(str(v).strip().lstrip("ch").strip())
    except (TypeError, ValueError):
        return None


def _sentences(text: str) -> list[str]:
    """Sentences as exact substrings of the text, so they can serve as verbatim quotes."""
    return [s.strip() for s in _SENTENCE_SPLIT.split(text or "") if s and s.strip()]


def state_cue(sentence: str, kind: str) -> str | None:
    """The state a sentence plainly asserts for an entity of this kind: a non-active state,
    "active" for a return or recovery, or None when the sentence says nothing usable."""
    if kind not in STATE_KINDS or _HEDGE_CUE.search(sentence):
        return None
    hits = [s for s in STATE_KINDS[kind] if _STATE_CUES[s].search(sentence)]
    recovers = bool(_RECOVERY_CUE.search(sentence))
    if recovers and not hits:
        return "active"
    if len(hits) == 1 and not recovers:
        return hits[0]
    return None  # both or neither: ambiguous, so say nothing


# ---- per-chapter scan cache ---------------------------------------------------------------
# The scan of one chapter (which entries it names, and the state cues in it) depends only on
# the chapter's text and number and on the Codex names. It is memoised under a content hash of
# those inputs, so an edit to one chapter rescans that chapter alone and a hit can never be
# stale. The memo is process-local and bounded. Behind it, when a session is given, scans and
# the Codex inputs they were made under are persisted (ContinuityScan, ContinuityCodexSnapshot),
# so the first check after a restart, or after a Codex rename, rescans only the changed chapters.
_SCAN_CACHE: OrderedDict[tuple, tuple] = OrderedDict()
_SCAN_CACHE_MAX = 4096
_SCAN_LOCK = threading.Lock()
_log = logging.getLogger(__name__)
Store = tuple  # (Session, project_id): where persisted scans live


def _digest(raw: bytes) -> bytes:
    return hashlib.blake2b(raw, digest_size=16).digest()


def _scan_one(text: str, number: int, mentions_named: _Mentions, mentions_stateful: _Mentions) -> tuple:
    """(matched entity ids, state events) for one chapter. Events are (entity id, event dict)."""
    matched = tuple(e.id for e in mentions_named.matches(text))
    events = []
    for sent in _sentences(text):
        cues: dict[str, str | None] = {}  # state_cue depends only on the sentence and the kind
        for e in mentions_stateful.matches(sent):
            if e.kind not in cues:
                cues[e.kind] = state_cue(sent, e.kind)
            st = cues[e.kind]
            if st:
                events.append((e.id, {"state": st, "chapter": number, "source": "inferred", "quote": sent}))
    return matched, tuple(events)


def _from_row(row) -> tuple:
    """A persisted scan as the (matched, events) pair the memo holds."""
    return (tuple(row.matched or []), tuple((eid, dict(ev)) for eid, ev in (row.events or [])))


def _row_values(project_id: str, chapter, content_hash: str, sig: str, pair: tuple) -> dict:
    return {"project_id": project_id, "chapter_id": chapter.id, "chapter_number": chapter.number,
            "content_hash": content_hash, "codex_sig": sig, "matched": list(pair[0]),
            "events": [[eid, dict(ev)] for eid, ev in pair[1]]}


def _reusable_under(old: dict, new: dict, text: str, matched_ids: tuple, new_pats: dict) -> bool:
    """True when a scan made under the Codex `old` is still right under `new` for this text.

    `old` and `new` map entry id -> (kind, names). Only entries whose (kind, names) differ can
    change a scan. Such an entry matters only if it matched the text before (its id is in
    `matched_ids`), or one of its old or new names occurs in the text, or its current pattern
    matches the text. When none holds, the entry never contributed, so the stored scan stands."""
    changed = {eid for eid in old.keys() | new.keys() if old.get(eid) != new.get(eid)}
    if not changed:
        return True
    if changed & set(matched_ids):
        return False
    folded = text.casefold()
    for eid in changed:
        for side in (old.get(eid), new.get(eid)):  # an entry added or removed has no side on one end
            if side is None:
                continue
            _kind, names = side
            if names and any(n.casefold() in folded for n in names):
                return False
        pat = new_pats.get(eid)
        if pat is not None and pat.search(text):
            return False
    return True


def _load_store(session: Session, project_id: str) -> tuple[dict, dict]:
    """Persisted scans by chapter id, and Codex inputs by signature, for one project."""
    by_chapter: dict[str, list] = {}
    for r in session.exec(select(ContinuityScan).where(ContinuityScan.project_id == project_id)).all():
        by_chapter.setdefault(r.chapter_id, []).append(r)
    snaps: dict[str, dict] = {}
    for s in session.exec(select(ContinuityCodexSnapshot)
                          .where(ContinuityCodexSnapshot.project_id == project_id)).all():
        snaps[s.codex_sig] = {eid: (kind, tuple(names)) for eid, kind, names in (s.entries or [])}
    return by_chapter, snaps


def _persist(store: Store, sig: str, snapshot: list | None, writes: list[dict], rewritten: dict) -> None:
    """Save new scans and the Codex snapshot, then drop what is stale: older rows of a rewritten
    chapter, and rows and snapshots made under any other signature. Best effort, because a
    failed save only costs a rescan on the next check."""
    from ..db import session_scope  # local import keeps this module importable without a database
    project_id = store[1]
    try:
        with session_scope() as s:
            if snapshot is not None:
                s.add(ContinuityCodexSnapshot(project_id=project_id, codex_sig=sig, entries=snapshot))
            for chapter_id, content_hash in rewritten.items():
                for old in s.exec(select(ContinuityScan).where(ContinuityScan.chapter_id == chapter_id)).all():
                    if old.content_hash != content_hash or old.codex_sig != sig:
                        s.delete(old)
            for w in writes:
                s.add(ContinuityScan(**w))
            s.flush()
            for old in s.exec(select(ContinuityScan).where(ContinuityScan.project_id == project_id,
                                                           ContinuityScan.codex_sig != sig)).all():
                s.delete(old)
            for stale in s.exec(select(ContinuityCodexSnapshot).where(
                    ContinuityCodexSnapshot.project_id == project_id,
                    ContinuityCodexSnapshot.codex_sig != sig)).all():
                s.delete(stale)
    except SQLAlchemyError as exc:
        _log.warning("continuity scan cache not saved: %s", exc)


def _scan_chapters(entries: Sequence[CodexEntry], chapters: Sequence[Chapter],
                   store: Store | None = None) -> list[tuple[int, tuple, tuple]]:
    """Per chapter, in order: (number, named entity ids it mentions, state events it implies).
    A state event is (entity id, {"state", "chapter", "source": "inferred", "quote"}).

    With `store`, a memo miss is looked up in the persisted scans first, and every new or reused
    scan is written back. A persisted scan is reused when it was made for the same text and
    number under a Codex that differs only in entries whose names do not occur in the chapter."""
    named = [e for e in entries if _names(e)]
    inputs = [(e.id, e.kind, _names(e)) for e in named]
    sig_bytes = _digest(repr(inputs).encode("utf-8", "surrogatepass"))
    sig = sig_bytes.hex()
    new_map = {eid: (kind, tuple(names)) for eid, kind, names in inputs}
    new_pats = {e.id: _pattern(e) for e in named}
    stateful = [e for e in named if e.kind in STATE_KINDS]
    mentions_named: _Mentions | None = None
    mentions_stateful: _Mentions | None = None
    stored: tuple[dict, dict] | None = None
    writes: list[dict] = []
    rewritten: dict[str, str] = {}
    records: list[tuple[int, tuple, tuple]] = []
    for c in chapters:
        text = c.text or ""
        raw_hash = _digest(text.encode("utf-8", "surrogatepass"))
        content_hash = raw_hash.hex()
        key = (raw_hash, c.number, sig_bytes)
        with _SCAN_LOCK:
            hit = _SCAN_CACHE.get(key)
            if hit is not None:
                _SCAN_CACHE.move_to_end(key)
        if hit is None and store is not None:
            if stored is None:
                stored = _load_store(store[0], store[1])
            by_chapter, snaps = stored
            same = [r for r in by_chapter.get(c.id, [])
                    if r.content_hash == content_hash and r.chapter_number == c.number]
            exact = next((r for r in same if r.codex_sig == sig), None)
            if exact is not None:
                hit = _from_row(exact)
            else:
                for r in same:
                    old = snaps.get(r.codex_sig)
                    if old is not None and _reusable_under(old, new_map, text, tuple(r.matched or []), new_pats):
                        hit = _from_row(r)
                        writes.append(_row_values(store[1], c, content_hash, sig, hit))
                        rewritten[c.id] = content_hash
                        break
        if hit is None:
            if mentions_named is None or mentions_stateful is None:  # always set together
                mentions_named = _Mentions(named)
                mentions_stateful = _Mentions(stateful)
            hit = _scan_one(text, c.number, mentions_named, mentions_stateful)
            if store is not None:
                writes.append(_row_values(store[1], c, content_hash, sig, hit))
                rewritten[c.id] = content_hash
        with _SCAN_LOCK:
            _SCAN_CACHE[key] = hit
            while len(_SCAN_CACHE) > _SCAN_CACHE_MAX:
                _SCAN_CACHE.popitem(last=False)
        records.append((c.number, hit[0], hit[1]))
    if store is not None and writes:
        snapshot = None
        if stored is None or sig not in stored[1]:
            snapshot = [[eid, kind, list(names)] for eid, kind, names in inputs]
        _persist(store, sig, snapshot, writes, rewritten)
    return records


def infer_states(entries: Sequence[CodexEntry], chapters: Sequence[Chapter],
                 store: Store | None = None) -> dict[str, list[dict]]:
    """Deterministic state events per entity id, from sentences that name the entity and
    state the change plainly. Each event: state, chapter, source="inferred", quote (verbatim)."""
    found: dict[str, list[dict]] = {}
    for _number, _matched, events in _scan_chapters(entries, chapters, store):
        for eid, ev in events:
            found.setdefault(eid, []).append(dict(ev))
    # Keyed in entry order, so callers see the same ordering as a per-entry scan would give.
    return {e.id: found[e.id] for e in entries if e.kind in STATE_KINDS and _names(e) and e.id in found}


def _timeline(events: list[dict]) -> list[dict]:
    """Sort a state timeline: by chapter, and within a chapter a loss is read before a recovery,
    so "lost and found in ch 3" ends active."""
    return sorted(events, key=lambda ev: (ev["chapter"], 1 if ev["state"] == "active" else 0))


def entity_timelines(session: Session, project_id: str, entries: Sequence[CodexEntry],
                     chapters: Sequence[Chapter]) -> dict[str, list[dict]]:
    """Inferred and author state events per entity id, in timeline order."""
    timelines = infer_states(entries, chapters, store=(session, project_id))
    for row in session.exec(select(EntityState).where(EntityState.project_id == project_id)).all():
        timelines.setdefault(row.codex_entry_id, []).append({
            "state": row.state, "chapter": row.chapter, "source": "author", "quote": "", "id": row.id,
            "note": row.note})
    return {k: _timeline(v) for k, v in timelines.items()}


def state_at(timeline: list[dict], chapter: int) -> str:
    """The state in force before `chapter` (events in that chapter itself are not counted)."""
    state = "active"
    for ev in timeline:
        if ev["chapter"] < chapter:
            state = ev["state"]
    return state


def state_report(session: Session, project_id: str) -> dict:
    """What the state machine currently believes, for the author to read and correct."""
    entries = session.exec(select(CodexEntry).where(CodexEntry.project_id == project_id)).all()
    chapters = session.exec(select(Chapter).where(Chapter.project_id == project_id)
                            .order_by(col(Chapter.number))).all()
    names = {e.id: e.name for e in entries}
    timelines = entity_timelines(session, project_id, entries, chapters)
    events = [{"entity_id": eid, "entity": names.get(eid, ""), "state": ev["state"],
               "chapter": ev["chapter"], "source": ev["source"], "quote": ev["quote"],
               "note": ev.get("note", ""), "id": ev.get("id")}
              for eid, tl in timelines.items() for ev in tl]
    current = []
    for eid, tl in timelines.items():
        if tl:
            last = tl[-1]
            current.append({"entity_id": eid, "entity": names.get(eid, ""), "state": last["state"],
                            "chapter": last["chapter"], "source": last["source"]})
    events.sort(key=lambda x: (x["entity"], x["chapter"]))
    return {"events": events, "current": current}


def all_findings(session: Session, project_id: str, as_of: int | None = None) -> list[dict]:
    chapters = session.exec(select(Chapter).where(Chapter.project_id == project_id)
                            .order_by(col(Chapter.number))).all()
    entries = session.exec(select(CodexEntry).where(CodexEntry.project_id == project_id)).all()
    threads = session.exec(select(PlotThread).where(PlotThread.project_id == project_id)).all()

    written = [c for c in chapters if c.word_count > 0]
    cur = as_of if as_of is not None else (max((c.number for c in written), default=0))
    in_scope = [c for c in written if c.number <= cur]
    out: list[dict] = []

    # Which entries are named in which written chapters.
    appearances: dict[str, list[int]] = {e.id: [] for e in entries if _names(e)}
    in_scope_numbers = {c.number for c in in_scope}
    for number, matched, _events in _scan_chapters(entries, chapters, store=(session, project_id)):
        if number in in_scope_numbers:
            for eid in matched:
                appearances[eid].append(number)

    # Plot threads ------------------------------------------------------------
    for t in threads:
        if t.status != "open" or cur == 0:
            continue
        last = t.last_advanced_chapter or t.planted_chapter or 0
        gap = cur - last
        if gap > DORMANT_THREAD_GAP_CHAPTERS:
            out.append(_finding(f"dormant_thread:{t.id}", "warning", "dormant_thread",
                                f"Plot thread '{t.name}' hasn't advanced in {gap} chapters (last touched ch {last}).",
                                chapter=cur, entity=t.id, fix={"type": "chapter", "chapter": cur},
                                suggestion="Touch this thread in the next chapter, or mark it resolved or dropped."))
        if t.target_chapter and cur > t.target_chapter:
            out.append(_finding(f"overdue_thread:{t.id}", "critical", "overdue_thread",
                                f"Plot thread '{t.name}' was due to resolve by ch {t.target_chapter} and is still open at ch {cur}.",
                                chapter=cur, entity=t.id, fix={"type": "chapter", "chapter": cur},
                                suggestion="Resolve it, drop it, or move its target chapter."))

    # Characters --------------------------------------------------------------
    for e in entries:
        if e.kind != "character":
            continue
        seen = appearances.get(e.id, [])
        role = (e.role or "").lower()
        facts = e.facts or {}
        if cur > 0 and role in ("protagonist", "antagonist") and not seen:
            out.append(_finding(f"never_appeared:{e.id}", "warning", "never_appeared",
                                f"{e.name} ({role}) hasn't appeared in any written chapter yet.",
                                entity=e.id, fix={"type": "codex", "id": e.id},
                                suggestion="Introduce them, or change their role."))
        elif seen and role not in ("minor", "") and cur - seen[-1] > ABSENT_CHARACTER_GAP_CHAPTERS:
            out.append(_finding(f"absent_character:{e.id}", "warning", "absent_character",
                                f"{e.name} hasn't appeared in {cur - seen[-1]} chapters (last: ch {seen[-1]}).",
                                chapter=cur, entity=e.id, fix={"type": "chapter", "chapter": cur},
                                suggestion="Reintroduce or reference them, or note the absence."))
        if role in ("protagonist", "antagonist") and not (facts.get("desire") or facts.get("internal_desire")):
            out.append(_finding(f"thin_character:{e.id}", "info", "thin_character",
                                f"{e.name} ({role}) has no desire recorded in the Codex.",
                                entity=e.id, fix={"type": "codex", "id": e.id},
                                suggestion="Add a 'desire' fact: what do they want that they can't say?"))

    # Codex facts contradicted by text (dead characters acting, lost items reappearing) ---
    for e in entries:
        facts = e.facts or {}
        status = str(facts.get("status", "")).strip().lower()
        if status not in DEAD_WORDS and status not in GONE_WORDS:
            continue
        since = next((_int(facts[k]) for k in _EVENT_CHAPTER_FACTS if k in facts and _int(facts[k])), None)
        seen = appearances.get(e.id, [])
        label = "dead" if status in DEAD_WORDS else status
        if since is not None:
            later = [n for n in seen if n > since]
            if later:
                first = later[0]
                kind = "dead_character_activity" if (e.kind == "character" and status in DEAD_WORDS) else "fact_contradiction"
                chs = ", ".join(f"ch {n}" for n in later)
                out.append(_finding(f"{kind}:{e.id}:status", "critical", kind,
                                    f"{e.name} is {label} since ch {since} (Codex), but appears in {chs}.",
                                    chapter=first, entity=e.id, fix={"type": "chapter", "chapter": first},
                                    suggestion="Cut the reference, make it a memory or flashback, or update the Codex."))
        elif e.kind == "character" and status in DEAD_WORDS and seen:
            out.append(_finding(f"dead_character_state:{e.id}", "warning", "dead_character_state",
                                f"{e.name} is marked {label} but still appears in the text (last ch {seen[-1]}).",
                                chapter=seen[-1], entity=e.id, fix={"type": "codex", "id": e.id},
                                suggestion="Add a 'died_chapter' fact so later appearances can be checked."))

    # Entity state machine: a non-active entity used later with no return in between -------
    timelines = entity_timelines(session, project_id, entries, chapters)
    for e in entries:
        tl = [ev for ev in timelines.get(e.id, []) if ev["chapter"] <= cur]
        facts_status = str((e.facts or {}).get("status", "")).strip().lower()
        if not tl or not _names(e) or e.kind not in STATE_KINDS:
            continue
        if facts_status in DEAD_WORDS or facts_status in GONE_WORDS:
            continue  # the Codex fact check above already covers this entity
        pat = _pattern(e)
        for n in appearances.get(e.id, []):
            if any(ev["chapter"] == n for ev in tl):
                continue  # a change or recovery in the same chapter: not decidable here
            cause = [ev for ev in tl if ev["chapter"] < n]
            if not cause or cause[-1]["state"] == "active":
                continue
            ev = cause[-1]
            state = ev["state"]
            spans = []
            if ev["source"] == "inferred":
                spans.append({"chapter": ev["chapter"], "quote": ev["quote"]})
            use = next((s for s in _sentences(next(c.text for c in in_scope if c.number == n)) if pat.search(s)), "")
            if use:
                spans.append({"chapter": n, "quote": use})
            origin = "from the text" if ev["source"] == "inferred" else "set by the author"
            out.append(_finding(
                f"state:{e.id}:{state}:{n}", "critical" if state in ("dead", "destroyed") else "warning",
                _STATE_KIND[state],
                f"{e.name} is {state} since ch {ev['chapter']} ({origin}), but is used in ch {n} "
                f"with no return or recovery in between.",
                chapter=n, entity=e.id, fix={"type": "chapter", "chapter": n}, spans=spans,
                suggestion="Show how they return or are recovered, or record a recovery state for the "
                           "chapter it happens in, or exempt this if the use is a memory or flashback."))
            break

    # Evidence-grounded findings from the Guardian's evidence pass (stored, verbatim spans) ---
    for g in session.exec(select(GuardianFinding).where(GuardianFinding.project_id == project_id)).all():
        last = max(g.chapter_a, g.chapter_b)
        if last > cur:
            continue
        out.append(_finding(g.key, g.severity, g.kind, g.message, chapter=last, entity=None,
                            fix={"type": "chapter", "chapter": last},
                            suggestion="Check the quoted passages; fix one of them or mark the change intentional.",
                            spans=list(g.spans or [])))

    # Chapter status vs text --------------------------------------------------
    for c in chapters:
        if c.status == "planned" and c.word_count > 0:
            out.append(_finding(f"status_drift:{c.id}", "info", "status_drift",
                                f"Chapter {c.number} has {c.word_count} words but is still marked planned.",
                                chapter=c.number, fix={"type": "chapter", "chapter": c.number},
                                suggestion="Mark it drafting or drafted."))
        elif c.status in ("drafted", "revising", "final") and c.word_count == 0:
            out.append(_finding(f"missing_text:{c.id}", "critical", "missing_text",
                                f"Chapter {c.number} is marked {c.status} but has no text.",
                                chapter=c.number, fix={"type": "chapter", "chapter": c.number},
                                suggestion="Write or restore the chapter, or correct its status."))

    out.sort(key=lambda f: (_SEVERITY_ORDER.get(f["severity"], 9), f["chapter"] or 0))
    return out


def exempt_keys(session: Session, project_id: str) -> set[str]:
    return set(session.exec(select(ContinuityExemption.finding_key)
                            .where(ContinuityExemption.project_id == project_id)).all())


def continuity_findings(session: Session, project_id: str, chapter: int | None = None) -> list[dict]:
    """Deterministic findings: [{"key", "severity": critical|warning|info, "kind", "message",
    "chapter", "entity", "spans"}], with author exemptions already removed. `spans` are
    verbatim quotes as [{"chapter": n, "quote": "..."}] (empty when a check has none).

    With `chapter`, checks run as of that chapter and only findings about it (or
    book-wide ones with no chapter) are returned.
    """
    found = all_findings(session, project_id, as_of=chapter)
    skip = exempt_keys(session, project_id)
    found = [f for f in found if f["key"] not in skip]
    if chapter is not None:
        found = [f for f in found if f["chapter"] in (chapter, None)]
    return found
