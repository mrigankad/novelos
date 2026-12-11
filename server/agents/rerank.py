"""Best-of-N reranking for drafted beats.

The Scribe writes N candidates for one beat. Each candidate gets a deterministic score
(how much of the beat it covers, how far it missed the word budget, whether it brings
back an entity the author has put out of play). The deterministic score decides the
winner. One cheap judge call sees the recalled memory facts, the entity states and all
candidates and names one; that vote only breaks ties. It is honoured only when the voted
candidate is within JUDGE_MARGIN of the top deterministic score AND has the fewest state
violations of all candidates. A judge that fails, answers badly, or picks a candidate
outside those limits changes nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from .. import jobs
from . import memory as mem

NON_ACTIVE = frozenset({"lost", "destroyed", "dead", "absent"})
JUDGE_SYSTEM = ("You compare candidate passages from a novel against the story facts and the state of "
                "each character or item. Pick the candidate that best covers the beat, respects the facts "
                "and keeps everyone in the state they are in. Reply with one line only: BEST: <number>.")
JUDGE_MARGIN = 0.05  # the judge may only pick a candidate scoring this close to the best one
VIOLATION_PENALTY = 0.15
MAX_JUDGE_CHARS = 2400  # per candidate, so the judge call stays cheap


@dataclass
class Scored:
    index: int
    coverage: float
    length_error: float
    violations: list[str]
    judge_vote: bool
    total: float


def coverage(beat_text: str, segment: str) -> float:
    want = set(mem.tokens(beat_text))
    if not want:  # nothing content-bearing to match: any written text counts
        return 1.0 if segment.strip() else 0.0
    return len(want & set(mem.tokens(segment))) / len(want)


def state_violations(beat_text: str, segment: str, states: Sequence[tuple[str, str]]) -> list[str]:
    """Names in a non-active state that the segment uses although the beat does not mention them."""
    low_seg, low_beat = segment.lower(), beat_text.lower()
    out = []
    for name, state in states:
        if state not in NON_ACTIVE or not name:
            continue
        needle = name.lower()
        if re.search(r"\b" + re.escape(needle) + r"\b", low_seg) and not re.search(
                r"\b" + re.escape(needle) + r"\b", low_beat):
            out.append(f"{name} is {state}")
    return out


def judge_prompt(beat_text: str, facts: Sequence[str], states: Sequence[tuple[str, str]],
                 candidates: Sequence[str]) -> str:
    fact_lines = "\n".join(f"- {f}" for f in facts[:8]) or "- (none recorded)"
    state_lines = "\n".join(f"- {n}: {s}" for n, s in states[:20]) or "- (none recorded)"
    cands = "\n\n".join(f"### Candidate {i + 1}\n{c[:MAX_JUDGE_CHARS]}" for i, c in enumerate(candidates))
    return (f"## Beat\n{beat_text}\n\n## Story facts\n{fact_lines}\n\n## Entity states\n{state_lines}\n\n"
            f"## Candidates\n{cands}\n\nWhich candidate is best? Reply: BEST: <number 1-{len(candidates)}>")


def parse_vote(reply: str, n: int) -> Optional[int]:
    m = re.search(r"BEST:\s*(\d+)", reply or "", re.I)
    if not m:
        return None
    k = int(m.group(1))
    return k - 1 if 1 <= k <= n else None


def rerank(beat_text: str, budget: int, candidates: Sequence[str], *,
           facts: Sequence[str] = (), states: Sequence[tuple[str, str]] = (),
           judge: Optional[Callable[[str, str], str]] = None) -> tuple[int, list[Scored]]:
    """Return (index of the best candidate, scored list in candidate order).

    judge(system, user) -> reply text. None skips the model call entirely.
    """
    n = len(candidates)
    if n == 0:
        raise ValueError("rerank needs at least one candidate")
    vote = None
    if judge is not None and n > 1:
        try:
            vote = parse_vote(judge(JUDGE_SYSTEM, judge_prompt(beat_text, facts, states, candidates)), n)
        except jobs.Cancelled:
            raise
        except Exception:  # noqa: BLE001 - a failed judge must not sink the draft
            vote = None
    scored: list[Scored] = []
    for i, seg in enumerate(candidates):
        cov = coverage(beat_text, seg)
        err = (len(seg.split()) - budget) / budget if budget else 0.0
        viol = state_violations(beat_text, seg, states)
        total = 0.6 * cov + 0.2 * (1 - min(1.0, abs(err))) - VIOLATION_PENALTY * len(viol)
        scored.append(Scored(i, round(cov, 3), round(err, 3), viol, False, round(total, 4)))
    top = max(x.total for x in scored)
    fewest = min(len(x.violations) for x in scored)
    best = max(scored, key=lambda x: (x.total, -x.index))
    if vote is not None:
        voted = scored[vote]
        if voted.total >= top - JUDGE_MARGIN and len(voted.violations) == fewest:
            voted.judge_vote = True
            best = voted
    return best.index, scored
