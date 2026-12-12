"""Deterministic, prompt-aware stub for every model call.

Used by end-to-end tests and demos so the studio runs without a network or a key. It is only
reachable when explicitly configured: NOVEL_OS_LLM=fake forces it for every call, and a
connection or NOVEL_OS_LLM_PROVIDER set to "fake" selects it for that route. Auto-detection
never picks it.

Each reply is chosen from the markers in the system and user prompts (the same strings the
runtime's parsers expect), so the output is well-formed for the stage that asked:

  plan            SYNOPSIS / BEATS with word budgets
  draft (beat)    prose for one beat, starting with the beat's own text
  draft (chapter) prose plus a [SCRIBE_STATE_UPDATE] block
  edit / revise   [REVISED_CHAPTER] of the current text plus [EDITOR_STATE_UPDATE]
  replan          KEEP
  rerank judge    BEST: 1
  pairwise judge  PREFER: A
  check, voice    their report blocks
  suggest         a JSON array of verbatim quotes from the chapter
  extraction      bullet facts, or JSON arrays and objects where the stage wants JSON
  chat            a short plain reply
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator

FAKE_PROVIDER = "fake"
FAKE_MODEL = "fake-deterministic"

BEAT_TITLES = (
    "Set the scene and the stakes",
    "A complication surfaces",
    "The central character makes a choice",
    "Pressure builds toward a turn",
    "The chapter lands on a changed situation",
)

SENTENCES = (
    "The light came in low across the table and nobody reached for the lamp.",
    "She counted the steps to the door again, the way she always did when she was unsure.",
    "Outside, a cart rattled past and the sound faded before anyone spoke.",
    "He turned the letter over once, then folded it along the same crease.",
    "There was a smell of rain on the stone, and the street had gone quiet.",
    "Each answer raised two new questions, and neither of them was kind.",
    "The clock in the hall kept time for them both, patient and unhurried.",
    "They agreed to say nothing until morning, and both knew it would not hold.",
    "The old door was very heavy, and it groaned when she leaned on it.",
)

# Filler words the stub's editor cuts from a chapter.
FILLERS = ("very", "really", "quite")

FACT_LINES = (
    "The chapter fixes the setting and the time of day.",
    "A character makes a choice that cannot be undone within this chapter.",
    "A letter or object changes hands and is referred to later.",
)


def forced() -> bool:
    """True when NOVEL_OS_LLM selects the fake provider for every model call."""
    return os.environ.get("NOVEL_OS_LLM", "").strip().lower() == FAKE_PROVIDER


def reply(system: str, user: str) -> str:
    """The full text the fake model answers with for one prompt."""
    s, u = system or "", user or ""
    if "STAGE: adjudicate" in s:
        return _adjudicate(u)
    if "STAGE: extract" in s:
        return "[]"
    if "PREFER:" in s:  # pairwise judge (server/agents/judge.py)
        return "PREFER: A"
    if "BEST:" in s:  # candidate rerank judge (server/agents/rerank.py)
        return "BEST: 1"
    if "re-plan the remaining beats" in s:  # outline.REPLAN_SYSTEM
        return "KEEP"
    if "Plan this chapter." in u:
        return _plan(u)
    if "You are drafting beat" in u:
        return _beat(u)
    if "Write the full chapter prose now" in u:
        return _chapter(u)
    if "[REVISED_CHAPTER]" in u:
        return _revise(u)
    if "Check this chapter for continuity" in u:
        return _check()
    if "Assess this chapter's voice" in u:
        return _voice()
    if "Propose at most" in u:
        return _suggest(u)
    if "Codex extraction" in u or "candidate names" in u:
        return "[]"
    if "Split the question into" in s:  # research swarm planner
        return _queries(u)
    if "Return JSON only" in s:  # research swarm page extraction
        return "[]"
    if "Style Curator" in s:  # voice learn
        return json.dumps({"signature_moves": [], "never": [],
                           "style_guide": "Write in plain, concrete sentences. Keep the scene in view."})
    if "concepts" in s:  # marketing concepts
        return json.dumps({"concepts": []})
    if "score 1-10" in s:  # reflections (server/agents/reflect.py)
        return "\n".join(f"- [score {n}] A reflection on the chapter's pressure point {n}." for n in (7, 5, 3))
    if "extract canon facts" in s or "bulleted list" in s:
        return _facts(u)
    if "terse assistant" in s:
        return "OK"
    if "Recent conversation" in u:
        return "Noted. I have the chapter in view and will keep the author's rulings in mind."
    return "Noted. Here is a short reply from the stub model."


def chunks(text: str, size: int = 4) -> Iterator[str]:
    """Split a reply into word-sized chunks, the way a streaming provider would deliver it."""
    pieces = re.findall(r"\S+\s*|\s+", text)
    for i in range(0, len(pieces), size):
        yield "".join(pieces[i:i + size])


# ----------------------------------------------------------------- stages

def _last_target(u: str, default: int = 3000) -> int:
    hits = re.findall(r"about (\d{2,5}) words", u)
    return int(hits[-1]) if hits else default


def _plan(u: str) -> str:
    target = _last_target(u)
    each = max(40, target // len(BEAT_TITLES))
    beats = "\n".join(f"- {title} | ~{each} words" for title in BEAT_TITLES)
    return ("SYNOPSIS: The chapter moves the story forward. The stakes rise and a choice has to be made "
            "before the night is out.\n"
            f"BEATS:\n{beats}")


def _beat(u: str) -> str:
    m = re.search(r"and only this beat:\n- (.+)", u)
    beat = (m.group(1).strip() if m else "The chapter continues").rstrip(".")
    words = _last_target(u, default=120)
    body = [beat[:1].upper() + beat[1:] + "."]
    count = len(body[0].split())
    i = 0
    while count < words:
        sentence = SENTENCES[i % len(SENTENCES)]
        body.append(sentence)
        count += len(sentence.split())
        i += 1
    return " ".join(body)


def _chapter(u: str) -> str:
    target = _last_target(u, default=600)
    paras, count, i = [], 0, 0
    while count < min(target, 900):
        sentence = SENTENCES[i % len(SENTENCES)]
        paras.append(sentence)
        count += len(sentence.split())
        i += 1
    prose = "\n\n".join(" ".join(paras[k:k + 3]) for k in range(0, len(paras), 3))
    return (f"{prose}\n\n[SCRIBE_STATE_UPDATE]\n"
            "New_Information_Revealed:\n  - The chapter fixes the setting and the time of day.\n"
            "Key_Events:\n  - A choice is made under pressure.\n"
            "Foreshadowing_Planted:\n  - [None]\n[/SCRIBE_STATE_UPDATE]")


def _current_text(u: str) -> str:
    m = re.search(r"## Current chapter text\n(.*?)(?=\n## |\Z)", u, re.S)
    return m.group(1).strip() if m else ""


def _revise(u: str) -> str:
    text = _current_text(u)
    cut = 0
    for word in FILLERS:
        text, n = re.subn(rf"\b{word} ", "", text)
        cut += n
    notes = ["  - Kept every stated fact as it was"]
    if cut:
        notes.insert(0, f"  - Cut {cut} filler word{'s' if cut != 1 else ''}")
    return (f"[REVISED_CHAPTER]\n{text}\n[/REVISED_CHAPTER]\n"
            "[EDITOR_STATE_UPDATE]\nImprovements_Made:\n" + "\n".join(notes) + "\n[/EDITOR_STATE_UPDATE]")


def _check() -> str:
    return ("[CONTINUITY_REPORT]\nStatus: PASS\nCritical_Issues:\n  - [None]\nWarnings:\n  - [None]\n"
            "[/CONTINUITY_REPORT]\n[CONTINUITY_STATE_UPDATE]\n"
            "New_Facts_Established:\n  - The chapter fixes the setting and the time of day.\n"
            "[/CONTINUITY_STATE_UPDATE]")


def _voice() -> str:
    return ("[STYLE_STATE_UPDATE]\nConsistency_Score: 91%\nDrift_Detected:\n  - [None]\n"
            "[/STYLE_STATE_UPDATE]")


def _suggest(u: str) -> str:
    text = _current_text(u)
    out: list[dict] = []
    for piece in re.split(r"(?<=[.!?])\s+", text):
        if "\n" in piece:
            continue
        words = piece.split()
        if not 4 <= len(words) <= 40:
            continue
        replacement = " ".join(words[:-1]).rstrip(",;:") + ("." if piece.endswith(".") else "")
        if replacement == piece:
            continue
        out.append({"quote": piece, "replacement": replacement,
                    "reason": "Tighter phrasing.", "kind": "tighten"})
        if len(out) == 2:
            break
    return json.dumps(out)


def _adjudicate(u: str) -> str:
    seen: list[int] = []
    for n in re.findall(r"(?i)pair\s*(\d+)", u):
        if int(n) not in seen:
            seen.append(int(n))
    return json.dumps([{"pair": n, "conflict": False, "severity": "info", "kind": "character",
                        "message": "No contradiction between these claims.", "evidence": []} for n in seen])


def _queries(u: str) -> str:
    m = re.search(r"Question:\s*(.+)", u)
    question = (m.group(1).strip() if m else "the topic").rstrip("?")
    return json.dumps([f"{question} background", f"{question} primary sources"])


def _facts(u: str) -> str:
    # The prose follows the instruction, after a blank line; only the prose yields facts.
    prose = u.split("\n\n", 1)[1] if "\n\n" in u else u
    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+", prose) if len(x.split()) >= 6]
    lines = [f"- {x.rstrip('.')}." for x in sentences[:3]]
    return "\n".join(lines or [f"- {FACT_LINES[0]}"])
