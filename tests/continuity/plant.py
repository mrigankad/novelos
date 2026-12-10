"""A small seed manuscript and planted contradictions, shared by the tests and scripts/continuity_bench.py.

A plant sets up a fact in chapter 1 and contradicts it in a later chapter (its position). The seed
text itself is clean: no state changes, no negations, no timeline breaks, and each entity that a plant
uses appears only at its setup and its planted chapter, so the first later use is the planted one.
"""

from __future__ import annotations

from dataclasses import dataclass

SEED_CHAPTERS = [
    "Iris Vale woke before the frost and walked to the north orchard. Old Harlan was already there, "
    "pruning the grafting trees. Iris has grey eyes and a habit of squinting at the sky. Lena Vale came "
    "up the lane with bread, and the three of them ate on the low wall.",
    "The market in the valley opened late that week. Iris Vale sold three crates of pears and kept the "
    "change in a tin. Lena Vale counted the tin twice before she trusted it.",
    "Rain came down the ridge for two days. Iris Vale mended the shed roof while Lena Vale tallied the "
    "seed stock. Nobody came up from the valley road.",
    "In the spring the orchard woke slowly. Iris Vale walked the rows each morning and wrote the blossom "
    "counts in a ledger. Lena Vale hung washing between the plum trees.",
    "A letter arrived from the cooperative with new rules for the pickers. Iris Vale read it aloud at the "
    "table, and Lena Vale answered with a joke about the postmaster. They agreed to meet the buyers on "
    "Thursday.",
    "The buyers came on Thursday in two carts. Iris Vale bargained for an hour over the price of the pears. "
    "Lena Vale signed the receipt, and the carts rolled back down toward the valley before dusk.",
]

CODEX = [
    {"kind": "character", "name": "Iris Vale", "role": "protagonist"},
    {"kind": "character", "name": "Old Harlan", "role": "supporting"},
    {"kind": "character", "name": "Lena Vale", "role": "supporting"},
    {"kind": "character", "name": "Tomas", "role": "supporting"},
    {"kind": "item", "name": "brass compass", "role": ""},
    {"kind": "location", "name": "north orchard", "role": ""},
]

POSITIONS = {"early": 2, "middle": 4, "late": 6}


@dataclass(frozen=True)
class Plant:
    subtype: str
    entity: str
    entity_kind: str
    setup: str  # appended to chapter 1
    planted: str  # appended to the planted chapter
    claim_type: str  # character | timeline | place | object
    deterministic: bool  # the state machine is expected to catch it


PLANTS = [
    Plant("dead_return", "Old Harlan", "character",
          "Old Harlan died in the frost before dawn.",
          "Old Harlan walked the rows with a lantern.", "character", True),
    Plant("lost_object_return", "brass compass", "item",
          "The brass compass was lost in the flood.",
          "She turned the brass compass over in her palm.", "object", True),
    Plant("negated_fact", "Iris Vale", "character",
          "Iris Vale has grey eyes.",
          "Iris Vale does not have grey eyes; they have always been green.", "character", False),
    Plant("timeline", "the harvest", "timeline",
          "The harvest ended on the third day of frost.",
          "The harvest had not yet begun when the frost came.", "timeline", False),
    Plant("location_jump", "Tomas", "character",
          "Tomas stayed at the north orchard all morning.",
          "Tomas was already across the river in the market at the same hour.", "place", False),
]

DETERMINISTIC_SUBTYPES = tuple(p.subtype for p in PLANTS if p.deterministic)


def manuscript(plant: Plant | None, position: str = "") -> tuple[list[str], int | None]:
    """Chapter texts for one plant at one position (or the clean seed when plant is None)."""
    chapters = list(SEED_CHAPTERS)
    if plant is None:
        return chapters, None
    at = POSITIONS[position]
    chapters[0] = chapters[0] + " " + plant.setup
    chapters[at - 1] = chapters[at - 1] + " " + plant.planted
    return chapters, at


def build(client, plant: Plant | None, position: str = "", title: str = "Seed") -> tuple[str, int | None]:
    """Create a project through the API with the seed codex and chapters. Returns (project id, planted chapter)."""
    pid = client.post("/api/projects", json={"title": title, "genre": "Literary"}).json()["id"]
    for c in CODEX:
        client.post(f"/api/projects/{pid}/codex", json=c)
    texts, at = manuscript(plant, position)
    for i, text in enumerate(texts, 1):
        client.post(f"/api/projects/{pid}/chapters", json={"title": f"Chapter {i}", "text": text})
    return pid, at


def oracle_claims(plant: Plant | None, position: str = "") -> dict[int, list[dict]]:
    """What a perfect extractor would say per chapter, for the stub model in tests."""
    if plant is None:
        return {}
    _, at = manuscript(plant, position)
    return {
        1: [{"type": plant.claim_type, "subject": plant.entity, "claim": plant.setup, "quote": plant.setup}],
        at: [{"type": plant.claim_type, "subject": plant.entity, "claim": plant.planted, "quote": plant.planted}],
    }

def detected(finding: dict, plant: Plant, at: int) -> bool:
    """A finding counts for a plant when it points at the planted chapter and names the entity
    or quotes the planted sentence."""
    if finding.get("chapter") != at:
        return False
    if plant.entity.lower() in finding.get("message", "").lower():
        return True
    return any(s.get("chapter") == at and s.get("quote") == plant.planted for s in finding.get("spans", []))
