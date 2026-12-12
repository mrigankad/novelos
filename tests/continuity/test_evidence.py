"""Evidence-grounded Guardian: stage behaviour with a stub model that answers from the planted oracle.

The stub checks plumbing (extraction, pairing, verbatim gating, storage, the job endpoint). It does not
measure model recall; scripts/continuity_bench.py does that with real models.
"""

import json
import re
import time

import pytest
from plant import PLANTS, POSITIONS, build, detected, manuscript, oracle_claims
from sqlmodel import Session, select

from server import llm
from server.db import engine
from server.models import Run
from server.services import guardian_evidence as ge


def _sentence_number(user: str, quote: str) -> int:
    """The number the prompt gave this sentence, or 999 when the quote is not in the chapter."""
    for line in user.split("\n"):
        m = re.match(r"\[(\d+)\] (.*)$", line)
        if m and m.group(2).strip() == quote.strip():
            return int(m.group(1))
    return 999


def make_stub(oracle: dict, conflict: bool = True, bad_evidence: bool = False):
    """Answers as a perfect model would, from the oracle. Quotes become sentence numbers, as the prompts ask."""
    def fake(session, system, user, *, agent=None, max_tokens=None):
        if "STAGE: extract" in system:
            n = int(re.match(r"Chapter (\d+),", user).group(1))
            items = [{"type": c["type"], "subject": c["subject"], "claim": c["claim"],
                      "sentence": _sentence_number(user, c["quote"])} for c in oracle.get(n, [])]
            return json.dumps(items), None, "stub"
        if "STAGE: adjudicate" in system:
            parts = re.split(r"(?m)^PAIR (\d+)$", user)[1:]
            verdicts = []
            for num, body in zip(parts[::2], parts[1::2], strict=True):
                if not conflict:
                    verdicts.append({"pair": int(num), "conflict": False})
                    continue
                ca, ia = (int(x) for x in re.search(r"Sentence A \(chapter (\d+), sentence (\d+)\)", body).groups())
                cb, ib = (int(x) for x in re.search(r"Sentence B \(chapter (\d+), sentence (\d+)\)", body).groups())
                ev = [{"chapter": ca, "sentence": 999 if bad_evidence else ia}, {"chapter": cb, "sentence": ib}]
                verdicts.append({"pair": int(num), "conflict": True, "severity": "critical", "kind": "character",
                                 "message": "The two chapters contradict each other.", "evidence": ev})
            return json.dumps(verdicts), None, "stub"
        raise AssertionError("unexpected stage")
    return fake


def _run(pid, stub, monkeypatch):
    monkeypatch.setattr(llm, "complete", stub)
    with Session(engine()) as s:
        return ge.run_check(s, pid, "test-run", None)


@pytest.mark.parametrize("plant", PLANTS, ids=lambda p: p.subtype)
@pytest.mark.parametrize("position", list(POSITIONS))
def test_planted_contradiction_is_stored_with_verbatim_spans(client, monkeypatch, plant, position):
    pid, at = build(client, plant, position)
    result = _run(pid, make_stub(oracle_claims(plant, position)), monkeypatch)
    assert result["findings"] == 1 and result["dropped"] == 0
    found = [f for f in client.get(f"/api/projects/{pid}/continuity").json()["findings"]
             if f["kind"].startswith("evidence_")]
    assert len(found) == 1
    f = found[0]
    assert f["chapter"] == at and f["severity"] == "critical"
    texts, _ = manuscript(plant, position)
    spans = f["spans"]
    assert {s["chapter"] for s in spans} == {1, at}
    for s in spans:
        assert s["quote"] in texts[s["chapter"] - 1]  # verbatim in the cited chapter
    assert detected(f, plant, at)


def test_clean_seed_has_no_evidence_findings(client, monkeypatch):
    pid, _ = build(client, None)
    result = _run(pid, make_stub({}), monkeypatch)
    assert result["claims"] == 0 and result["pairs"] == 0 and result["findings"] == 0


def test_consistent_claims_are_not_paired(client, monkeypatch):
    plant = PLANTS[2]
    pid, at = build(client, plant, "early")
    oracle = {1: [{"type": "character", "subject": "Iris Vale", "claim": "has grey eyes", "quote": plant.setup}],
              at: [{"type": "character", "subject": "Iris Vale", "claim": "has grey eyes",
                    "quote": "Iris Vale has grey eyes."}]}
    # The same claim, and a second quote, are not a conflict and never reach the adjudicator.
    result = _run(pid, make_stub(oracle), monkeypatch)
    assert result["pairs"] == 0 and result["findings"] == 0


def test_adjudicator_can_clear_a_pair(client, monkeypatch):
    plant = PLANTS[2]
    pid, _ = build(client, plant, "middle")
    result = _run(pid, make_stub(oracle_claims(plant, "middle"), conflict=False), monkeypatch)
    assert result["pairs"] == 1 and result["findings"] == 0


def test_unverifiable_quotes_are_dropped(client, monkeypatch):
    plant = PLANTS[0]
    pid, _ = build(client, plant, "late")
    oracle = oracle_claims(plant, "late")
    oracle[3] = [{"type": "character", "subject": "Old Harlan", "claim": "flew to the moon",
                  "quote": "Old Harlan flew to the moon."}]  # not in chapter 3: dropped at extraction
    result = _run(pid, make_stub(oracle, bad_evidence=True), monkeypatch)
    assert result["claims"] == 2  # the fabricated claim never gets in
    assert result["pairs"] == 1
    assert result["findings"] == 0 and result["dropped"] == 1  # the adjudicator's fabricated evidence


def test_rerun_replaces_stored_findings(client, monkeypatch):
    plant = PLANTS[1]
    pid, _ = build(client, plant, "middle")
    assert _run(pid, make_stub(oracle_claims(plant, "middle")), monkeypatch)["findings"] == 1
    assert _run(pid, make_stub(oracle_claims(plant, "middle"), conflict=False), monkeypatch)["findings"] == 0
    assert not [f for f in client.get(f"/api/projects/{pid}/continuity").json()["findings"]
                if f["kind"].startswith("evidence_")]


def test_pair_claims_only_across_chapters_and_wording():
    a = {"type": "character", "subject": "Iris", "claim": "grey eyes", "quote": "q", "chapter": 1}
    b = {"type": "character", "subject": "iris ", "claim": "green eyes", "quote": "q", "chapter": 3}
    same_chapter = dict(b, chapter=1)
    same_words = dict(b, claim="grey eyes")
    assert ge.pair_claims([a, b]) == [(a, b)]
    assert ge.pair_claims([a, same_chapter]) == []
    assert ge.pair_claims([a, same_words]) == []


def test_job_endpoint_runs_the_pass_and_stores_findings(client, monkeypatch):
    plant = PLANTS[1]
    pid, at = build(client, plant, "early")
    monkeypatch.setattr(llm, "complete", make_stub(oracle_claims(plant, "early")))
    r = client.post(f"/api/projects/{pid}/continuity/evidence")
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    deadline = time.time() + 20
    status = "queued"
    while time.time() < deadline and status not in ("done", "failed"):
        time.sleep(0.1)
        with Session(engine()) as s:
            status = s.exec(select(Run).where(Run.id == run_id)).first().status
    assert status == "done"
    found = [f for f in client.get(f"/api/projects/{pid}/continuity").json()["findings"]
             if f["kind"].startswith("evidence_")]
    assert len(found) == 1 and found[0]["chapter"] == at

