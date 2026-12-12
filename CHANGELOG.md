# Changelog

All notable changes to Novel OS. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [semantic versioning](https://semver.org/). Numbering restarted at 0.0.1 on 2026-12-12:
while the major version is 0, any release may change interfaces.

---

## [Unreleased]

### Added
- **Docker package.** Each version tag publishes a tested image for amd64 and arm64 to
  `ghcr.io/mrigankad/novelos`.

### Fixed
- The one-container `docker run` command in `docs/DOCKER.md` could not start, because the server needs a
  password inside a container.

## [0.0.1], 2026-12-12

The first release under the new numbering: find and replace, continuity you can check, a native
desktop shell and a cleaner studio. This is a source release: the desktop installers are not
published yet.

### Added
- **Find and replace.** Search every chapter, see each change in its sentence, and replace only the
  matches you keep ticked. The earlier text of each chapter is kept as a version, the whole replace
  can be undone, and nothing is written if a chapter changed after the preview. Renaming a Codex
  entry offers to replace the old name in the manuscript.
- **Continuity, evidence first.** A three-stage Guardian pass: deterministic findings, a model
  check, and adjudication. Every finding quotes the sentences it rests on, and the Continuity screen
  shows them under each finding. The entity state machine tracks active, lost, destroyed, dead and
  absent characters and objects by chapter.
- **Memory with history.** Bi-temporal facts: a retcon closes the old fact and links it to the new
  one, and recall can be asked as of any chapter. The Memory screen shows superseded history.
- **Drafting by beat.** The Architect's plan carries word budgets per beat, the Scribe drafts beat by
  beat with a beat check afterwards, and the plan is re-planned for the remaining beats as drafting
  goes. Best-of-N candidates per beat (1 to 4) are reranked with memory.
- **Quiet mode.** Per-book setting: inline suggestions wait for a pause or an explicit request.
- **Writers' room.** @mentions, handoffs with Approve and Skip, Ask before acting or Autopilot, and
  Run pipeline for a chapter.
- **Voice Lab.** Burrows' Delta against the author's samples with a confidence label, a calibrated
  pairwise judge, and an agreement statistic built from the author's own accept and reject history.
- **Beta readers.** Rounds, private reader links, a phone-width reader with tap-to-page, insights, and
  notes that go back to the agents.
- **Providers.** CLI logins for Codex, Cursor, Gemini, GitHub Copilot, opencode, Qwen Code, Kimi and
  Amp; Vertex AI; Azure AI Foundry; AWS Bedrock through Converse; and OpenAI-compatible presets for
  hosted, gateway, enterprise and local runtimes. Each provider is documented in
  `docs/PROVIDERS.md`.
- **Jobs that survive restarts.** Draft and import runs keep checkpoints and resume on boot (at most
  twice); a failed run can be retried.
- **Research swarm.** One headless Chromium per worker, and findings can be filed into any Codex entry.
- **Desktop shell (Tauri 2).** Starts the engine as a sidecar, shows a splash while it boots, runs a
  single instance, remembers window state, opens `.novelos` backups and `novelos://` links, and has
  OS keychain commands for the UI. Installers come from the `desktop` CI workflow.
- **Desktop app that feels native.** The engine and the static UI run inside the shell on Windows,
  macOS and Linux. Menus drive real actions (new book, import, restore, EPUB, DOCX and PDF export
  through native save dialogs, settings, sidebar). API keys live in the OS keychain and the engine
  keeps them in memory only. Mica on Windows 11 and vibrancy on macOS. Engine error, restart and
  offline notices.
- **First-run model step.** When no writing model is set up, the library offers the sign-ins found on
  the machine (Claude Code, Codex, Gemini CLI, Copilot, opencode, Ollama) or an API key, tests it, and
  continues. It is skipped when the environment already names a model.
- **Evals and performance.** `scripts/eval` (continuity, temporal memory, beat adherence, judge and
  cost suites, with a stub provider) and `scripts/perf.py` with budget tests. See `docs/EVALS.md` and
  `docs/PERFORMANCE.md`.
- **Tests and CI.** A Playwright suite (`npm run e2e`), a Postgres job, a migration round trip, a
  stub eval smoke test and a Docker build job.
- **Docker.** Slim multi-stage images that run as non-root users. Ports bind to loopback by default.
  Cloud SDKs are optional extras (`novel-os[aws,gcp,azure]`).
- **Fake provider for runs without a model.** `NOVEL_OS_LLM=fake` answers every call from a
  deterministic stub. It is refused anywhere else.

### Changed
- **Next.js 16.** The studio moved from Next.js 15 to 16.5. Node 20.9 or newer is required.
- **Sidebar.** Pages are grouped as Write, Story, Assistants and Publish. Search stays at the top and
  app settings and theme at the bottom while the book's pages scroll between them.
- **Arrows** are one drawn set with the same line thickness at every size.
- **Scrollbars** are slimmer, and the sidebar's shows only while you use the list.
- Continuity scans are saved per chapter, so the first check after a restart takes about 55 ms
  instead of 0.9 s, and a Codex rename rescans only chapters that mention the changed names.
- Oversized uploads are refused from their declared size before the body is read.
- CLI providers get only the sign-in variables their own docs list. Claude Code never receives
  `ANTHROPIC_API_KEY`, so a subscription login is not overridden.
- `NOVEL_OS_ALLOWED_HOSTS` adds names for network binds; the machine's own names are accepted.
- Chapter and project lists skip prose columns and load book totals in one grouped query.
- Continuity prefilters Codex names and memoises each chapter's scan by content hash. A new migration
  (`a9d2e6b41f07_perf_indexes`) adds four composite indexes.
- Default models were refreshed and checked against provider docs (OpenAI `gpt-6.1-sol`, Gemini
  `gemini-3.8-flash`). Provider ids that were retired were dropped.
- The first-run manuscript import is one tracked job that writes chapters, Codex proposals and facts.
- Backups classify every table and round-trip all of them in tests. Restore is size and row-count
  limited.
- Compact list rows (40 px single line, 32 px compact) and a quieter visual pass across the studio.

### Fixed
- **Desktop app.** Pages inside a book (Codex, Voice Lab and the rest) asked the engine for a book that
  doesn't exist, so they could not load. They now use the open book.
- The continuity scan crashed when a Codex entry had been added or removed since the last scan.
- Cancelling a run that had just been deleted returned a 500; it is a 404 now.
- Desktop: a launch request that could not be read failed silently, and Help > Documentation opened a
  placeholder address.
- Words that merely contain a death word ("embodied", "skilled", "deadline") no longer mark a living
  character as dead in the core continuity checks, and names match whole words in context packs.
  Thanks to @galadREAL ([#3](https://github.com/mrigankad/novelos/issues/3)).
- First-run import no longer sticks in "importing"; the failed state offers Retry and Delete.
- Scene breaks survive a reload.
- Write screen retries failed saves and flushes on hide and unload.
- Agent writes keep the previous text and never overwrite an author edit made while the run was
  going.
- A double approve on a quick-reply action runs once.
- Deleting an agent keeps its memories; deleting a book removes its media, audio and cover files.
- The judge breaks ties only within a margin and never picks more violations; the first author
  decision wins.
- Burrows' Delta refuses texts under 1,000 words instead of reporting a number.

### Security
- In local-only mode the API refuses requests addressed to an unknown host name (DNS rebinding). Add
  names such as a local proxy domain with `NOVEL_OS_ALLOWED_HOSTS`.
- Signing out every device now needs a valid session.
- Imported .docx files are limited to 200 MB unpacked, and an .epub spine cannot re-read a document.
- `postcss` is pinned to a patched release; `npm audit` reports no known vulnerabilities.
- Provider ids in requests are validated: a book cannot be routed to the fake provider outside
  `NOVEL_OS_LLM=fake`, and unknown ids are refused.
- Sessions are bound to the password and a session version. Login is rate limited. Only the last
  `X-Forwarded-For` hop is trusted, and the session secret is created atomically with mode 0600.
- Serving on a non-loopback address requires `NOVEL_OS_PASSWORD`. MCP over HTTP requires a bearer token
  and a loopback Host and Origin.
- SSRF: the research fetcher refuses private, loopback and metadata addresses; media URL import uses
  the same guard; connections pin to the validated IP; remote endpoints must use HTTPS.
- Upload, unpacked-archive and generated-image download sizes are capped. Restore caps total size and
  row counts.
- Backups never include connection API keys or beta reader tokens.
- CLI backends run with hardened subprocess handling.

---

## Earlier development

Work from before the numbering restarted, under the version numbers used at the time.

### 2.0.0, 2026-11-13

**Novel OS 2 is a rebuild.** The JSON-state CLI and Vite studio are replaced by a FastAPI +
SQLModel + Alembic server and a Next.js 15 studio. The database is now the source of truth.

#### Changed
- **Relicensed from MIT to AGPL-3.0-or-later.**
- Architecture: auto-mounted FastAPI routers, one model gateway (`server/llm.py`), a job runner
  with tracked runs, Server-Sent Events for live updates, Alembic migrations applied on startup,
  SQLite (WAL) by default or Postgres via `NOVEL_OS_DATABASE_URL`.
- The five-agent JSON pipeline became a per-book **cast** (Architect, Scribe, Editor, Guardian,
  Curator, Researcher, plus custom agents) with a writers' room, @mentions, handoffs, ask/autopilot
  autonomy, live streaming, cancellation, per-agent models and an assignments matrix. See `AGENTS.md`.
- New "inkwell" design: paper and ink tokens, Urbanist / Inter Tight / Newsreader, dark mode,
  responsive shell, custom dropdowns everywhere.

#### Added
- Long-term memory with ranked recall; author rulings are binding for every agent; rejected edits
  are taste hints.
- Manuscript: chapters by act, versions and diffs, reorder, plot threads board, Codex with
  auto-extraction proposals, inline Editor suggestions, deterministic continuity checks.
- Research swarm with browser agents, pluggable search and cited synthesis.
- Voice Lab: samples, Voice DNA traits, draft match, editable Never list and style guide.
- Ship: media library, cover studio, metadata vault, releases, EPUB/DOCX/PDF/HTML/MD compile,
  marketing kit; manuscript import and `.novelos.zip` backup/restore.
- Image generation: Google Nano Banana, OpenAI Images, Runway, Higgsfield, Google Flow via useapi.net.
- Connections for Ollama (local and Cloud, with a model manager), Claude Code login, Anthropic,
  OpenAI, Azure, AWS Bedrock, Gemini, xAI, Perplexity, OpenRouter, Groq and any OpenAI-compatible URL.
- MCP server for Claude Code, Cursor and Codex; restart recovery; real token usage; Library covers;
  first-run checklist.
- Tooling: `python -m novel_os` starts API and studio together (`novel-os` after `pip install -e .`),
  `pyproject.toml`, Dockerfile (api / web / all-in-one targets) and `docker-compose.yml`,
  CI on Python 3.10/3.11/3.13 plus web typecheck, lint, tests and standalone build.

---

### 0.3.0, 2026-08-08

**Novel OS became a studio.** v0.2.0 was a multi-agent CLI with a dashboard. This
release adds the writing surface, the world model behind it, and a way to get a
finished book out the other end.

#### Added, the studio

- **Rich-text manuscript** (ProseMirror/TipTap). Final is a real document with
  inline images and comments anchored to positions that survive edits. Agents
  keep reading a markdown projection, so no agent prompt changed.
- **Track changes.** Suggest mode turns typing into proposals and deleting into
  struck text, with author attribution and per-change or bulk accept/reject.
- **Plan / Write / Revise modes** (`⌘1` `⌘2` `⌘3`). The four pipeline stages are
  now *provenance*, where a paragraph came from, rather than a workflow.
  Write mode collapses both rails and volunteers nothing.
- **One selection bar.** Rewrite · Expand · Comment · Ask, sharing a single
  definition with the right-click menu. Every AI action returns the same
  three-part answer: the proposal, what it breaks, what it might mean.
- **Quick capture** (`⌘.`), a note filed against the current chapter without
  leaving the page.
- **Binder, corkboard, outliner, research board, collections**, saved searches,
  writing targets, and manuscript statistics.
- **Codex**, typed world entries (character, location, worldbuilding, item)
  with portraits, a relationship chart, and `⌘K` search across all of it.

#### Added, the moat

- **Continuity engine grew to 12 deterministic checks**, including relationship
  integrity, since-anachronisms, contradictory bonds, hostile pairs sharing a
  scene, and dead characters reappearing.
- **Stall detector.** Sagging middles decompose into signals the state already
  records; three consecutive chapters that change nothing are reported as a
  reactive protagonist. Shown as a shape-of-the-book strip. No model involved.
- **"This is intentional."** Any finding can be dismissed with a reason,
  persisted and keyed to the fact rather than the wording. The filter lives in
  the engine, so the Guardian stops re-raising it too.
- **Codex auto-extract.** Import a manuscript and the cast is *proposed* from the
  prose, deterministic, instant, and never written without confirmation.
- **Consequence preview.** Rewrite a passage and see the deterministic ripple
  before accepting; AI-inferred effects are labelled `predicted`, never fact.
- **Context packs** replace dump-and-truncate: ranked, budgeted per purpose.

#### Added, publishing

- **Compile engine** split into gather and render, so formats are renderers
  rather than new walks of the manuscript.
- **DOCX, EPUB, HTML and Markdown export, with no new dependencies.** Both
  binary formats are ZIP-of-XML and are written directly against the spec.
- **Named styles** drive compile output: change what "Block Quote" means once
  and the whole book follows.

#### Added, foundations

- Ordered document tree (parts / chapters / scenes) with a golden-file migration.
- Content-addressed media store; images de-duplicate and cache by SHA-256.
- Workspace / user / membership schema, ready for P7 auth.
- `NOVEL_OS_DB` accepts a Postgres URL; SQLite-only args are applied only to
  SQLite.
- `NOVEL_OS_CORS_ORIGINS` for running the frontend anywhere.

#### Fixed

- **Scene breaks were destroyed on save.** The house-style pass collapsed a `---`
  thematic break into `" - "` and ate the newlines around it, welding two scenes
  into one paragraph. The pass now runs per line and skips break lines.
- **Saving a document re-parsed its own markdown**, which would have discarded
  every pending track change on the first save.
- **Continuity checks could report on the wrong chapter.** `run_all` picked each
  check's arity by catching `TypeError`, so a `TypeError` raised *inside* a
  check silently re-ran it against the default chapter.
- Write mode only collapsed the rails when you switched into it, not on load.
- CORS allowed exactly one hardcoded origin.
- 39 lint errors and a broken production build; all four suites now run clean.

#### Changed

- Editor is loaded on demand: opening a chapter no longer downloads TipTap
  before anything paints (593 kB → 166 kB for the chapter route).
- README rewritten around the studio, with screenshots from the running app.

#### Tests

374 Python · 70 TypeScript · production build and lint clean.

---

### 0.2.0, 2026-06-10

- **Key-free Claude Code backend** (`claude_cli`), run the whole pipeline on a
  Claude subscription with no API key and no per-token billing.
- **Setup wizard** (`python core/orchestrator.py setup`), detects the CLI, any
  provider key, or a local server, runs a live connection test, and writes
  `.env` without clobbering existing settings.
- Providers: Anthropic, OpenAI, Azure, Gemini, plus any OpenAI-compatible
  endpoint (Kimi, Groq, Together, OpenRouter, DeepSeek, Mistral, Fireworks,
  NVIDIA, Ollama, LM Studio).

### 0.1.0, 2026-05-23

Initial release. Five-agent pipeline (Architect, Scribe, Editor, Continuity
Guardian, Style Curator), persistent `story_state.json`, and the deterministic
continuity engine.

[0.0.1]: https://github.com/mrigankad/novelos/releases/tag/v0.0.1
