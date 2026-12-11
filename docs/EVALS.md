# Evals

`scripts/eval/` measures the agent layer with five suites. Each run writes a JSON record and a
Markdown report. The harness lives in Python only and does not depend on the web app.

```
python -m scripts.eval --suite all --provider stub --out eval/results
python -m scripts.eval --suite continuity,judge --provider claude-cli --model claude-haiku-4-5 --out eval/results
python -m scripts.eval --suite all --provider ollama-cloud --model gpt-oss:120b-cloud --out eval/results
```

`--suite` takes `all` or a comma list of `continuity`, `temporal_memory`, `beat_adherence`, `judge`,
`cost`. `--model` takes one name, or several separated by commas for one run per model. `--prices`
takes a JSON file that overrides the price table (see Cost).

## Providers

| `--provider` | What it runs | Billing |
|---|---|---|
| `stub` | A deterministic responder in `scripts/eval/providers.py`. No network. For CI and for testing the harness. | free |
| `ollama-cloud` | The existing Ollama client (`core.llm_client`, provider `ollama`). The model name must end in `-cloud`, so the local daemon forwards the call to Ollama Cloud. Nothing is downloaded. | subscription |
| `claude-cli` | The `claude_cli` backend, which uses the local `claude` login. No API key. | subscription |

The stub is not a measurement of any model. Its numbers prove the plumbing: it plans by echoing the
outline, drafts beats to alternating lengths (0.7x and 1.05x) so best-of-2 has a choice, judges by fewer
filler words, and answers the Guardian with no findings. A stub run's report says so at the top.

Other branches can add a provider without touching the suites:

```python
from scripts.eval.providers import register_provider
register_provider("my-fake", lambda model: MyProvider(model))
```

A provider has `name`, `model`, `billing` (`per-token`, `subscription` or `free`) and
`complete(system, user, max_tokens=None) -> Reply(text, input_tokens, output_tokens)`. Tokens may be
`None`; the meter then estimates them at about four characters per token and marks the call estimated.

## Suites

**continuity** reuses `scripts/continuity_bench.py` and `tests/continuity/plant.py`. It plants five
kinds of contradiction at early, middle and late positions, plus a clean seed. Deterministic checks
are scored on the subtypes they are built for; the Guardian's model pass on all of them.
Recall is the share of planted manuscripts where a finding points at the planted chapter and names the
entity or quotes the sentence. Precision is the share of all findings (planted and clean manuscripts)
that match a plant. Every Guardian call goes through the meter.

**temporal_memory** loads a fixture book (`scripts/eval/fixtures.py`) into `server.agents.memory` with
four retcons, then asks `memory.recall(..., as_of=N)` twelve lexical questions and two paraphrase questions. Exact match is
whether the top-ranked memory is the gold fact. Paraphrase questions share no content word with the fact
and are reported separately, since they show the limit of lexical ranking. `leaks` counts recalled memories
that were not valid at chapter N, which should always be zero. No model is called.

**beat_adherence** plans each of three fixture chapters into beats with budgets (`outline.parse_beats`,
`budgeted_beats`), drafts beat by beat (`beat_spec`), and scores with `outline.check_beats`. It runs
N=1 (one draft per beat) and N=2 (two drafts, keep the one that scores higher on coverage minus
absolute budget error). It reports coverage, mean absolute beat error, total error against the chapter
target, and calls per chapter.

**judge** builds forty synthetic proposals from base sentences. Half remove filler from the current text
and half add it. The synthetic author keeps the clean version, with fifteen percent of labels flipped on
purpose so the history is not trivially solvable. Each case goes through `judge.pairwise`, which swaps
slots by version id, and the verdicts are scored with `judge.agreement`, the function behind the studio's
agreement endpoint. The flips are known only because the data is synthetic, so agreement is capped below 1.0.

**cost** runs the plan-and-draft pipeline over the fixture chapters and reads the meter's call log per
chapter: calls, input and output tokens, and an estimated cost. It marks whether tokens were reported by
the provider or estimated.

## Metering

`scripts/eval/meter.py` wraps every completion. `patched_server_llm()` routes `server.llm.complete`,
the gateway the Guardian uses, through the same meter. Each call is tagged with its suite and scope
(a chapter, a manuscript, a case), so the cost suite can group by chapter and the report can total by
suite.

## Cost

`core/model_catalog.py` lists models but has no prices, so the harness carries its own table in
`scripts/eval/pricing.py`. Those entries are hand-entered list prices in USD per million tokens and are
not checked by the code. Confirm them against the provider's pricing page before quoting a figure, or
pass your own table with `--prices`.

Only per-token billing gets a dollar figure. Subscription providers (`claude-cli`, `ollama-cloud`) report
tokens with cost `n/a`, because the plan is the cost. A model with no price gets `n/a` as well. The
stub is free.

## Output

Each run writes two files named `<timestamp>-<provider>-<model>` into `--out`:

- `.json`: the full record, including every call (`call_log`) with suite, scope, tokens and latency.
- `.md`: a summary and table per suite, and the run's totals.

`eval/results/` is git-ignored. Results from real models are not committed by default.

## Tests

`tests/eval/` runs every suite on the stub, through the CLI, and tests the harness pieces (providers,
metering, pricing, the report writer). They need no network and no model:

```
python -m pytest -o addopts="" -q tests/eval
```

The continuity test takes about ten seconds because it builds sixteen manuscripts through the app.

## Not measured

- No model is scored on the temporal suite: it tests retrieval only.
- Beat coverage is content-word overlap (`check_beats`), not a judgement of quality.
- The judge's labels are synthetic. Agreement with real authors comes from the studio's own
  accept and reject history, not from this harness.
- Costs are estimates. Ollama Cloud and Claude login usage are not converted to dollars.
