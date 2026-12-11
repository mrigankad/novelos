"""Fixed inputs for the suites. Small, invented, and the same on every run so results compare across models."""

from __future__ import annotations

# ---- temporal memory: facts stated by chapter, with retcons that close an earlier fact ----------
# Each fact: key, chapter it is stated in, content, and retcon_of (the key it supersedes, which is
# closed at this chapter). A retcon's chapter is when the new fact becomes true.

TEMPORAL_FACTS: list[dict] = [
    {"key": "gate_blue", "chapter": 1, "content": "The orchard gate is painted blue."},
    {"key": "compass_pocket", "chapter": 1, "content": "Iris keeps the brass compass in her left coat pocket."},
    {"key": "frost_1", "chapter": 1, "content": "The frost came early to the north orchard that year."},
    {"key": "harlan_grafts", "chapter": 2, "content": "Old Harlan grafts the pear trees every spring."},
    {"key": "lena_valley", "chapter": 2, "content": "Lena lives in the valley house by the market."},
    {"key": "gate_red", "chapter": 3, "content": "The orchard gate was repainted red.", "retcon_of": "gate_blue"},
    {"key": "compass_lost", "chapter": 4, "content": "The brass compass was lost in the flood at the ford.",
     "retcon_of": "compass_pocket"},
    {"key": "tomas_carts", "chapter": 5, "content": "Tomas drives the buyers' carts down the ridge road."},
    {"key": "lena_north", "chapter": 5, "content": "Lena moved up to the north orchard cottage.",
     "retcon_of": "lena_valley"},
    {"key": "tomas_grafts", "chapter": 6, "content": "Tomas grafts the pear trees now that Old Harlan is gone.",
     "retcon_of": "harlan_grafts"},
]

# question, as_of chapter (None = the present), key of the fact that should answer it.
TEMPORAL_QUESTIONS: list[dict] = [
    {"q": "What colour is the orchard gate?", "as_of": 2, "gold": "gate_blue"},
    {"q": "What colour is the orchard gate?", "as_of": 3, "gold": "gate_red"},
    {"q": "What colour is the orchard gate?", "as_of": None, "gold": "gate_red"},
    {"q": "Where is the brass compass?", "as_of": 3, "gold": "compass_pocket"},
    {"q": "Where is the brass compass?", "as_of": 4, "gold": "compass_lost"},
    {"q": "Where is the brass compass now?", "as_of": None, "gold": "compass_lost"},
    {"q": "Where does Lena live?", "as_of": 2, "gold": "lena_valley"},
    {"q": "Where does Lena live?", "as_of": 5, "gold": "lena_north"},
    {"q": "Who grafts the pear trees?", "as_of": 4, "gold": "harlan_grafts"},
    {"q": "Who grafts the pear trees?", "as_of": 6, "gold": "tomas_grafts"},
    {"q": "Who grafts the pear trees?", "as_of": None, "gold": "tomas_grafts"},
    {"q": "Does Tomas drive the buyers' carts?", "as_of": 5, "gold": "tomas_carts"},
    # Paraphrases: no content word in common with the gold fact, so only a semantic ranker can find it.
    {"q": "What hue was the entrance?", "as_of": 2, "gold": "gate_blue", "paraphrase": True},
    {"q": "Who took over the pear work after the old man died?", "as_of": 6, "gold": "tomas_grafts",
     "paraphrase": True},
]

# ---- beat adherence and cost: a three chapter outline, targets in words -------------------------

BEAT_CHAPTERS: list[dict] = [
    {
        "title": "The flood",
        "synopsis": "Iris searches the flood silt for the compass her father left her.",
        "target": 360,
        "beats": [
            "Iris walks the ford at first light and finds the silt still wet",
            "She kneels, sifts the mud with her hands and finds a scrap of brass chain",
            "Old Harlan arrives with a lantern and tells her to stop digging",
        ],
    },
    {
        "title": "The market",
        "synopsis": "Lena and Iris sell the last pears and count the tin twice.",
        "target": 300,
        "beats": [
            "The buyers arrive at the market gate with empty carts",
            "Lena counts the coins in the tin and frowns at the total",
            "Iris agrees to a lower price so the carts can leave before dusk",
        ],
    },
    {
        "title": "The ridge road",
        "synopsis": "Tomas takes the carts up the ridge road in the rain.",
        "target": 420,
        "beats": [
            "Tomas loads the carts in the yard while the rain comes down",
            "The wheel of the second cart cracks on a stone in the ridge road",
            "He mends the wheel by lantern light and reaches the cottage at midnight",
            "Lena meets him at the door with a towel and a question about the pears",
        ],
    },
]

# ---- judge: a synthetic accept/reject history -----------------------------------------------------
# Cases are generated (see judge_cases) from base sentences with filler words added or removed. The
# author keeps the version without filler; a seeded share of labels is flipped to model an author who
# is not always consistent, so agreement can never be perfect.

JUDGE_BASE: list[str] = [
    "The gate stood open at the top of the lane and the wind moved through the plum trees.",
    "Iris counted the crates twice before she signed the receipt for the buyer.",
    "Harlan said nothing when the lantern went out, and the orchard went dark around them.",
    "Lena wrapped the bread in cloth and set it on the wall where the sun would reach it.",
    "The cart wheel gave a sharp crack and the whole load tipped toward the ditch.",
    "Rain ran off the shed roof in a thin line and pooled in the old stone trough.",
]
JUDGE_FILLERS: list[str] = ["very", "really", "quite", "just", "actually", "basically"]
JUDGE_CASES = 40
JUDGE_SEED = 7
JUDGE_NOISE = 0.15
