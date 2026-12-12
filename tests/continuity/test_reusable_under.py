"""A stored scan stays valid, without crashing, when a Codex entry is added or removed."""

from server.services.continuity import _reusable_under

BOB = {"x": ("character", ("Bob",))}


def test_added_or_removed_entry_is_compared_by_its_one_known_side():
    for old, new in (({}, BOB), (BOB, {})):
        assert _reusable_under(old, new, "The orchard was quiet.", (), {}) is True
        assert _reusable_under(old, new, "Bob walked in.", (), {}) is False
