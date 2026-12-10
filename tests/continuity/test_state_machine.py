"""Entity state machine: inferred and author states, reactivations, and clean controls."""

import pytest

from server.services.continuity import _sentences, state_cue


def _book(client, pid, codex, chapters):
    for c in codex:
        client.post(f"/api/projects/{pid}/codex", json=c)
    base = f"/api/projects/{pid}/chapters"
    for i, text in enumerate(chapters, 1):
        client.post(base, json={"title": f"Chapter {i}", "text": text})


def _state_findings(client, pid):
    out = client.get(f"/api/projects/{pid}/continuity").json()["findings"]
    return [f for f in out if f["kind"] in ("dead_character_activity", "absent_character_activity",
                                             "lost_object_activity")]


CHAR_HARLAN = {"kind": "character", "name": "Old Harlan", "role": "supporting"}
ITEM_COMPASS = {"kind": "item", "name": "brass compass", "role": ""}
CHAR_LENA = {"kind": "character", "name": "Lena Vale", "role": "supporting"}
CHAR_TOMAS = {"kind": "character", "name": "Tomas", "role": "supporting"}


def test_dead_character_used_later_is_flagged_with_verbatim_spans(client, project):
    pid = project["id"]
    _book(client, pid, [CHAR_HARLAN], [
        "The orchard was quiet. Old Harlan died in the frost before dawn.",
        "Morning came. Old Harlan walked the rows with a lantern.",
    ])
    found = _state_findings(client, pid)
    assert len(found) == 1
    f = found[0]
    assert f["kind"] == "dead_character_activity" and f["severity"] == "critical"
    assert f["chapter"] == 2
    texts = {1: "The orchard was quiet. Old Harlan died in the frost before dawn.",
             2: "Morning came. Old Harlan walked the rows with a lantern."}
    assert [s["chapter"] for s in f["spans"]] == [1, 2]
    for s in f["spans"]:
        assert s["quote"] in texts[s["chapter"]]


def test_lost_object_used_later_is_flagged(client, project):
    pid = project["id"]
    _book(client, pid, [ITEM_COMPASS], [
        "The brass compass was lost in the flood.",
        "She turned the brass compass over in her palm.",
    ])
    found = _state_findings(client, pid)
    assert len(found) == 1 and found[0]["kind"] == "lost_object_activity"
    assert found[0]["severity"] == "warning" and found[0]["chapter"] == 2


def test_lost_object_seeded_reactivation_is_clean(client, project):
    pid = project["id"]
    _book(client, pid, [ITEM_COMPASS], [
        "The brass compass was lost in the flood.",
        "She found the brass compass under the bridge.",  # recovery, not a new loss
        "She turned the brass compass over in her palm.",
    ])
    assert _state_findings(client, pid) == []


def test_character_who_returns_is_clean(client, project):
    pid = project["id"]
    _book(client, pid, [CHAR_LENA], [
        "Lena Vale left town for the coast before the frost.",
        "Lena returned to the orchard at dusk, tired and quiet.",
        "Lena Vale poured the tea and said nothing.",
    ])
    assert _state_findings(client, pid) == []


def test_absent_character_used_before_return_is_flagged(client, project):
    pid = project["id"]
    _book(client, pid, [CHAR_LENA], [
        "Lena Vale left town for the coast before the frost.",
        "Lena Vale poured the tea and said nothing.",
    ])
    found = _state_findings(client, pid)
    assert len(found) == 1 and found[0]["kind"] == "absent_character_activity"


@pytest.mark.parametrize("text", [
    "Old Harlan nearly died in the frost.",           # hedged: did not die
    "The body was found dead in the frost.",          # both cues: ambiguous
    "Old Harlan did not die in the frost.",           # negated
])
def test_hedged_or_ambiguous_sentences_set_no_state(client, project, text):
    pid = project["id"]
    _book(client, pid, [CHAR_HARLAN], [text, "Old Harlan walked the rows with a lantern."])
    assert _state_findings(client, pid) == []


def test_same_chapter_change_is_not_flagged(client, project):
    pid = project["id"]
    _book(client, pid, [ITEM_COMPASS], [
        "The brass compass was lost in the flood. She turned the brass compass over in her palm.",
    ])
    assert _state_findings(client, pid) == []


def test_clean_control_has_no_state_findings(client, project):
    pid = project["id"]
    _book(client, pid, [CHAR_HARLAN, ITEM_COMPASS, CHAR_LENA, CHAR_TOMAS], [
        "Old Harlan walked the rows. Tomas carried the brass compass.",
        "Lena Vale read the letter at the table. Old Harlan laughed at her.",
        "Tomas and Lena Vale walked to the north orchard with the brass compass.",
    ])
    assert _state_findings(client, pid) == []


def test_author_state_is_applied_and_author_recovery_clears_it(client, project):
    pid = project["id"]
    _book(client, pid, [CHAR_TOMAS], [
        "Tomas kept the gate.",
        "Tomas kept the gate again.",
        "Tomas kept the gate a third time.",
    ])
    tomas = client.get(f"/api/projects/{pid}/codex").json()
    tomas_id = next(e["id"] for e in tomas if e["name"] == "Tomas")
    r = client.post(f"/api/projects/{pid}/continuity/states",
                    json={"codex_entry_id": tomas_id, "state": "dead", "chapter": 1, "note": "drowned"})
    assert r.status_code == 201
    found = _state_findings(client, pid)
    assert found and found[0]["chapter"] == 2 and found[0]["spans"][0]["chapter"] == 2
    assert all(s["chapter"] != 1 or s["quote"] for s in found[0]["spans"])  # author note is not a quote
    # A recovery at chapter 2 clears chapter 3 (and chapter 2 is decided by the same-chapter rule).
    client.post(f"/api/projects/{pid}/continuity/states",
                json={"codex_entry_id": tomas_id, "state": "active", "chapter": 2, "note": "returned"})
    assert _state_findings(client, pid) == []


def test_state_report_lists_inferred_and_author_events(client, project):
    pid = project["id"]
    _book(client, pid, [ITEM_COMPASS], ["The brass compass was lost in the flood.", "Quiet day."])
    rep = client.get(f"/api/projects/{pid}/continuity/states").json()
    assert rep["events"][0]["source"] == "inferred" and rep["events"][0]["chapter"] == 1
    assert rep["current"][0]["state"] == "lost"


def test_state_cue_rules():
    assert state_cue("Harlan died in the frost.", "character") == "dead"
    assert state_cue("He was not destroyed.", "item") is None
    assert state_cue("She found the lost key.", "item") is None
    assert state_cue("The sword was destroyed in the fire.", "item") == "destroyed"
    assert state_cue("We were dead tired after the walk.", "character") is None
    assert state_cue("It rained all day.", "item") is None
    assert _sentences("One. Two!\nThree") == ["One.", "Two!", "Three"]
