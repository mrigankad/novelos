"""The drafting pipeline the beat and cost suites run: plan the beats, then draft beat by beat.

It uses the production helpers in server/agents/outline.py (parse_beats, budgeted_beats, beat_spec,
check_beats) so the eval measures the code that ships. Only the two model calls are harness prompts,
and both carry an EVAL-ROLE marker so the stub can answer them.

N (beat samples) is how many drafts the Scribe writes for each beat. N=1 keeps the single draft.
N=2 keeps whichever of the two drafts scores higher on check_beats (coverage minus absolute budget
error). That is best-of-N selection with no extra model judgement.
"""

from __future__ import annotations

from server.agents import outline

from .meter import Meter

PLAN_SYSTEM = ("EVAL-ROLE: plan\nYou plan one chapter of a novel as beats. Reply with one bullet per beat, in order, "
               "each '- <beat> (~<words> words)'. The budgets must add up to the chapter target. Bullets only.")
DRAFT_SYSTEM = ("EVAL-ROLE: draft\nYou draft one chapter of a novel in plain prose, in the author's voice. "
                "Write only the beat you are given, and continue from the draft so far.")


def plan(meter: Meter, chapter: dict) -> tuple[list[dict], bool]:
    """Returns (beats with budgets, fell_back). fell_back is True when the planner gave no usable bullets
    and the outline's beats were used as they stood."""
    outline_lines = "\n".join(f"- {b}" for b in chapter["beats"])
    user = (f"## Synopsis\n{chapter['synopsis']}\n\n## Outline\n{outline_lines}\n\n"
            f"Chapter target about {chapter['target']} words.")
    reply = meter.complete(PLAN_SYSTEM, user)
    items = outline.parse_beats(outline.bullet_lines(reply))
    fell_back = not items
    if fell_back:
        items = [{"text": b, "words": None} for b in chapter["beats"]]
    return outline.budgeted_beats(items, chapter["target"]), fell_back


def _score(item: dict, text: str) -> float:
    row = outline.check_beats([item], [text])["beats"][0]
    return row["coverage"] - abs(row["error"])


def draft(meter: Meter, chapter: dict, items: list[dict], samples: int = 1) -> list[str]:
    segments: list[str] = []
    for i, item in enumerate(items):
        system = DRAFT_SYSTEM + "\n" + outline.beat_spec(i, len(items), item)
        so_far = " ".join(segments)
        tail = so_far[-400:] if so_far else "(the chapter opens here)"
        candidates = []
        for k in range(1, max(1, samples) + 1):
            user = (f"Attempt {k} of {max(1, samples)}.\n\n## Chapter\n{chapter['title']}\n\n"
                    f"## Draft so far (its end)\n{tail}")
            candidates.append(meter.complete(system, user))
        segments.append(max(candidates, key=lambda text: _score(item, text)))
    return segments


def run_chapter(meter: Meter, chapter: dict, samples: int = 1) -> dict:
    """Plan and draft one chapter, then score it with check_beats. Returns the scores and the call count."""
    before = len(meter.calls)
    items, fell_back = plan(meter, chapter)
    segments = draft(meter, chapter, items, samples)
    check = outline.check_beats(items, segments)
    target = chapter["target"]
    return {
        "beats": len(items),
        "fell_back": fell_back,
        "words": check["words"],
        "target": target,
        "total_error": round((check["words"] - target) / target, 3) if target else None,
        "mean_coverage": check["mean_coverage"],
        "mean_abs_beat_error": check["mean_abs_error"],
        "calls": len(meter.calls) - before,
    }
