"""Cost estimates. Only per-token billing gets a dollar figure.

core/model_catalog.py lists models but carries no prices, so the harness keeps its own table here.
These are hand-entered list prices in USD per million tokens (input, output). They are NOT checked
by the code: verify them against the provider's pricing page before quoting a number, or pass your
own table with --prices path/to/prices.json ({"model-prefix": [input, output], ...}).

Subscription providers (claude-cli, ollama-cloud) report tokens but no dollar figure: their cost is
the plan, not per call. The stub is free.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .providers import BILLING_FREE, BILLING_SUBSCRIPTION, BILLING_TOKENS

# Prefix match, longest prefix wins. Models without an entry get no estimate (shown as n/a).
LIST_PRICES_USD_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-sonnet-4": (3.00, 15.00),
}


def load_prices(path: Optional[str]) -> dict[str, tuple[float, float]]:
    prices = dict(LIST_PRICES_USD_PER_MTOK)
    if path:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        prices.update({k: (float(v[0]), float(v[1])) for k, v in raw.items()})
    return prices


def price_for(model: str, prices: Optional[dict[str, tuple[float, float]]] = None) -> Optional[tuple[float, float]]:
    table = LIST_PRICES_USD_PER_MTOK if prices is None else prices
    matches = [p for p in table if model.startswith(p)]
    return table[max(matches, key=len)] if matches else None


def estimate_cost(model: str, billing: str, input_tokens: int, output_tokens: int,
                  prices: Optional[dict[str, tuple[float, float]]] = None) -> Optional[float]:
    """USD estimate, 0.0 for free, None when there is no honest number (subscription or unknown price)."""
    if billing == BILLING_FREE:
        return 0.0
    if billing == BILLING_SUBSCRIPTION:
        return None
    if billing != BILLING_TOKENS:
        return None
    price = price_for(model, prices)
    if price is None:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 6)
