"""Calibrated judge.

Two jobs. pairwise() asks a cheap model which of two versions of a chapter the author is more
likely to keep, and it is called when an agent proposes a revision. The verdict is stored with
the proposal (VersionDecision). When the author accepts or rejects, record_decision() stores that
too, so agreement() can say how often the judge and the author agreed. A judge the author never
checks is a guess; agreement() is how the studio finds out whether to trust it.

The two versions are shown in an order picked from the version id, so a judge that favours
the first slot does not look like taste.
"""

from __future__ import annotations

import hashlib
import re
from typing import Callable, Optional

from sqlmodel import Session, select

from .. import jobs
from ..models import VersionDecision
from ..models.base import now

PAIR_SYSTEM = ("You compare two versions of one chapter of a novel. Say which version the author is more likely "
               "to keep: the one that does what the revision note asks without flattening the author's voice, "
               "breaking facts or adding filler. Reply with one line only: PREFER: A or PREFER: B.")
MAX_CHARS = 6000  # per version, so the judge stays cheap
PROPOSED, CURRENT = "proposed", "current"


def _swap_for(seed: str) -> bool:
    return int(hashlib.sha1(seed.encode("utf-8")).hexdigest(), 16) % 2 == 1


def pairwise(complete: Callable[[str, str], str], current: str, proposed: str, seed: str) -> str:
    """Return "proposed", "current" or "" (no usable answer). complete(system, user) -> reply text."""
    if not (current or "").strip() or not (proposed or "").strip():
        return ""
    swap = _swap_for(seed)
    first, second = (proposed, current) if swap else (current, proposed)
    user = (f"## Version A\n{first[:MAX_CHARS]}\n\n## Version B\n{second[:MAX_CHARS]}\n\n"
            "Which version would the author keep? Reply: PREFER: A or PREFER: B.")
    try:
        reply = complete(PAIR_SYSTEM, user)
    except jobs.Cancelled:
        raise
    except Exception:  # noqa: BLE001 - a failed judge records no verdict; the proposal still stands
        return ""
    m = re.search(r"PREFER:\s*([AB])\b", reply or "", re.I)
    if not m:
        return ""
    picked_a = m.group(1).upper() == "A"
    return PROPOSED if picked_a == swap else CURRENT  # A is the proposal exactly when swap is set


def record_proposal(s: Session, project_id: str, chapter: int, version_id: str, agent_id: str,
                    judge_prefers: str) -> VersionDecision:
    row = VersionDecision(project_id=project_id, version_id=version_id, chapter=chapter, agent_id=agent_id,
                          judge_prefers=judge_prefers if judge_prefers in (PROPOSED, CURRENT) else "")
    s.add(row)
    s.commit()
    return row


def record_decision(s: Session, version_id: Optional[str], decision: str) -> None:
    """Store the author's answer. Only the first answer counts for a given proposal's decided_at."""
    if not version_id or decision not in ("accept", "reject"):
        return
    row = s.exec(select(VersionDecision).where(VersionDecision.version_id == version_id)).first()
    if row is None:
        return  # not a proposal the judge saw (autopilot, or made before this table existed)
    row.decision = decision
    row.decided_at = now()
    s.add(row)


def agreement(s: Session, project_id: str) -> dict:
    rows = list(s.exec(select(VersionDecision).where(VersionDecision.project_id == project_id)).all())
    decided = [r for r in rows if r.decision in ("accept", "reject")]
    judged = [r for r in decided if r.judge_prefers in (PROPOSED, CURRENT)]

    def agrees(r: VersionDecision) -> bool:
        return (r.judge_prefers == PROPOSED) == (r.decision == "accept")

    agree = [r for r in judged if agrees(r)]
    said_proposed = [r for r in judged if r.judge_prefers == PROPOSED]
    said_current = [r for r in judged if r.judge_prefers == CURRENT]

    def rate(xs: list, n: int) -> Optional[float]:
        return round(len(xs) / n, 3) if n else None

    return {
        "proposals": len(rows),
        "pending": len(rows) - len(decided),
        "decided": len(decided),
        "judged": len(judged),
        "agreements": len(agree),
        "agreement_rate": rate(agree, len(judged)),
        # when the judge backed the revision, how often the author accepted it; and the reverse
        "accepted_when_judge_proposed": rate([r for r in said_proposed if r.decision == "accept"], len(said_proposed)),
        "rejected_when_judge_kept_current": rate([r for r in said_current if r.decision == "reject"], len(said_current)),
    }
