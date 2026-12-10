"""Plant-and-detect benchmark, deterministic checks only: recall per subtype and per position,
and no false positives on the clean seed. The model pass is measured by scripts/continuity_bench.py."""

import pytest

from plant import DETERMINISTIC_SUBTYPES, PLANTS, POSITIONS, build, detected

STATE_KINDS = {"dead_character_activity", "absent_character_activity", "lost_object_activity"}


def _state_findings(client, pid):
    return [f for f in client.get(f"/api/projects/{pid}/continuity").json()["findings"]
            if f["kind"] in STATE_KINDS]


@pytest.mark.parametrize("position", list(POSITIONS))
@pytest.mark.parametrize("plant", [p for p in PLANTS if p.deterministic], ids=lambda p: p.subtype)
def test_deterministic_plants_are_detected(client, plant, position):
    pid, at = build(client, plant, position)
    assert any(detected(f, plant, at) for f in _state_findings(client, pid)), (plant.subtype, position)


def test_deterministic_recall_per_subtype_is_complete(client):
    recall = {}
    for plant in PLANTS:
        if not plant.deterministic:
            continue
        hits = 0
        for position in POSITIONS:
            pid, at = build(client, plant, position)
            hits += any(detected(f, plant, at) for f in _state_findings(client, pid))
        recall[plant.subtype] = hits / len(POSITIONS)
    assert set(recall) == set(DETERMINISTIC_SUBTYPES)
    assert all(v == 1.0 for v in recall.values()), recall


def test_clean_seed_has_no_state_false_positives(client):
    pid, _ = build(client, None)
    assert _state_findings(client, pid) == []


def test_non_deterministic_plants_are_left_to_the_model_pass(client):
    # The deterministic checks only read states; negation, timeline and location breaks need the model.
    for plant in PLANTS:
        if plant.deterministic:
            continue
        pid, at = build(client, plant, "early")
        assert not any(detected(f, plant, at) for f in _state_findings(client, pid)), plant.subtype
