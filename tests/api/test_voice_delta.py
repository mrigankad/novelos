"""Burrows' Delta: the pure measure, and the voice endpoint that exposes it."""

import random

from server.voice.analyze import burrows_delta

FUNC = ("the a and of to in it was he she that with but on for as had they not at his her i there "
        "which when then so").split()
CONTENT = "orchard river glass frost apple branch cold garden wind stone".split()


def prose(n, seed):
    rng = random.Random(seed)
    return " ".join(rng.choice(FUNC * 3 + CONTENT) for _ in range(n))


def alien(n, seed):
    rng = random.Random(seed)
    return " ".join(rng.choice(["zebra", "quantum", "ledger", "vortex"]) for _ in range(n))


def test_a_chapter_in_the_authors_habits_scores_lower_than_an_alien_one():
    ref = prose(4000, 1)
    same = burrows_delta(ref, prose(1200, 2))
    other = burrows_delta(ref, alien(1200, 3))
    assert same["delta"] is not None and other["delta"] is not None
    assert same["delta"] < other["delta"]
    assert same["label"] == "Close to your voice" and other["label"] == "Far from your voice"
    assert same["reference_chunks"] == 8 and same["mfw"] > 0


def test_identical_text_is_very_close():
    ref = prose(3000, 4)
    assert burrows_delta(ref, ref)["delta"] < 0.9


def test_too_little_text_says_why_instead_of_guessing():
    short = burrows_delta(prose(300, 5), prose(50, 6))
    assert short["delta"] is None and "1,000 words" in short["reason"]
    short_chapter = burrows_delta(prose(4000, 9), prose(400, 10))
    assert short_chapter["delta"] is None and "1,000 words" in short_chapter["reason"]
    thin = burrows_delta(prose(900, 7), prose(1200, 8))
    assert thin["delta"] is None and "1,500 words" in thin["reason"]


def test_labels_follow_the_bands():
    from server.voice.analyze import _delta_label
    assert [_delta_label(v) for v in (0.5, 1.0, 1.5, 2.5)] == [
        "Close to your voice", "Mostly your voice", "Drifting from your voice", "Far from your voice"]


def _chapter(pid, n, text):
    from sqlmodel import Session

    from server.db import engine
    from server.models import Chapter
    with Session(engine()) as s:
        s.add(Chapter(project_id=pid, number=n, text=text, word_count=len(text.split())))
        s.commit()


def test_delta_endpoint(client, project):
    pid = project["id"]
    assert client.get(f"/api/projects/{pid}/voice/delta", params={"chapter": 1}).status_code == 400
    client.post(f"/api/projects/{pid}/voice/samples", json={"text": prose(4000, 9)})
    _chapter(pid, 1, prose(1200, 10))
    _chapter(pid, 2, "")
    body = client.get(f"/api/projects/{pid}/voice/delta", params={"chapter": 1}).json()
    assert body["chapter"] == 1 and body["delta"] is not None and body["label"]
    assert client.get(f"/api/projects/{pid}/voice/delta", params={"chapter": 2}).status_code == 400
    assert client.get(f"/api/projects/{pid}/voice/delta", params={"chapter": 99}).status_code == 404


def test_the_chapter_length_and_a_confidence_label_come_back_with_the_score():
    ref = prose(4000, 11)
    short = burrows_delta(ref, prose(1200, 12))
    assert short["words"] == 1200 and short["confidence"] == "low"
    long = burrows_delta(ref, prose(2200, 13))
    assert long["words"] == 2200 and long["confidence"] == "ok"
    unscored = burrows_delta(ref, prose(300, 14))
    assert unscored["delta"] is None and unscored["confidence"] is None
