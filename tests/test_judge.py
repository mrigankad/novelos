"""Pairwise judge: slot order is decided by the version id, and an unusable answer records nothing."""

from server.agents import judge

CUR = "Old text here, plain and short."
NEW = "New text here, tighter and clearer."


def answering(reply):
    seen = []

    def complete(system, user):
        seen.append(user)
        return reply(user) if callable(reply) else reply
    return complete, seen


def seeds_with_swap(value):
    return next(f"v{i}" for i in range(200) if judge._swap_for(f"v{i}") is value)


def test_the_judge_is_read_correctly_in_both_slot_orders():
    for swap in (False, True):
        seed = seeds_with_swap(swap)
        complete, _ = answering("PREFER: A")
        verdict = judge.pairwise(complete, CUR, NEW, seed)
        # with swap the proposal is in slot A; without it the current text is
        assert verdict == (judge.PROPOSED if swap else judge.CURRENT)
        complete, _ = answering("PREFER: B")
        assert judge.pairwise(complete, CUR, NEW, seed) == (judge.CURRENT if swap else judge.PROPOSED)


def test_each_version_is_shown_once_in_a_fixed_order_per_seed():
    complete, seen = answering("PREFER: A")
    judge.pairwise(complete, CUR, NEW, "v1")
    user = seen[0]
    a_part, b_part = user.split("## Version B")
    assert (CUR in a_part) != (NEW in a_part) and (CUR in b_part) != (NEW in b_part)


def test_no_usable_answer_gives_no_verdict():
    assert judge.pairwise(answering("I cannot decide.")[0], CUR, NEW, "v1") == ""
    assert judge.pairwise(answering("PREFER: C")[0], CUR, NEW, "v1") == ""


def test_a_failing_judge_gives_no_verdict_and_an_empty_side_is_skipped():
    def boom(system, user):
        raise RuntimeError("model down")
    assert judge.pairwise(boom, CUR, NEW, "v1") == ""
    complete, seen = answering("PREFER: A")
    assert judge.pairwise(complete, "", NEW, "v1") == "" and seen == []
