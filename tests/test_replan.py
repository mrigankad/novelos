"""Revisable plan: pure re-plan rules. Past beats are never touched; budgets fit the target."""

from server.agents import outline

BEATS = [
    {"text": "Tomas grafts the first branch", "words": 400},
    {"text": "Iris finds the letter", "words": 300},
    {"text": "The river drops", "words": 300},
]


def total(items):
    return sum(it["words"] for it in items)


def test_keep_and_empty_replies_change_nothing():
    assert outline.replan_remaining(BEATS, 1, "KEEP", 1000) == (BEATS, [])
    assert outline.replan_remaining(BEATS, 1, "", 1000) == (BEATS, [])
    assert outline.replan_remaining(BEATS, 1, "I would not change anything.", 1000) == (BEATS, [])


def test_split_refits_the_remaining_budget_to_the_target():
    reply = ("- Iris finds the letter | ~200 words\n"
             "- Iris reads it aloud | ~200 words\n"
             "- The river drops | ~300 words\n")
    new, changes = outline.replan_remaining(BEATS, 1, reply, 1000)
    assert new[0] is BEATS[0]  # the written beat is the same object, untouched
    assert [it["text"] for it in new] == ["Tomas grafts the first branch", "Iris finds the letter",
                                          "Iris reads it aloud", "The river drops"]
    assert abs(sum(it["words"] for it in new[1:]) - (1000 - 400)) <= 3
    assert abs(total(new) - 1000) <= 3
    assert any(c.startswith("added") for c in changes)  # the original beat is kept, the new half is an insert


def test_merge_and_drop_and_add_are_described():
    merged, changes = outline.replan_remaining(BEATS, 1, "- Iris finds the letter and the river drops | ~500 words\n", 1000)
    assert len(merged) == 2 and merged[1]["words"] == 600
    assert any(c.startswith("merged") for c in changes)
    dropped, changes = outline.replan_remaining(BEATS, 1, "- The river drops | ~600 words\n", 1000)
    assert dropped[1]["text"] == "The river drops" and any(c.startswith("dropped") for c in changes)
    _added, changes = outline.replan_remaining(BEATS, 1, "- Iris finds the letter | ~200 words\n"
                                                        "- A storm | ~100 words\n- The river drops | ~200 words\n",
                                              1000)
    assert any(c.startswith("added") for c in changes)


def test_past_beats_survive_even_when_the_reply_tries_to_rewrite_them():
    reply = "- Something else entirely | ~100 words\n- The river drops | ~100 words\n"
    new, _ = outline.replan_remaining(BEATS, 2, reply, 1000)
    assert new[:2] == BEATS[:2]
    assert new[2]["text"] == "Something else entirely"


def test_a_plan_past_the_beat_cap_is_rejected():
    reply = "".join(f"- beat {i} | ~50 words\n" for i in range(outline.MAX_BEATS + 1))
    assert outline.replan_remaining(BEATS, 1, reply, 1000) == (BEATS, [])


def test_no_beats_left_means_nothing_to_replan():
    assert outline.replan_remaining(BEATS, 3, "- x | ~100 words\n", 1000) == (BEATS, [])


def test_prompt_names_the_beat_just_written_and_the_budget():
    p = outline.replan_prompt(BEATS, 1, 1000, "the cold bites")
    assert "Tomas grafts the first branch" in p.split("## Remaining beats")[0]
    assert "Iris finds the letter | ~300 words" in p and "about 600 words" in p
