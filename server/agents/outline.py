"""Outline-controlled drafting: beats that carry word budgets, and a cheap check after drafting.

Method after DOC (Yang et al., arXiv 2212.10077) and LongWriter (arXiv 2408.07055): a long
text is written section by section, each section against a plan item and a length target,
rather than in one pass that drifts. Here the plan item is a beat and its target is a word
budget. The Scribe drafts beat by beat with its own budget in context. Afterwards check_beats()
scores, with no model call, how well each segment covers its beat and how far its length
missed the budget.

Beats are stored on the chapter as a list. Each item is either a plain string (the older
format, still accepted everywhere) or {"text": str, "words": int}.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from difflib import SequenceMatcher

from . import memory as mem

MIN_BUDGET = 40
_WORDS = re.compile(r"\(?\s*(?:~|about\s+|around\s+)?(\d{2,5})\s*(?:words?|w)\b\s*\)?", re.I)


def beat_items(beats: Iterable) -> list[dict]:
    """Normalise stored beats to [{"text", "words"}]. words is None when no budget was set."""
    out: list[dict] = []
    for b in beats or []:
        if isinstance(b, dict):
            text = str(b.get("text") or b.get("summary") or b.get("title") or "").strip()
            words = b.get("words")
        else:
            text, words = str(b or "").strip(), None
        if text:
            out.append({"text": text, "words": int(words) if words else None})
    return out


def parse_beats(lines: list[str]) -> list[dict]:
    """Parse planner bullets such as '- Tomas grafts the first branch (~400 words)'."""
    out = []
    for line in lines:
        m = _WORDS.search(line)
        words = int(m.group(1)) if m else None
        text = _WORDS.sub("", line).strip().strip(" |,:-–()[]{}").strip()
        if text:
            out.append({"text": text, "words": words})
    return out


def budgeted_beats(beats: Iterable, target_words: int) -> list[dict]:
    """Give every beat a word budget that adds up to the chapter target.

    Beats without a budget share what the others leave. Budgets are then scaled so the
    total matches target_words (never below MIN_BUDGET per beat).
    """
    items = beat_items(beats)
    if not items:
        return []
    target = max(1, int(target_words or 0)) if target_words else 0
    given = [it["words"] for it in items if it["words"]]
    if not target:
        target = sum(given) or MIN_BUDGET * len(items)
    missing = [it for it in items if not it["words"]]
    if missing:
        share = max(MIN_BUDGET, (target - sum(given)) // len(missing)) if target > sum(given) else MIN_BUDGET
        for it in missing:
            it["words"] = share
    total = sum(it["words"] for it in items)
    if total and abs(total - target) / target > 0.02:
        for it in items:
            it["words"] = max(MIN_BUDGET, round(it["words"] * target / total))
    return items


def beat_spec(index: int, count: int, item: dict) -> str:
    """The per-beat instruction the Scribe gets, with the beat and its budget in context."""
    words = item["words"] or MIN_BUDGET
    lo, hi = int(words * 0.8), int(words * 1.2)
    closing = " This is the last beat: bring the chapter to its close." if index == count - 1 else ""
    return (f"You are drafting beat {index + 1} of {count}, and only this beat:\n- {item['text']}\n"
            f"Length for this beat: about {words} words (between {lo} and {hi}).\n"
            "Continue straight on from the draft so far. Do not repeat it, summarise it, or start the next beat. "
            "Plain prose only: no headings, no notes, no state block." + closing)


def check_beats(items: list[dict], segments: list[str]) -> dict:
    """Cheap, deterministic check after drafting. No model call.

    coverage: share of the beat's content words that appear in its segment (0..1).
    error: signed relative length error, (words - budget) / budget.
    """
    rows = []
    for i, it in enumerate(items):
        seg = segments[i] if i < len(segments) else ""  # a beat with no segment scores zero
        budget = it["words"] or MIN_BUDGET
        words = len(seg.split())
        want = set(mem.tokens(it["text"]))
        have = set(mem.tokens(seg))
        if want:
            coverage = len(want & have) / len(want)
        else:  # nothing content-bearing to match: any written text counts, none does not
            coverage = 1.0 if seg.strip() else 0.0
        rows.append({"beat": i + 1, "text": it["text"], "budget": budget, "words": words,
                     "error": round((words - budget) / budget, 3), "coverage": round(coverage, 3)})
    n = len(rows) or 1
    return {
        "beats": rows,
        "words": sum(r["words"] for r in rows),
        "target_words": sum(r["budget"] for r in rows),  # every beat, so the total matches the plan
        "mean_coverage": round(sum(r["coverage"] for r in rows) / n, 3),
        "mean_abs_error": round(sum(abs(r["error"]) for r in rows) / n, 3),
    }




# ---- revisable plan -----------------------------------------------------------------
# After each beat the Scribe may re-plan what is still ahead: split a beat, merge two, or rewrite
# one. Beats already written are never touched. Budgets for the remaining beats are re-fitted so
# the whole chapter still lands on its target.

REPLAN_SYSTEM = ("You re-plan the remaining beats of a chapter while it is being drafted. Reply with the "
                 "revised remaining beats only, one per line as '- <beat> | ~<words> words'. You may split a "
                 "beat in two, merge two beats, or rewrite one. Reply KEEP if the plan still holds. Never "
                 "touch beats that are already written.")
MAX_BEATS = 12


def bullet_lines(text: str) -> list[str]:
    return [ln.strip()[1:].strip() for ln in (text or "").splitlines()
            if ln.strip().startswith(("-", "*")) and ln.strip()[1:].strip()]


def replan_prompt(items: list[dict], done: int, target: int, last_text: str) -> str:
    """The user message for a re-plan: the beat just written, the draft's end and the beats ahead."""
    written = sum((it["words"] or MIN_BUDGET) for it in items[:done])
    ahead = "\n".join(f"- {it['text']} | ~{it['words'] or MIN_BUDGET} words" for it in items[done:])
    return (f"## Beat just written\n- {items[done - 1]['text']}\n\n"
            f"## Draft so far (its end)\n...{last_text}\n\n"
            f"## Remaining beats\n{ahead}\n\n"
            f"## Budget\nChapter target about {target} words; about {written} already planned for written beats. "
            f"Fit the remaining beats into about {max(0, target - written)} words.")


def replan_remaining(items: list[dict], done: int, reply: str, target: int) -> tuple[list[dict], list[str]]:
    """Apply a re-plan. Returns (items, changes). Unchanged when the reply is KEEP, empty or
    would exceed MAX_BEATS. Beats [0, done) are copied through untouched."""
    lines = bullet_lines(reply)
    tail = parse_beats(lines) if lines else []
    if not tail or done >= len(items) or done + len(tail) > MAX_BEATS:
        return items, []
    fixed = items[:done]
    written = sum((it["words"] or MIN_BUDGET) for it in fixed)
    remaining_target = max(MIN_BUDGET * len(tail), int(target or 0) - written)
    tail = budgeted_beats(tail, remaining_target)
    old = [it["text"] for it in items[done:]]
    new = [it["text"] for it in tail]
    changes: list[str] = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, old, new).get_opcodes():
        if tag == "equal":
            continue
        was, now_ = "; ".join(old[i1:i2]), "; ".join(new[j1:j2])
        if tag == "delete":
            changes.append(f"dropped '{was}'")
        elif tag == "insert":
            changes.append(f"added '{now_}'")
        elif (i2 - i1, j2 - j1) == (1, 2):
            changes.append(f"split '{was}' into '{now_}'")
        elif (i2 - i1, j2 - j1) == (2, 1):
            changes.append(f"merged '{was}' into '{now_}'")
        else:
            changes.append(f"rewrote '{was}' as '{now_}'")
    if not changes:
        return items, []
    return fixed + tail, changes
