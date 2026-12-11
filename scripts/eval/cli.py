"""Command line: python -m scripts.eval --suite all --provider stub --out eval/results

One model per run. Passing several models (comma separated) writes one JSON and one Markdown file each.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from typing import Optional

from .meter import Meter
from .pricing import estimate_cost, load_prices
from .providers import REGISTRY, make_provider
from .report import write_run
from .suites import run_suite, suite_names


def resolve_suites(spec: str) -> list[str]:
    names = suite_names()
    if spec in ("", "all"):
        return names
    chosen = [s.strip() for s in spec.split(",") if s.strip()]
    unknown = [s for s in chosen if s not in names]
    if unknown:
        raise SystemExit(f"unknown suite(s): {', '.join(unknown)}; choose from all, {', '.join(names)}")
    return chosen


def run_all(provider, suites: list[str], prices: Optional[dict] = None) -> dict:
    meter = Meter(provider, prices)
    started = dt.datetime.now(dt.timezone.utc)
    results = {name: run_suite(name, meter) for name in suites}
    totals = meter.totals()
    cost = 0.0
    unpriced = False
    for c in meter.calls:
        est = estimate_cost(c.model, provider.billing, c.input_tokens, c.output_tokens, prices)
        if est is None:
            unpriced = True
        else:
            cost += est
    safe_model = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in provider.model) or "default"
    return {
        "run_id": f"{started:%Y%m%d-%H%M%S}-{provider.name}-{safe_model}",
        "started_at": started.isoformat(timespec="seconds"),
        "provider": provider.name,
        "model": provider.model,
        "billing": provider.billing,
        "suites": results,
        "totals": {**totals, "estimated_usd": None if unpriced and not cost else round(cost, 6),
                   "cost_complete": not unpriced},
    }


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scripts.eval", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--suite", default="all", help=f"all, or comma list of: {', '.join(suite_names())}")
    ap.add_argument("--provider", required=True, choices=sorted(REGISTRY))
    ap.add_argument("--model", default="", help="model name; comma separate for several runs")
    ap.add_argument("--out", default="eval/results", help="directory for the JSON and Markdown files")
    ap.add_argument("--prices", default=None, help="optional JSON file overriding the price table")
    args = ap.parse_args(argv)

    suites = resolve_suites(args.suite)
    prices = load_prices(args.prices)
    models = [m.strip() for m in args.model.split(",")] if args.model else [""]
    status = 0
    for model in models:
        provider = make_provider(args.provider, model)
        run = run_all(provider, suites, prices)
        json_path, md_path = write_run(args.out, run)
        print(md_path.read_text(encoding="utf-8"))
        print(f"wrote {json_path}\nwrote {md_path}")
        if any(r.get("error") for r in run["suites"].values()):
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
