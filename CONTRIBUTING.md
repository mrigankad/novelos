# Contributing to Novel OS

Thanks for helping. Novel OS is licensed under **AGPL-3.0-or-later**, and contributions are
accepted under the same license.

## Setup

Requires Python 3.10+ and Node 20.9+ (CI uses 22).

```bash
python -m pip install -r requirements-dev.txt   # server + test deps
pip install -e .                                # optional: adds the `novel-os` command
python -m novel_os                              # API :8000 + studio :3000, opens the browser
```

The launcher checks prerequisites, offers `npm install` in `web/`, prefixes logs with `[api]` and
`[web]`, and stops both on Ctrl+C. Flags: `--api-port`, `--web-port`, `--no-browser`, `--reload`,
`--yes`. It works the same in PowerShell, Git Bash, macOS and Linux.

Manual start, if you prefer two terminals:

```bash
uvicorn server.main:app --port 8000 --reload
cd web && npm install && npm run dev
```

Copy `.env.example` to `.env` for keys, or add connections in the studio.

## The build contract

Read [`docs/BUILD.md`](docs/BUILD.md) first. In short: routers in `server/routers/*.py` are
auto-mounted; every model call goes through `server/llm.py`; long work goes through
`jobs.submit`; events are `<domain>.<verb>` and query keys are `["p", id, "<domain>"]`;
secrets never reach the browser. Agent behaviour is described in [`AGENTS.md`](AGENTS.md).

## Tests

```bash
ruff check . && mypy                              # lint and types, configured in pyproject.toml
python -m pytest -o addopts="" -q                 # server tests (tests/perf and live tests are skipped)
cd web && npm run typecheck && npm run lint && npx vitest run
cd web && npm run build                           # the production build, once before a PR
```

`npm run typecheck` first writes `next-env.d.ts`, which Next.js generates and git ignores. A plain
`npx tsc --noEmit` fails on a fresh clone until that file exists.

Tests never reach a network: stub models by monkeypatching `server.llm.complete`. API tests go in
`tests/api/test_<area>.py` using the `client` and `project` fixtures.

**Browser end to end.** `npm run e2e` in `web/` starts uvicorn on port 8765 and `next dev` on port
3100, each on a fresh temporary database with `NOVEL_OS_LLM=fake`, and runs `web/e2e/*.spec.ts` in
file-name order. Install the browser once with `npx playwright install chromium`. The e2e run
includes only `web/e2e/*.spec.ts`. The GIF recorder in `scripts/docs/` is not part of it.

**Eval stub.** `python -m scripts.eval --suite all --provider stub --out eval/results` runs every
agent-evaluation suite on the deterministic stub, with no network. The `tests/eval` tests cover the
harness itself. See [`docs/EVALS.md`](docs/EVALS.md).

**Performance.** `python scripts/perf.py` prints timings on a large seeded book. The budget tests
are opt-in: `NOVEL_OS_PERF=1 python -m pytest -o addopts="" tests/perf -m perf`. See
[`docs/PERFORMANCE.md`](docs/PERFORMANCE.md).

**Product GIFs.** `scripts/docs/record_gifs.mjs` records the README GIFs from the running studio.
Run it from `web/` with `node ../scripts/docs/record_gifs.mjs`. It needs ffmpeg on the PATH (or
`FFMPEG=<path>`) and the Playwright Chromium. It starts its own servers on spare ports and a local
model endpoint (`scripts/docs/mock_llm.py`), so it needs no key. Re-record only when the UI changes.

CI (`.github/workflows/ci.yml`) runs the server suite on Python 3.10, 3.11 and 3.13, the web checks,
the e2e run, the stub eval, a Postgres job and a Docker build, and an `alembic upgrade head` on a
fresh SQLite database.

`fastapi` is capped below 0.120, `mcp` below 2 and `sqlmodel` below 0.0.39 in `requirements.txt` until a route-order issue, a test import and naive datetime columns are updated; see the comments there.

## Migrations

Schema changes go through Alembic; the server applies them on startup.

```bash
python -m alembic revision --autogenerate -m "describe the change"
python -m alembic upgrade head
python -m alembic heads                 # must print exactly one head
```

**The migrations form one linear chain.** Each revision names one parent, and the chain has one
head. If your branch and another branch both add a revision on the same parent, rebase, point your
revision's `down_revision` at the other branch's head, and keep the chain linear. Do not add a merge
revision to join two heads.

Review the generated file. `tests/api/test_migrations.py` fails if a model changes without a
migration. New tables go in `server/models/<area>_extra.py`; don't change existing columns.

## Design rules

- **No monospace anywhere**, including numbers and code-like labels.
- Use the design tokens (CSS variables) rather than raw colours; the one accent (gall) is
  reserved for AI. Every screen must work in **dark mode** ("inkwell at night") and at phone width.
- Urbanist for display, Inter Tight for UI, Newsreader for book prose.
- Icons from `lucide-react` at `strokeWidth={1.75}`. Arrows are the exception: use
  `web/components/ui/arrows.tsx` (`Arrow`, `Chevron`, `ArrowOut`, `ArrowBack`, `ArrowAgain`, `ArrowSwap`,
  `PanelToggle`), which keeps one line thickness at every size.
- Use the shared `web/components/ui` parts (`Select`, `Checkbox`, `Switch` and the rest), not native
  form controls.
- Sidebar pages belong to one of four groups in `web/components/sidebar.tsx`: Write, Story, Assistants
  or Publish. App settings go in the footer.
- List rows are 32 or 40 px high. Don't stretch them to fill a space.
- A new page under `web/app/p/[id]/` reads its id with `useRouteParams("/p/[id]", params)`, so it also
  works in the desktop build, where the id comes from the URL.
- Prefer text on surfaces to boxing everything in cards.

## Adding a model provider

1. OpenAI-compatible: add an entry to the provider table in `core/llm_client.py`
   (base URL, default model, env key) and its env var to `server/llm.py`'s key map.
   Anything else: add a client branch in `core/llm_client.py`.
2. Make it selectable in Connections (provider list and icon in the web settings).
3. Document the env var in `.env.example`, and add a test with a fake transport.

## Adding an image service

1. Add an `ImageProvider` to `PROVIDERS` in `server/imagegen.py` (id = `Connection.provider`).
2. Write an adapter `_yourservice(client, prompt, aspect, model, key, ...) -> bytes` and route to it
   in `generate`. Map aspect ratios; turn HTTP errors into readable `ImageGenError`s.
3. Test it in `tests/api/test_images.py` with an `httpx.MockTransport`; document the key format
   in `.env.example`.

## Commit style

- Subject line in plain imperative English, under about 72 characters: `Index the chapter list query`.
  A short body is fine when the reason is not obvious from the diff.
- No attribution trailers. Do not add `Co-Authored-By` lines or name an AI tool as an author or
  generator in commits, pull requests, docs, images or GIFs.
- One logical change per commit. Keep generated and binary changes in their own commits.

## Desktop build

The desktop shell lives in `desktop/` and is described in [`desktop/README.md`](desktop/README.md).
Building it needs Node 20.9+, Rust stable, Python 3.10+ with `pip install -r requirements-desktop.txt`, and the platform's Tauri
prerequisites. From the repository root:

```bash
cd web && npm install && npm run build:desktop          # static UI into web/out
cd .. && python scripts/build_engine.py --target <triple> --out desktop/src-tauri/binaries
cd desktop && npm install
NOVELOS_UI_DIR=../web/out npm run build                 # stages the UI and runs tauri build
```

`<triple>` is your Rust target, for example `x86_64-pc-windows-msvc` (`rustc -vV` prints it).
Installers appear under `desktop/src-tauri/target/release/bundle/`. Local builds do not need the
updater signing key; see [`docs/RELEASE.md`](docs/RELEASE.md) for what the release needs.

## Versions

Novel OS uses [semantic versioning](https://semver.org/) and restarted at **0.0.1**. Until 1.0:

- `0.0.x` to `0.0.y`: fixes and small additions.
- `0.x` to `0.y`: larger features, or anything that changes an interface, a file format or a setting.

The number lives in several files that must match; `tests/test_version.py` lists them and fails when one
is missed. Tags are `v` and the number, such as `v0.0.1`. Maintainers follow
[`docs/RELEASE.md`](docs/RELEASE.md). Don't change the version in a feature pull request.

## Pull requests

Branch from `master` and open the pull request against it. Keep it to one subject, say what changed and
how you checked it, and add a line under `## [Unreleased]` at the top of `CHANGELOG.md` (add the heading
if it isn't there). CI must be green before a merge. Don't commit `web/package-lock.json` unless you changed dependencies.
