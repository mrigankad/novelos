"""Keyword and name checks in core/ match whole words (issue #3)."""

from types import SimpleNamespace

import pytest

from context_pack import _name_in_text
from continuity_engine import _is_dead_character, check_dead_characters_reappearing


def _char(**kw):
    return SimpleNamespace(**{"id": "c1", "full_name": "Iris Vale", "emotional_state": "", "notes": "",
                              "role": "", "last_appearance_chapter": 4, **kw})


@pytest.mark.parametrize("word", ["embodied", "studied", "remedied", "skilled", "deadline", "deadpan"])
def test_words_containing_a_death_word_are_not_deaths(word):
    char = _char(emotional_state=f"grounded, {word}, present", notes=word, role=word)
    assert not _is_dead_character(char)
    assert check_dead_characters_reappearing(SimpleNamespace(characters={"c1": char})) == []


@pytest.mark.parametrize("text", ["she died", "Dead.", "killed in the fire", "deceased"])
def test_real_deaths_still_count(text):
    char = _char(notes=text)
    assert _is_dead_character(char)
    assert check_dead_characters_reappearing(SimpleNamespace(characters={"c1": char}))


def test_missing_fields_are_not_deaths():
    assert not _is_dead_character(_char(emotional_state=None, notes=None, role=None))


@pytest.mark.parametrize("name,text,found", [
    ("Max", "the maximum load", False), ("Max", "Then Max's hand slipped.", True),
    ("iris vale", "Ask Iris Vale.", True), ("Dr. A.", "Dr. A. left", True), ("Max", None, False)])
def test_names_match_whole_words(name, text, found):
    assert _name_in_text(name, text) is found
