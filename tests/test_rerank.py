"""Best-of-N reranking: deterministic scores, state violations and the judge's vote."""

from server.agents import rerank

BEAT = "Tomas grafts the first branch in the cold"
GOOD = "Tomas grafts the first branch while the cold bites his hands and the scion takes."
WEAK = "The weather changes and nothing else happens here at all today."


def test_the_candidate_that_covers_the_beat_wins():
    best, scored = rerank.rerank(BEAT, 20, [WEAK, GOOD])
    assert best == 1
    assert scored[1].coverage > scored[0].coverage


def test_a_dead_character_brought_back_is_penalised():
    back = "Mara walks in and Tomas grafts the first branch in the cold."
    fine = "Tomas grafts the first branch in the cold, alone with the frost."
    states = [("Mara", "dead")]
    best, scored = rerank.rerank(BEAT, 14, [back, fine], states=states)
    assert scored[0].violations == ["Mara is dead"] and scored[1].violations == []
    assert best == 1


def test_a_beat_that_names_the_entity_is_not_a_violation():
    text = "Mara is dead and Tomas grafts the first branch in the cold."
    assert rerank.state_violations("Mara dies and Tomas grafts", text, [("Mara", "dead")]) == []


def test_judge_vote_breaks_a_near_tie_but_cannot_override_coverage():
    a = "Tomas grafts the first branch in the cold air quickly."
    b = "Tomas grafts the first branch in the cold air quietly."
    calls = []

    def judge(system, user):
        calls.append((system, user))
        return "BEST: 2"

    best, scored = rerank.rerank(BEAT, 10, [a, b], judge=judge)
    assert best == 1 and scored[1].judge_vote is True
    assert len(calls) == 1 and "## Candidates" in calls[0][1] and "Candidate 2" in calls[0][1]

    # a judge cannot prefer a candidate that misses the beat entirely
    best, _ = rerank.rerank(BEAT, 10, [GOOD, WEAK], judge=lambda s, u: "BEST: 2")
    assert best == 0


def test_a_failing_or_garbled_judge_changes_nothing():
    def boom(system, user):
        raise RuntimeError("model down")

    best, _ = rerank.rerank(BEAT, 20, [WEAK, GOOD], judge=boom)
    assert best == 1
    best, scored = rerank.rerank(BEAT, 20, [WEAK, GOOD], judge=lambda s, u: "I think the second one")
    assert best == 1 and not any(x.judge_vote for x in scored)


def test_parse_vote_only_accepts_listed_candidates():
    assert rerank.parse_vote("BEST: 2", 3) == 1
    assert rerank.parse_vote("best: 9", 3) is None
    assert rerank.parse_vote("", 3) is None


def test_the_judge_cannot_pick_a_candidate_with_more_state_violations():
    back = "Mara walks in and Tomas grafts the first branch in the cold."
    fine = "Tomas grafts the first branch in the cold, alone with the frost."
    states = [("Mara", "dead")]
    # the judge prefers the violating candidate, even though it may score close on coverage
    best, scored = rerank.rerank(BEAT, 14, [back, fine], states=states, judge=lambda s, u: "BEST: 1")
    assert best == 1
    assert not any(x.judge_vote for x in scored)


def test_the_judge_cannot_override_a_clearly_better_candidate():
    # GOOD covers the beat; WEAK does not. Even a unanimous judge vote for WEAK is ignored.
    best, scored = rerank.rerank(BEAT, 20, [GOOD, WEAK], judge=lambda s, u: "BEST: 2")
    assert best == 0
    assert scored[1].judge_vote is False


def test_the_judge_vote_is_only_a_tie_break_within_the_margin():
    assert rerank.JUDGE_MARGIN == 0.05
    a = "Tomas grafts the first branch in the cold air quickly."
    b = "Tomas grafts the first branch in the cold air quietly."
    # equal deterministic scores: the vote decides
    best, scored = rerank.rerank(BEAT, 10, [a, b], judge=lambda s, u: "BEST: 2")
    assert scored[0].total == scored[1].total
    assert best == 1 and scored[1].judge_vote is True
    # a candidate scoring well outside the margin below the top cannot be picked by the vote
    far = "Tomas grafts the first branch in the cold air quickly and then keeps going on and on about nothing."
    best, scored = rerank.rerank(BEAT, 10, [a, far], judge=lambda s, u: "BEST: 2")
    assert scored[0].total - scored[1].total > rerank.JUDGE_MARGIN
    assert best == 0 and scored[1].judge_vote is False
