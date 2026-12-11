"""Beat adherence: does the drafted chapter follow its plan, and how far does it miss the word budget?

For each fixture chapter the pipeline plans the beats, drafts them one at a time and scores the result
with outline.check_beats (no model call). Run twice: N=1 (one draft per beat) and N=2 (best of two
drafts per beat). Reported per chapter and as means:

  coverage           share of each beat's content words that appear in its drafted segment
  |beat error|       mean absolute relative length error per beat, (words - budget) / budget
  |total error|      chapter words against the chapter target
"""

from __future__ import annotations

from ..fixtures import BEAT_CHAPTERS
from ..meter import Meter
from ..pipeline import run_chapter

SAMPLE_COUNTS = (1, 2)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 3) if xs else None


def run(meter: Meter) -> dict:
    rows = []
    summary: dict = {"chapters": len(BEAT_CHAPTERS)}
    for n in SAMPLE_COUNTS:
        per_chapter = []
        for chapter in BEAT_CHAPTERS:
            with meter.within(scope=f"N={n}/{chapter['title']}"):
                result = run_chapter(meter, chapter, samples=n)
            per_chapter.append(result)
            rows.append([n, chapter["title"], result["beats"], "yes" if result["fell_back"] else "no",
                         result["words"], result["target"], result["total_error"], result["mean_coverage"],
                         result["mean_abs_beat_error"], result["calls"]])
        summary[f"N={n} mean coverage"] = _mean([r["mean_coverage"] for r in per_chapter])
        summary[f"N={n} mean |beat error|"] = _mean([r["mean_abs_beat_error"] for r in per_chapter])
        summary[f"N={n} mean |total error|"] = _mean([abs(r["total_error"]) for r in per_chapter
                                                       if r["total_error"] is not None])
        summary[f"N={n} calls per chapter"] = _mean([r["calls"] for r in per_chapter])
        summary[f"N={n} plan fallbacks"] = sum(1 for r in per_chapter if r["fell_back"])
    return {
        "summary": summary,
        "columns": ["N", "chapter", "beats", "plan fallback", "words", "target", "total error",
                    "coverage", "|beat error|", "calls"],
        "rows": rows,
        "notes": [
            "N is drafts per beat; N=2 keeps the draft that scores higher on check_beats.",
            "A plan fallback means the planner returned no usable bullets, so the outline's beats were used.",
        ],
    }
