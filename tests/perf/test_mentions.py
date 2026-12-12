"""The continuity prefilter must agree exactly with running every entry's pattern.

Deterministic, no database: _Mentions is checked against _pattern(e).search on tricky names
(punctuation, Unicode, shared words, names with no word characters) and generated text.
"""

import random

import pytest
from sqlmodel import Session  # noqa: F401  (keeps the models import order the same as the app)

from server.models import CodexEntry
from server.services.continuity import _Mentions, _names, _pattern

NAMES = [
    ("character", "Iris Vale"), ("character", "Tomas Reed"), ("item", "The Pendant of Hale 3"),
    ("item", "The Ledger"), ("location", "Ember 12"), ("location", "Coldwater"),
    ("character", "O'Brien"), ("character", "Ünïcode Ñame"), ("item", "Straße Key"),
    ("location", "Street Market"), ("lore", "...dots..."), ("faction", "Mr. Jones"),
    ("character", "Iris"), ("item", "Iris Lantern"), ("character", "Al"),
    ("location", "Hale Marsh"),
]
TEXTS = [
    "Iris Vale walked the orchard. The Pendant of Hale 3 was gone.",
    "IRIS VALE and tomas reed met at COLDWATER.",
    "the pendant of hale 3, the ledger, ember 12 and ember 120",
    "O'Brien said the Straße Key was lost; the strasse key was not.",
    "Ünïcode Ñame returned. ünïcode ñame again.",
    "Walk down ſtreet market, not Street Market, past the ledger.",
    "Mr. Jones and Mr Jones, and mr. jones; also Iris.",
    "nothing here names anyone at all",
    "",
    "...dots... and more dots",
    "Hale Marsh is near Ember 12 and Iris Lantern.",
]


def _entry(kind: str, name: str, aliases=()) -> CodexEntry:
    return CodexEntry(kind=kind, name=name, aliases=list(aliases))


def _brute(entries, text):
    return [e.name for e in entries if _pattern(e).search(text)]


@pytest.mark.parametrize("text", TEXTS)
def test_prefilter_matches_brute_force_on_tricky_names(text):
    entries = [_entry(k, n) for k, n in NAMES]
    entries.append(_entry("character", "Thorne Lowe", aliases=["Thorne", "Lowe"]))
    entries.append(_entry("item", "Nameless", aliases=["~~"]))  # alias with no word characters
    mentions = _Mentions([e for e in entries if _names(e)])
    got = [e.name for e in mentions.matches(text)]
    want = _brute([e for e in entries if _names(e)], text)
    assert got == want


def test_prefilter_matches_brute_force_on_generated_text():
    rng = random.Random(99)
    vocab = "iris vale the pendant hale ledger ember tomas reed orchard lantern key coldwater".split()
    entries = [_entry("character", "Iris Vale"), _entry("item", "The Pendant of Hale 3"),
               _entry("item", "Ledger"), _entry("location", "Ember 12"), _entry("character", "Tomas Reed")]
    named = [e for e in entries if _names(e)]
    mentions = _Mentions(named)
    for _ in range(300):
        text = " ".join(rng.choice([*vocab, "Iris", "Vale", "12", "3", "of", ",", "."]) for _ in range(rng.randint(0, 25)))
        assert [e.id for e in mentions.matches(text)] == [e.id for e in named if _pattern(e).search(text)], text


def test_state_cues_are_unchanged_for_a_plain_death_sentence():
    from server.services.continuity import infer_states

    e = _entry("character", "Iris Vale")
    e.id = "iris"
    chapters = []

    class _Ch:
        def __init__(self, number, text):
            self.number, self.text = number, text

    chapters.append(_Ch(1, "Iris Vale was walking home. Iris Vale died at dawn in the orchard."))
    chapters.append(_Ch(2, "Iris Vale did not die, although she nearly did. Iris Vale returned."))
    out = infer_states([e], chapters)
    assert [(ev["state"], ev["chapter"]) for ev in out["iris"]] == [("dead", 1), ("active", 2)]
