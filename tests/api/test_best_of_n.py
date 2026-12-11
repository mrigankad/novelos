"""Best-of-N drafting: N candidates per beat, a rerank, and the losing candidates kept as alternates."""

import re

import pytest
from sqlmodel import Session, select

from server import llm
from server.agents import runtime
from server.db import engine
from server.models import Chapter, ChapterVersion, Run

BEATS = [
    {"text": "Tomas grafts the first branch in the cold", "words": 40},
    {"text": "Iris finds the letter under the sink", "words": 40},
    {"text": "The river drops and the gate sticks", "words": 40},
]
STRONG = {
    1: "Tomas grafts the first branch while the cold bites his hands. The knife slips, then the scion takes.",
    2: "Iris finds the letter under the sink and reads the first line twice before she sits down.",
    3: "The river drops overnight and the gate sticks on its hinge.",
}
WEAK = "The weather changes and nothing else happens here at all today."


def set_candidates(pid, n):
    from server.models import Project
    with Session(engine()) as s:
        p = s.get(Project, pid)
        p.bible = {**(p.bible or {}), "draft_candidates": n}
        s.add(p)
        s.commit()


def scribe(pid):
    with Session(engine()) as s:
        return runtime.ensure_cast(s, pid)[1].id


@pytest.fixture(autouse=True)
def sync_jobs(monkeypatch):
    monkeypatch.setattr(runtime, "SYNC", True)
    monkeypatch.setenv("NOVEL_OS_NO_EMBED", "1")


def stub(monkeypatch, log, judge_reply="BEST: 2"):
    """Each beat gets two candidates: the first misses the beat, the second covers it.
    The judge is asked about every beat; its reply is judge_reply."""
    seen = {}

    def complete(session, system, user, *, agent=None, max_tokens=None):
        route = llm.Route("fake", "fake-1")
        if "extract canon facts" in system:
            return "- Iris has the letter", route, "fake-1"
        if "compare candidate passages" in system:
            log.append(("judge", user))
            return judge_reply, route, "fake-1"
        m = re.search(r"You are drafting beat (\d) of 3", user)
        if m:
            b = int(m.group(1))
            k = seen.get(b, 0)
            seen[b] = k + 1
            log.append(("draft", b))
            return (WEAK if k == 0 else STRONG[b]), route, "fake-1"
        return "Whole chapter prose.", route, "fake-1"

    monkeypatch.setattr(llm, "complete", complete)


def beat_chapter(pid):
    with Session(engine()) as s:
        s.add(Chapter(project_id=pid, number=1, title="Ch 1", target_words=120, beats=BEATS))
        s.commit()


def test_two_candidates_per_beat_keep_the_covering_one_and_store_the_rest(client, project, monkeypatch):
    pid = project["id"]
    beat_chapter(pid)
    set_candidates(pid, 2)  # the default, made explicit
    log = []
    stub(monkeypatch, log)
    run = runtime.run_task(pid, scribe(pid), "draft", 1)

    drafts = [x for x in log if x[0] == "draft"]
    judges = [x for x in log if x[0] == "judge"]
    assert len(drafts) == 6 and len(judges) == 3  # two candidates per beat, one judge call per beat

    text = client.get(f"/api/projects/{pid}/chapters/1").json()["text"]
    assert "scion takes" in text and "weather" not in text and "hinges" not in text

    with Session(engine()) as s:
        saved = s.get(Run, run.id).output
        assert [r["best"] for r in saved["rerank"]] == [2, 2, 2]
        assert saved["beat_report"]["mean_coverage"] > 0.5
        alts = s.exec(select(ChapterVersion).where(ChapterVersion.kind == "candidate")).all()
    assert len(alts) == 3 and all("weather" in a.text for a in alts)
    assert all("of draft" in a.note for a in alts)


def test_judge_cannot_pick_a_candidate_that_misses_the_beat(client, project, monkeypatch):
    pid = project["id"]
    beat_chapter(pid)
    set_candidates(pid, 2)
    stub(monkeypatch, [], judge_reply="BEST: 1")  # the judge prefers the weak one
    runtime.run_task(pid, scribe(pid), "draft", 1)
    text = client.get(f"/api/projects/{pid}/chapters/1").json()["text"]
    assert "weather" not in text and "scion takes" in text


def test_one_candidate_is_the_old_path_with_no_rerank_and_no_alternates(client, project, monkeypatch):
    pid = project["id"]
    beat_chapter(pid)
    set_candidates(pid, 1)
    log = []
    stub(monkeypatch, log)
    run = runtime.run_task(pid, scribe(pid), "draft", 1)
    assert [x[0] for x in log].count("judge") == 0
    assert len(log) == 3  # one call per beat; the first (weak) candidate is what gets used
    with Session(engine()) as s:
        assert "rerank" not in (s.get(Run, run.id).output or {})
        assert s.exec(select(ChapterVersion).where(ChapterVersion.kind == "candidate")).all() == []


def test_studio_setting_is_clamped(client, project):
    pid = project["id"]
    with Session(engine()) as s:
        assert runtime.candidate_count(s, pid) == 2  # default
    set_candidates(pid, 9)
    with Session(engine()) as s:
        assert runtime.candidate_count(s, pid) == 4
    set_candidates(pid, "junk")
    with Session(engine()) as s:
        assert runtime.candidate_count(s, pid) == 2
