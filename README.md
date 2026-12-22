<p align="center"><img src="docs/assets/images/banner.png" alt="Novel OS: a writing studio for novels, with agents that remember your whole book"></p>

<h1 align="center">Novel OS</h1>

<p align="center">Write a novel with a cast of agents that share one memory of your book.<br>They plan, draft in your voice, and catch what doesn't add up.</p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="docs/GETTING_STARTED.md">Write your first chapter</a> ·
  <a href="docs/PROVIDERS.md">Models</a> ·
  <a href="https://github.com/mrigankad/novelos/releases">Releases</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

```bash
git clone https://github.com/mrigankad/novelos.git && cd novelos
pip install -r requirements.txt
python -m novel_os
```

That opens the studio in your browser. It works with a Claude Code or Codex login, a local model through Ollama, or an API key. Books are saved on your computer. With a cloud model, the text an agent needs is sent to that provider; with a local model it isn't.

## See it working

<p align="center"><a href="https://cdn.jsdelivr.net/gh/mrigankad/novelos@27fcbc3/docs/assets/film/novel-os-film.mp4"><img src="docs/assets/film/novel-os-film.webp" alt="A 27 second film: a man who died in chapter 2 writes in a ledger in chapter 31, Novel OS quotes both sentences, and the author rules it intentional" width="100%"></a><br><a href="https://cdn.jsdelivr.net/gh/mrigankad/novelos@27fcbc3/docs/assets/film/novel-os-film.mp4"><b>Watch it with sound</b></a> (27 seconds). The finding in the film is what the engine reported for that book.</p>

### It notices when the story breaks

The Guardian reads every chapter against your Codex. Each finding quotes the sentences it rests on. If you meant it, mark it intentional and every agent follows that ruling.

<p align="center"><img src="docs/assets/gifs/03-continuity-evidence.gif" alt="Continuity findings with the quoted evidence from two chapters"></p>

### It drafts from a plan you can see

The Architect splits a chapter into beats with word budgets. The Scribe writes them one by one.

<p align="center"><img src="docs/assets/gifs/02-plan-and-draft.gif" alt="Planning a chapter and drafting it beat by beat"></p>

### You change a name once

Find and replace shows every change in its sentence. Keep the ones you want, and undo the lot if you change your mind.

<p align="center"><img src="docs/assets/images/find-and-replace.png" alt="Find and replace with each change shown in its sentence"></p>

### And the rest of the studio

<table>
  <tr>
    <td width="50%" valign="top"><img src="docs/assets/gifs/04-writers-room-handoff.gif" alt="Writers' room: an @mention, then a handoff that the author approves"><br><b>Writers' room.</b> Mention an agent, and approve each handoff between them.</td>
    <td width="50%" valign="top"><img src="docs/assets/gifs/05-voice-lab.gif" alt="Voice Lab comparing a draft with the author's voice"><br><b>Voice Lab.</b> Measures a draft against your own writing.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="docs/assets/gifs/01-create-a-book.gif" alt="Creating a book from the library"><br><b>Library.</b> Every book starts with its own cast.</td>
    <td width="50%" valign="top" align="center"><img src="docs/assets/gifs/06-beta-reader-phone.gif" alt="Beta reader page on a phone-sized screen" height="300"><br><b>Beta readers.</b> A private link, made for phones.</td>
  </tr>
</table>

## What it does

- **Manuscript.** Chapters grouped by act, a book-typeset editor with autosave, snapshots and version diffs, find and replace across the book with a preview and undo, and a Codex of characters, places, items and lore.
- **Agent room.** Architect (plans), Scribe (drafts), Editor (line and structural edits), Guardian (continuity), Curator (voice) and Researcher (facts with citations). Add your own agents. Each agent can use its own model.
- **Memory.** Facts from every chapter, your rulings ("this is intentional"), your preferences and research notes. Recall is ranked by relevance, importance and recency. You can pin, edit or delete any memory.
- **Continuity.** Deterministic checks (dormant plot threads, absent characters, dead characters acting, lost objects reappearing) with quoted evidence, plus a model pass by the Guardian.
- **Research swarm.** Parallel browser agents search, read and quote sources. Findings keep their citations and can be filed into the Codex.
- **Voice Lab.** Learns a Voice DNA from your own samples, scores chapters against it and steers the Scribe.
- **Publishing.** Media library, cover studio with spine width from the page count, metadata vault, EPUB, DOCX, PDF, HTML and Markdown export, and a backup format (`.novelos.zip`).
- **Beta readers.** Private reader links, rounds, a phone-width reader and notes that go back to the agents.
- **Claude Code and other MCP clients.** Claude Code, Cursor and Codex can read canon, write chapters and run continuity through an MCP server.

## Install

### Desktop app (Windows, macOS, Linux)

The desktop app is a Tauri 2 shell around the same engine and studio. It starts the engine itself, so there is nothing to run in a terminal. Signed installers are not published yet. Build it yourself with the steps in [CONTRIBUTING.md](CONTRIBUTING.md#desktop-build).

### Web (Python and Node)

Requires Python 3.10 or newer and Node 20.9 or newer.

```bash
pip install -r requirements.txt
python -m novel_os                # API on :8000 and studio on :3000, opens the browser
```

The launcher offers to run `npm install` in `web/` the first time. To run the two parts yourself, see [docs/BUILD.md](docs/BUILD.md).

### Docker

The published image has the whole studio in it, for Intel and ARM computers. Open http://localhost:3000 and sign in with the password you chose.

```bash
docker run -p 127.0.0.1:3000:3000 -v novel-data:/app/data \
  -e NOVEL_OS_PASSWORD=choose-one ghcr.io/mrigankad/novelos:0.0.1
```

Your books are kept in the `novel-data` volume. Add an API key or an Ollama connection in the studio; a Claude Code or Codex login on your computer can't be used from inside the container.

To build it from source instead:

```bash
cp .env.example .env              # optional: keys can also be added in the studio
docker compose up --build         # studio on http://localhost:3000
```

Ports bind to loopback by default. See [docs/DOCKER.md](docs/DOCKER.md) for Postgres, optional cloud SDKs, the research browser and remote access with a password.

## Quick start

1. Open the studio and go to **Settings > Connections**.
2. Pick a provider and connect it. Any of these works:
   - **Claude Code login.** Run `claude login` once in a terminal. Novel OS then uses the `claude_cli` provider and needs no API key.
   - **Codex login.** Run `codex login` once. This uses the `codex_cli` provider.
   - **Ollama.** Run a model with Ollama locally, or set `OLLAMA_API_KEY` in `.env` to use Ollama Cloud.
   - **An API key.** Add it under Connections, or put it in `.env` (see `.env.example`), for Anthropic, OpenAI, Gemini and the others.
3. Create a book, add a chapter and press **Plan**, then **Draft**.

Each agent can use a different connection. Assign them in **Settings > Agents and models**. Connection tests send one small request and report the result.

## Network access

By default the studio only answers this computer. To use it from another device, set
`NOVEL_OS_PASSWORD` and bind to all interfaces (`NOVEL_OS_BIND=0.0.0.0` with Docker Compose).
Three variables decide what is reachable (see `docs/DOCKER.md`):

- `NOVEL_OS_PUBLISH_ADDRESS`: the host address the port is published on. The API refuses a non-loopback address without a password.
- `NOVEL_OS_BIND_HOST`: the address the server was started on, when no publish address is set.
- `NOVEL_OS_ALLOWED_HOSTS`: extra host names or addresses accepted in `Host` (comma list), for the studio in local-only mode and the MCP HTTP server (which also checks `Origin`). A wildcard bind already accepts the machine's own names and addresses.

## Providers

Novel OS talks to model providers through one gateway (`server/llm.py`). It supports CLI logins (Claude Code, Codex, Gemini, Cursor, GitHub Copilot, opencode, Qwen Code, Kimi and Amp), native APIs (Anthropic, OpenAI, Gemini, Azure OpenAI, Azure AI Foundry, AWS Bedrock, Vertex AI), and OpenAI-compatible endpoints for hosted, gateway, enterprise and local runtimes such as Ollama, LM Studio and llama.cpp.

The full list with ids, authentication and notes is in [docs/PROVIDERS.md](docs/PROVIDERS.md). Default models are presets; edit them per connection.

## Architecture

```mermaid
flowchart LR
  shell["Desktop shell (Tauri) or browser"] --> ui["Studio UI (Next.js)"]
  ui -->|"HTTP and server-sent events"| engine["Engine (FastAPI, SQLModel)"]
  engine --> agents["Agents: cast, runtime, context"]
  agents --> memory["Memory: facts, rulings, ranked recall"]
  agents --> gateway["Model gateway (server/llm.py)"]
  engine --> continuity["Continuity checks (services/continuity.py)"]
  gateway --> providers["Providers: CLI logins, APIs, local runtimes"]
  engine --> db[("SQLite or Postgres")]
```

- `server/` is the engine: routers, jobs, events, the agent runtime and the MCP server.
- `core/` holds the provider clients, the compile step for exports and the style statistics.
- `web/` is the studio.
- `agents/<role>/prompt.md` holds the role prompts. [AGENTS.md](AGENTS.md) explains the cast, handoffs and autonomy.

## Privacy

- **Local first.** Books, memory, chapters and media live in `./data` on your machine (SQLite in WAL mode, or Postgres if you set `NOVEL_OS_DATABASE_URL`). Text leaves the machine only for model calls to the provider you chose (or a local runtime) and for research requests you start.
- **Keys.** In the desktop app, keys live in the OS keychain (Windows Credential Manager, macOS Keychain, Linux Secret Service). The engine holds them in memory only while the app runs and never writes them to its database or to backups. In the web and Docker versions the engine stores keys in its local database. Either way the browser only sees whether a key exists.
- **Backups.** `.novelos.zip` backups leave out connection API keys and beta reader tokens.
- **Access.** There are no accounts. The studio is reachable only from this computer unless you set `NOVEL_OS_PASSWORD` and bind to another interface. Beta reader links are the only public pages.

## Documentation

| Document | Read it for |
|---|---|
| [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) | Your first book, end to end, in about ten minutes |
| [docs/PROVIDERS.md](docs/PROVIDERS.md) | Every provider id, its sign-in and what was verified |
| [docs/DOCKER.md](docs/DOCKER.md) | Compose, Postgres, optional SDKs, remote access |
| [docs/BUILD.md](docs/BUILD.md) | The build contract: layout, rules, event and query conventions |
| [AGENTS.md](AGENTS.md) | The cast, memory, handoffs, autonomy and runs |
| [docs/EVALS.md](docs/EVALS.md) | The agent evaluation harness and its suites |
| [docs/PERFORMANCE.md](docs/PERFORMANCE.md) | Latency budgets on large books and the benchmark |
| [desktop/README.md](desktop/README.md) | The desktop shell, engine contract and installers |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development setup, tests, migrations and commit style |
| [docs/RELEASE.md](docs/RELEASE.md) | The release checklist |
| [SECURITY.md](SECURITY.md) | How to report a security problem |
| [CHANGELOG.md](CHANGELOG.md) | What changed in each version |

## Status

Novel OS is at 0.0.1 and changes quickly. Until 1.0, a release may change settings or file formats, so make a backup of each book before you update. Versions are explained in [CONTRIBUTING.md](CONTRIBUTING.md#versions).

## License

Novel OS is licensed under the GNU Affero General Public License v3.0 or later ([LICENSE](LICENSE)). If you run a modified version for other people over a network, you must offer them its source under the same license.

Copyright (c) 2026 Mriganka Dey.
