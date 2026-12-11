<p align="center"><img src="docs/readme/01-hero.png" alt="Novel OS, an open-source AI writing studio. Headline: Write the book. It remembers. Six agents, 13 tools replaced, open source under the AGPL, beside the chapter editor with a Guardian continuity warning about the grafting knife."></p>

<h1 align="center">Novel OS</h1>
<p align="center"><strong>The writing studio that remembers chapter 3.</strong><br>
A team of AI agents with real memory, a research swarm that cites its sources, and everything you need to ship the book.</p>

<p align="center"><img src="docs/readme/02-cast-memory.png" alt="The cast: Architect, Scribe, Editor, Guardian, Curator and Researcher, each with a one-line role, and long-term memory showing a binding ruling, a recalled fact and a cited research note."></p>

<p align="center"><img src="docs/readme/03-chapter-flow.png" alt="How a chapter gets written: Architect plans, Scribe drafts, Editor suggests, Guardian checks, then you approve. Shared memory feeds every step."></p>

---

## What it does

| | |
|---|---|
| **Manuscript** | Chapters by act, a calm book-typeset editor, autosave, snapshots and version diffs, a Codex of characters, places and lore. |
| **Agent room** | Architect, Scribe, Editor, Guardian, Curator and Researcher. Assign agents to chapters, give each its own model, @mention them, and watch them hand work to each other ("Ask before acting" or Autopilot). |
| **Memory** | Agents remember facts from every chapter, your rulings ("this is intentional"), your preferences and what research found. Recall is ranked by relevance, importance and recency, and you can pin, edit or delete any memory. |
| **Continuity** | Deterministic checks (dormant threads, absent characters, the dead walking, lost objects reappearing) plus a Guardian agent. |
| **Research swarm** | Parallel browser agents (headless Chromium if installed) search, read and quote. Findings carry citations and file straight into the Codex. |
| **Voice Lab** | Learns your Voice DNA from your own writing, scores every chapter against it, and steers the Scribe. |
| **Ship** | Media library, a cover studio with spine width from live page count and print preflight, one metadata vault for every store, launch checklists, EPUB/DOCX/PDF/HTML/MD export, and a marketing kit. |
| **Bring any model** | Ollama Cloud or local, Claude Code login, Anthropic, OpenAI, Gemini, OpenRouter, Groq and more, set per role or per agent. |
| **Claude Code / MCP** | `claude mcp add novel-os -- python -m server.mcp_server` lets Claude Code, Cursor or Codex read canon, write chapters and run continuity. |

<p align="center"><img src="docs/readme/04-studio-tour.png" alt="Studio tour: the Agent room with live handoffs and the research swarm, Voice Lab scoring a chapter at 92 percent, the Cover studio with a computed spine, and Connections with the Claude Code MCP command."></p>

<p align="center"><img src="docs/readme/05-capabilities.png" alt="Capabilities: Ship (cover studio, metadata vault, store launch checklists, EPUB, DOCX and PDF export, marketing kit) and Write (memory, continuity, research swarm, Voice Lab, inline edits). Authors juggle 10 to 15 tools and spend 500 to 1,500 dollars a year; Novel OS is one studio for all 13 stages."></p>

<p align="center"><img src="docs/readme/06-models-mcp.png" alt="Any model, any tool: Ollama local and cloud, Claude Code login, Anthropic, OpenAI, Azure, AWS Bedrock, Gemini, OpenRouter, Groq and any OpenAI-compatible URL, plus the MCP command for Claude Code, Cursor and Codex."></p>

## Run it

<p align="center"><img src="docs/readme/07-quick-start.png" alt="Quick start in three steps: pip install -r requirements.txt, run uvicorn on port 8000, then npm run dev in web for the studio on port 3000. Licensed under the GNU AGPL v3."></p>

```bash
pip install -r requirements.txt
uvicorn server.main:app --port 8000          # API, agents, database
cd web && npm install && npm run dev         # Studio → http://localhost:3000
```

Optional:
- `pip install playwright && playwright install chromium` gives the research swarm a real browser.
- `pip install "novel-os[aws,gcp,azure]"` adds the optional cloud SDKs: `boto3` for Bedrock, `google-genai` for Gemini and Vertex, `azure-identity` for Azure AI Foundry with Entra ID. Each is imported only when that provider is used, so the base install works without them.
- Docker: `docker compose up --build` (see `docs/DOCKER.md`).
- `OLLAMA_API_KEY=...` in `.env` makes Ollama Cloud the default model.

Data lives in `./data` (SQLite, WAL). Set `NOVEL_OS_DATABASE_URL=postgresql+psycopg://…` for Postgres.

## Network access

By default the studio only answers this computer. To use it from another device, set
`NOVEL_OS_PASSWORD` and bind to all interfaces (`NOVEL_OS_BIND=0.0.0.0` with Docker Compose).
Three variables decide what is reachable (see `docs/DOCKER.md`):

- `NOVEL_OS_PUBLISH_ADDRESS`: the host address the port is published on. The API refuses a non-loopback address without a password.
- `NOVEL_OS_BIND_HOST`: the address the server was started on, when no publish address is set.
- `NOVEL_OS_ALLOWED_HOSTS`: extra host names or addresses the MCP HTTP server accepts in `Host` and `Origin` (comma list). A wildcard bind already accepts the machine's own names and addresses.

## Providers

Every model is chosen in Settings > Connections. Provider ids below are what `NOVEL_OS_LLM_PROVIDER` and the catalogue use. "Test" on a connection sends one tiny completion and reports ok or the error text.

**CLI logins** (no API key: the CLI's own sign-in is used; offered only when the binary is on PATH)

| Id | Auth | Notes |
|---|---|---|
| `claude_cli` | `claude login` | Claude Code print mode, streams. |
| `codex_cli` | `codex login` | `codex exec`, read-only sandbox, streams JSONL. |
| `cursor_cli` | `cursor-agent login` | `cursor-agent -p`, streams stream-json. Flags written from the docs, not yet run here. |
| `gemini_cli` | Gemini CLI sign-in | `gemini -p`, plan approval mode, streams. |
| `copilot_cli` | `copilot` `/login` | `copilot --prompt`, one answer per call. The `--prompt` flag is from the Copilot CLI docs; `-p` was the old form. |
| `opencode_cli` | `opencode auth login` | `opencode run`, one answer per call. |
| `qwen_cli` | `qwen` sign-in | `qwen -p`, one answer per call. |
| `kimi_cli` | `kimi` login | `kimi --print -p`, one answer per call. Flags unverified. |
| `amp_cli` | `amp login` | `amp -x`, one answer per call. |

**Model makers and clouds**

| Id | Auth | Notes |
|---|---|---|
| `anthropic` | API key | Claude, native SDK, streams. |
| `openai` | API key | Native OpenAI SDK, streams. |
| `gemini` | API key | Google AI Studio via google-genai. |
| `vertex` | ADC (`gcloud auth application-default login`) | Gemini on Vertex AI. Project from the connection URL field or `GOOGLE_CLOUD_PROJECT`, location `GOOGLE_CLOUD_LOCATION` (default us-central1). |
| `azure` | API key + endpoint + deployment | Azure OpenAI deployments. |
| `azure_foundry` | API key, or Entra ID via azure-identity | Azure AI Foundry models endpoint: Llama, Mistral, DeepSeek, Phi, Grok. |
| `bedrock` | AWS credential chain (env, profile, SSO) | Converse / ConverseStream through boto3 for any model. Region from the URL field or `AWS_REGION`; profile from `NOVEL_OS_AWS_PROFILE` or `AWS_PROFILE`. |
| `xai` | API key | Grok, OpenAI-compatible. |
| `mistral`, `deepseek`, `kimi`, `cohere`, `qwen`, `zhipu`, `perplexity`, `minimax`, `ai21`, `writer`, `reka`, `upstage`, `inception`, `sarvam`, `krutrim`, `stepfun`, `lingyi`, `qianfan`, `volcengine`, `hunyuan` | API key | OpenAI-compatible endpoints from each vendor. `volcengine` takes an Ark endpoint id as the model. |
| `watsonx`, `oci`, `sap_ai_core` | not available | Not implemented. Their auth (IAM / OCI request signing / SAP service keys) needs its own client. |

**Inference hosts** (OpenAI-compatible, API key)

| Id | Notes |
|---|---|
| `openrouter`, `groq`, `together`, `fireworks`, `nvidia`, `cerebras`, `sambanova`, `huggingface` | Hosted open and proprietary models. |
| `deepinfra`, `novita`, `hyperbolic`, `nebius`, `baseten`, `featherless`, `chutes`, `inference_net`, `lambda`, `scaleway`, `ovhcloud`, `digitalocean`, `siliconflow`, `friendli`, `venice` | Other serverless inference. |
| `cloudflare` | Workers AI. Put your account id in the URL field (`.../accounts/ACCOUNT_ID/ai/v1`). |

**Gateways and routers**: `vercel_gateway`, `requesty`, `portkey`, `helicone`, `opper`, `inworld`, `litellm` (your proxy, default `localhost:4000`), `cloudflare_gateway` (set the gateway URL). Each takes its own key.

**Enterprise endpoints**: `databricks` (serving endpoints; put the workspace URL in the URL field, token as key) and `snowflake` (Cortex REST; put the account URL in the URL field, token as key).

**Local runtimes** (no key needed, URL field): `ollama` (`OLLAMA_HOST` honoured), `lmstudio`, `vllm`, `llamacpp` (llama-server), `localai`, `jan`, `koboldcpp`, `textgen_webui`, `gpt4all`, `docker_model_runner`, and `openai_compatible` for anything else.

**Image and audio** (not writing models): `runway`, `google_flow`, `higgsfield`, `elevenlabs`, `openai_tts`.

Model lists come from each endpoint's `/models` where it exists. Base URLs and default models are checked against each provider's public docs in `docs/PROVIDERS.md`, which also says which entries were not confirmed; treat them as presets you can edit.

## Architecture

- `server/`: FastAPI and SQLModel. One gateway for every model call (`server/llm.py`), a job runner for agent work, Server-Sent Events for live updates, and auto-mounted routers.
- `core/`: the engine (provider clients, continuity, compile, style stats).
- `web/`: Next.js 15 App Router, TanStack Query, lucide icons.
- `agents/*/prompt.md`: role prompts.

See [`docs/BUILD.md`](docs/BUILD.md) for the full contract.

## Test

```bash
python -m pytest
# Live smoke tests call the real CLIs (codex, gemini) and spend their quota: opt in.
NOVEL_OS_LIVE=1 python -m pytest -m live
cd web && npm run typecheck && npm run lint && npx next build
```

### Running E2E

The Playwright suite in `web/e2e/` runs against a real API and studio. `npm run e2e` starts the
FastAPI server (uvicorn on port 8765) and `next dev` on port 3100, each on a fresh temporary database,
with `NOVEL_OS_LLM=fake` so no model or key is needed. Specs run one after another, in file-name order,
because they share one database: the first-run import comes first, on an empty library.

```bash
cd web
npx playwright install chromium   # once per machine
npm run e2e
```

Set `E2E_API_PORT`, `E2E_WEB_PORT` or `E2E_PYTHON` (the interpreter for uvicorn) to change the defaults.

## License

Novel OS is free software, licensed under the **GNU Affero General Public License v3.0 or later** ([LICENSE](LICENSE)).
You can use, study, change and share it. If you modify Novel OS and let people use it over a network
(for example, hosting it as a service), you must offer them the source of your modified version under the same license.

Copyright (c) 2026 Mriganka Dey.
