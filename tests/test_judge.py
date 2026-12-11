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


def _novel(n_paras: int, words: str = "word " * 80) -> str:
    return "\n\n".join(f"Paragraph {i}. {words}".strip() for i in range(n_paras))


def test_a_short_version_is_sent_whole():
    assert judge.excerpt(CUR, NEW) == CUR


def test_a_change_at_the_end_of_a_long_chapter_is_not_cut_off():
    current = _novel(60)
    proposed = current.replace("Paragraph 59.", "Paragraph 59 was rewritten entirely and tightened.")
    assert len(current) > judge.MAX_CHARS
    shown = judge.excerpt(proposed, current)
    assert "rewritten entirely" in shown
    assert "Paragraph 0." not in shown or "[... unchanged text omitted ...]" in shown
    assert len(shown) <= judge.MAX_CHARS + 200


def test_the_judge_sees_the_changed_paragraph_with_context_and_an_omission_marker():
    current = _novel(60)
    proposed = current.replace("Paragraph 30.", "Paragraph 30 changed here.")
    shown = judge.excerpt(proposed, current)
    assert "Paragraph 30 changed here." in shown
    assert "Paragraph 29." in shown and "Paragraph 31." in shown  # one paragraph of context
    assert "[... unchanged text omitted ...]" in shown
    assert "Paragraph 10." not in shown


def test_when_the_changes_exceed_the_budget_the_omission_is_stated():
    current = _novel(60)
    proposed = "\n\n".join(f"Changed {i}. " + "new " * 80 for i in range(60))
    shown = judge.excerpt(proposed, current)
    assert "not shown: over the length limit" in shown
    assert len(shown) <= judge.MAX_CHARS + 200


def test_a_pairwise_call_sends_the_changed_passage_not_just_the_head():
    current = _novel(60)
    proposed = current.replace("Paragraph 58.", "Paragraph 58 is the real revision.")
    seen = []

    def complete(system, user):
        seen.append(user)
        return "PREFER: A"

    judge.pairwise(complete, current, proposed, "v1")
    assert "Paragraph 58 is the real revision." in seen[0]


class _Row:
    def __init__(self):
        self.decision = None
        self.decided_at = None


class _Session:
    def __init__(self, row):
        self.row = row

    def exec(self, stmt):
        row = self.row

        class R:
            def first(self):
                return row
        return R()

    def add(self, obj):
        pass

    def commit(self):
        pass


def test_the_first_author_answer_is_the_one_recorded():
    row = _Row()
    s = _Session(row)
    judge.record_decision(s, "v1", "accept")
    first_at = row.decided_at
    assert row.decision == "accept" and first_at is not None
    judge.record_decision(s, "v1", "reject")
    assert row.decision == "accept" and row.decided_at is first_at
