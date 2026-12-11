# Provider verification

Checked against each provider's public docs where fetched. `yes` = base URL, default model and key page confirmed; `partial` = some fields confirmed (see note); `no` = not checked or not confirmed, left as is; `removed` = dropped from the catalogue.

| Provider | Base URL | Default model | Source | Verified |
|---|---|---|---|---|
| `ollama_cloud` | https://ollama.com/v1 | `gpt-oss:120b` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `ollama` | http://localhost:11434/v1 | `llama3.2` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `claude_cli` | (native SDK / CLI) | `(none)` | - | no: Not in the CLI list checked; left unchanged. |
| `codex_cli` | (native SDK / CLI) | `(none)` | - | no: Not checked in this pass; codex exec flags left unchanged. |
| `cursor_cli` | (native SDK / CLI) | `(none)` | https://cursor.com/docs/cli/overview | no: cursor.com/docs/cli redirected to an unrelated host; -p / --output-format flags not confirmed. Left unchanged. |
| `copilot_cli` | (native SDK / CLI) | `(none)` | https://docs.github.com/en/copilot/how-tos/use-copilot-agents/use-copilot-cli | partial: Docs show --prompt (changed code from -p to --prompt). --model and login command not in docs; /login confirmed. |
| `opencode_cli` | (native SDK / CLI) | `(none)` | https://opencode.ai/docs/cli/ | partial: 'opencode run "msg"' confirmed as non-interactive. --model and 'opencode auth login' not confirmed. |
| `qwen_cli` | (native SDK / CLI) | `(none)` | https://github.com/QwenLM/qwen-code | partial: 'qwen -p' confirmed; npm package @qwen-code/qwen-code confirmed; sign-in is /auth inside the session (catalogue text says 'qwen sign-in'). --model not confirmed. |
| `kimi_cli` | (native SDK / CLI) | `(none)` | https://www.kimi.com/code/docs/en/kimi-cli/ | no: Docs page not reachable (404). Flags --print -p unverified. |
| `amp_cli` | (native SDK / CLI) | `(none)` | https://ampcode.com/manual | no: Manual page did not include execute-mode flags; -x unverified. |
| `gemini_cli` | (native SDK / CLI) | `(none)` | https://github.com/google-gemini/gemini-cli | no: Flags -p, --approval-mode, --skip-trust, --output-format unverified in this pass. |
| `anthropic` | (native SDK / CLI) | `claude-sonnet-5-5` | https://platform.claude.com/docs/en/about-claude/models/overview | partial: Model claude-sonnet-5-5 confirmed (docs table). Keys page not fetched. Native SDK. |
| `openai` | (native SDK / CLI) | `gpt-6.1-sol` | https://developers.openai.com/api/reference/resources/chat | partial: Base https://api.openai.com/v1 and model gpt-6.1-sol confirmed; API keys page not in the fetched docs. Native SDK, base URL unused by default. |
| `gemini` | (native SDK / CLI) | `gemini-3.8-flash` | https://aistudio.google.com/docs/models | yes: Model gemini-3.8-flash listed as recommended for new projects; keys page https://aistudio.google.com/apikey from the Gemini OpenAI docs. Native google-genai SDK. |
| `vertex` | (native SDK / CLI) | `gemini-2.5-flash` | - | no: Native ADC backend, not checked. Left unchanged. |
| `openrouter` | https://openrouter.ai/api/v1 | `~anthropic/claude-sonnet-latest` | https://openrouter.ai/docs/quickstart | partial: Base https://openrouter.ai/api/v1 and ~anthropic/claude-sonnet-latest alias confirmed. Keys page not in docs. |
| `groq` | https://api.groq.com/openai/v1 | `llama-3.3-70b-versatile` | https://console.groq.com/docs/openai | partial: Base https://api.groq.com/openai/v1 confirmed. Docs give no example model; llama-3.3-70b-versatile not confirmed. |
| `deepseek` | https://api.deepseek.com | `deepseek-flash` | https://api-docs.deepseek.com/ | yes: Base https://api.deepseek.com (no /v1 in official examples; changed). Model deepseek-flash confirmed; keys page confirmed. |
| `mistral` | https://api.mistral.ai/v1 | `mistral-large-latest` | https://docs.mistral.ai/api | no: Fetched docs did not state base URL, model alias or keys page. Left unchanged. |
| `azure` | https://YOUR-RESOURCE.openai.azure.com | `(none)` | https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/endpoints | no: Not checked in detail. Azure OpenAI deployment-based route; left unchanged. |
| `azure_foundry` | https://YOUR-RESOURCE.services.ai.azure.com/models | `(none)` | https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/endpoints | no: Current docs show the /openai/v1 route (no api-version) on services.ai.azure.com and openai.azure.com. The code still uses the /models route with api-version; not confirmed against current docs. Left unchanged. |
| `bedrock` | us-east-1 | `us.anthropic.claude-sonnet-4-5-20250929-v1:0` | https://docs.aws.amazon.com/bedrock/latest/userguide/inference-chat-completions.html | partial: Region-based boto3 Converse backend, not OpenAI-compatible here. Docs confirm bedrock-runtime OpenAI endpoint and Sonnet 5.5 id anthropic.claude-sonnet-5-5, but the inference-profile id form for runtime was not confirmed; default left at Sonnet 4.5. |
| `xai` | https://api.x.ai/v1 | `grok-4.7` | https://docs.grok.com/developers/quickstart | yes: Base https://api.x.ai/v1, recommended model grok-4.7 and keys page confirmed (changed from grok-4). |
| `perplexity` | https://api.perplexity.ai | `sonar-pro` | https://docs.perplexity.ai/guides/getting-started | partial: Host api.perplexity.ai confirmed. sonar-pro and key page not in docs (console.perplexity.ai named in docs). Unchanged. |
| `together` | https://api.together.ai/v1 | `MiniMaxAI/MiniMax-M3.1-Flash` | https://docs.together.ai/docs/openai-api-compatibility | yes: Base https://api.together.ai/v1 (changed from api.together.xyz), example model MiniMaxAI/MiniMax-M3.1-Flash, keys page confirmed. Changed default model. |
| `fireworks` | https://api.fireworks.ai/inference/v1 | `accounts/fireworks/models/llama-v3p3-70b-instruct` | https://docs.fireworks.ai/tools-sdks/openai-compatibility | partial: Base https://api.fireworks.ai/inference/v1 confirmed. Docs example is llama-v3p1-8b-instruct; default 70b model not confirmed. Keys page not in docs. |
| `nvidia` | https://integrate.api.nvidia.com/v1 | `meta/llama-3.3-70b-instruct` | https://build.nvidia.com/models | no: Fetched pages did not state the hosted base URL or model ids. Left unchanged. |
| `kimi` | https://api.moonshot.ai/v1 | `kimi-k2-0905-preview` | - | no: Moonshot endpoint not checked in this pass. |
| `runway` | (native SDK / CLI) | `gen4_image` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `google_flow` | (native SDK / CLI) | `nano-banana-2` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `higgsfield` | (native SDK / CLI) | `higgsfield-ai/soul/v2/standard` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `elevenlabs` | (native SDK / CLI) | `eleven_multilingual_v2` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `openai_tts` | (native SDK / CLI) | `gpt-4o-mini-tts` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `lmstudio` | http://localhost:1234/v1 | `local-model` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `openai_compatible` | (native SDK / CLI) | `(none)` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `cerebras` | https://api.cerebras.ai/v1 | `qwen-3.8-27b` | https://inference-docs.cerebras.ai/resources/openai | yes: Base https://api.cerebras.ai/v1, example model qwen-3.8-27b (changed from llama-3.3-70b), keys page https://inference-docs.cerebras.ai/console/api-keys (changed). |
| `sambanova` | https://api.sambanova.ai/v1 | `MiniMax-M3.1-Flash` | https://docs.sambanova.ai/docs/en/features/openai-compatibility | partial: Docs did not give the base URL (placeholder); https://api.sambanova.ai/v1 kept, not confirmed. Model MiniMax-M3.1-Flash and keys URL confirmed (changed). |
| `huggingface` | https://router.huggingface.co/v1 | `deepseek-ai/DeepSeek-V4.1-Flash` | https://huggingface.co/docs/inference-providers/en/index | yes: Base https://router.huggingface.co/v1 and model deepseek-ai/DeepSeek-V4.1-Flash confirmed (changed from Llama 3.3). Token page https://huggingface.co/settings/tokens. |
| `cohere` | https://api.cohere.ai/compatibility/v1 | `command-a-plus-05-2026` | https://docs.cohere.com/docs/compatibility-api | partial: Base https://api.cohere.ai/compatibility/v1 used in examples (one example shows api.cohere.com). Model command-a-plus-05-2026 confirmed as example (changed). Keys page not in docs. |
| `qwen` | https://dashscope-intl.aliyuncs.com/compatible-mode/v1 | `qwen-plus` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `zhipu` | https://open.bigmodel.cn/api/paas/v4 | `glm-4.6` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `deepinfra` | https://api.deepinfra.com/v1/openai | `deepseek-ai/DeepSeek-V4-Flash-0731` | https://docs.deepinfra.com/chat/overview | partial: Base https://api.deepinfra.com/v1/openai confirmed; example model deepseek-ai/DeepSeek-V4-Flash-0731 (changed). Keys page not in docs. |
| `novita` | https://api.novita.ai/openai | `meta-llama/llama-3.3-70b-instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `hyperbolic` | https://api.hyperbolic.xyz/v1 | `meta-llama/Llama-3.3-70B-Instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `nebius` | https://api.studio.nebius.com/v1 | `meta-llama/Llama-3.3-70B-Instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `baseten` | https://inference.baseten.co/v1 | `openai/gpt-oss-120b` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `featherless` | https://api.featherless.ai/v1 | `meta-llama/Meta-Llama-3.1-8B-Instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `chutes` | https://llm.chutes.ai/v1 | `deepseek-ai/DeepSeek-V3-0324` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `inference_net` | https://api.inference.net/v1 | `meta-llama/llama-3.2-3b-instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `lambda` | https://api.lambda.ai/v1 | `llama3.3-70b-instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `scaleway` | https://api.scaleway.ai/v1 | `meta-llama/llama-3.3-70b-instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `ovhcloud` | https://oai.endpoints.kepler.ai.cloud.ovh.net/v1 | `Meta-Llama-3_3-70B-Instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `digitalocean` | https://inference.do-ai.run/v1 | `llama3.3-70b-instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `cloudflare` | https://api.cloudflare.com/client/v4/accounts/ACCOUNT_ID/ai/v1 | `@cf/meta/llama-3.3-70b-instruct-fp8-fast` | https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/ | partial: Base https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1 confirmed. Docs example model is @cf/meta/llama-3.1-8b-instruct; kept the 70b fp8 default. Token page not in docs. |
| `siliconflow` | https://api.siliconflow.com/v1 | `Qwen/Qwen2.5-72B-Instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `friendli` | https://api.friendli.ai/serverless/v1 | `meta-llama-3.3-70b-instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `venice` | https://api.venice.ai/api/v1 | `llama-3.3-70b` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `inception` | https://api.inceptionlabs.ai/v1 | `mercury` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `upstage` | https://api.upstage.ai/v1 | `solar-pro2` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `minimax` | https://api.minimax.io/v1 | `MiniMax-M2` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `ai21` | https://api.ai21.com/studio/v1 | `jamba-large-1.7` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `writer` | https://api.writer.com/v1 | `palmyra-x5` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `reka` | https://api.reka.ai/v1 | `reka-flash` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `sarvam` | https://api.sarvam.ai/v1 | `sarvam-m` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `krutrim` | https://cloud.olakrutrim.com/v1 | `Llama-3.3-70B-Instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `stepfun` | https://api.stepfun.com/v1 | `step-2-16k` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `lingyi` | https://api.lingyiwanwu.com/v1 | `yi-large` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `qianfan` | https://qianfan.baidubce.com/v2 | `ernie-4.5-turbo-128k` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `volcengine` | https://ark.cn-beijing.volces.com/api/v3 | `doubao-seed-1-6-250615` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `hunyuan` | https://api.hunyuan.cloud.tencent.com/v1 | `hunyuan-turbos-latest` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `vercel_gateway` | https://ai-gateway.vercel.sh/v1 | `anthropic/claude-opus-5` | https://vercel.com/docs/ai-gateway/sdks-and-apis/openai-chat-completions | partial: Base https://ai-gateway.vercel.sh/v1 confirmed; model anthropic/claude-opus-5 confirmed (changed). Keys page not in docs. |
| `litellm` | http://localhost:4000/v1 | `gpt-4o` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `portkey` | https://api.portkey.ai/v1 | `gpt-4o` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `requesty` | https://router.requesty.ai/v1 | `anthropic/claude-sonnet-4-5` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `helicone` | https://ai-gateway.helicone.ai/v1 | `gpt-4o-mini` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `cloudflare_gateway` | https://gateway.ai.cloudflare.com/v1/ACCOUNT_ID/GATEWAY_ID/openai | `gpt-4o-mini` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `opper` | https://api.opper.ai/v2 | `gpt-4o` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `inworld` | https://api.inworld.ai/v1 | `openai/gpt-4o` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `databricks` | https://YOUR-WORKSPACE.cloud.databricks.com/serving-endpoints | `databricks-meta-llama-3-3-70b-instruct` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `snowflake` | https://YOUR-ACCOUNT.snowflakecomputing.com/api/v2/cortex/v1 | `claude-sonnet-4-5` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `vllm` | http://localhost:8000/v1 | `local-model` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `llamacpp` | http://localhost:8080/v1 | `local-model` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `localai` | http://localhost:8080/v1 | `local-model` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `jan` | http://localhost:1337/v1 | `local-model` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `koboldcpp` | http://localhost:5001/v1 | `local-model` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `textgen_webui` | http://localhost:5000/v1 | `local-model` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `gpt4all` | http://localhost:4891/v1 | `local-model` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `docker_model_runner` | http://localhost:12434/engines/v1 | `ai/llama3.2` | - | no: Not checked in this pass (time budget). Left unchanged. |
| `github_models` | https://models.github.ai/inference (removed) | `openai/gpt-4.1` (removed) | https://docs.github.com/en/github-models/use-github-models/prototyping-with-ai-models | removed: GitHub Models inference was retired on 2026-07-30 per the GitHub docs. Removed from the catalogue, aliases, README and tests. |
Totals: 88 catalogue entries remain: yes 6, partial 15, no 67. One entry removed (github_models), so 89 were reviewed.

## CLI subprocess environment

Each CLI-login provider runs its binary with a minimal environment (`_cli_env` in `core/llm_client.py`), not the full process environment. The base set is the variables a program needs to start and find its own sign-in (`PATH`, `HOME`, `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, `XDG_*`, `TEMP`, and so on). Each CLI then gets only the auth and config variables listed below. Anything else, including other providers' API keys, is not passed.

Checked in this pass against the vendor docs. Where a page could not be fetched, the source used is named.

| CLI | Variables passed (besides the base set) | Source |
|---|---|---|
| claude (Claude Code) | `CLAUDE_CONFIG_DIR`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_CLIENT_CERT`, `CLAUDE_CODE_CLIENT_KEY`, `CLAUDE_CODE_CLIENT_KEY_PASSPHRASE` | https://code.claude.com/docs/en/env-vars (the page was truncated before the `CLAUDE_CONFIG_DIR` and `CLAUDE_CODE_OAUTH_TOKEN` rows; `CLAUDE_CONFIG_DIR` is also shown in https://code.claude.com/docs/en/settings) |
| codex_cli | `CODEX_HOME`, `CODEX_CA_CERTIFICATE`, `SSL_CERT_FILE` | https://learn.chatgpt.com/docs/auth (redirect target of developers.openai.com/codex/auth) |
| cursor_cli | `CURSOR_API_KEY` | https://cursor.com/docs/cli/headless (found by search; the docs host redirects elsewhere) |
| gemini_cli | `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_PROJECT_ID`, `GOOGLE_CLOUD_LOCATION`, `GOOGLE_APPLICATION_CREDENTIALS`; `GOOGLE_GENAI_USE_VERTEXAI` is kept but is not on the page checked | https://geminicli.com/docs/get-started/authentication/ |
| copilot_cli | `COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN` (checked in this order), `COPILOT_PROVIDER_BASE_URL`, `COPILOT_PROVIDER_API_KEY`, `COPILOT_GH_HOST`, `GH_HOST` | https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli |
| opencode_cli | `OPENCODE_CONFIG`, `OPENCODE_CONFIG_DIR`, `OPENCODE_CONFIG_CONTENT`, `OPENCODE_CLAUDE_PATH`, `OPENROUTER_API_KEY`, `LITELLM_API_KEY`, `LITELLM_PROXY_API_KEY`, `LITELLM_BASE_URL`, `LITELLM_PROXY_URL`, `AWS_PROFILE`, `AWS_REGION`, `AWS_DEFAULT_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_BEARER_TOKEN_BEDROCK`, `GOOGLE_VERTEX_PROJECT`, `GOOGLE_VERTEX_LOCATION`, `GOOGLE_APPLICATION_CREDENTIALS`, `AZURE_RESOURCE_NAME` | https://opencode.ai/docs/providers/ (provider variables); `OPENCODE_CONFIG`, `OPENCODE_CONFIG_DIR`, `OPENCODE_CONFIG_CONTENT` from search results on opencode.ai/docs/config, not read in full |
| qwen_cli | `DASHSCOPE_API_KEY`, `QWENCLOUD_API_KEY`, `QWENCLOUD_TOKEN_PLAN_API_KEY`, `BAILIAN_CODING_PLAN_API_KEY`, `BAILIAN_TOKEN_PLAN_API_KEY`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL` | https://qwenlm.github.io/qwen-code-docs/en/users/configuration/auth/ |
| kimi_cli | `KIMI_CODE_HOME`, `KIMI_API_KEY`, `KIMI_BASE_URL`, `KIMI_MODEL_NAME` | https://www.kimi.com/code/docs/en/kimi-code-cli/configuration/env-vars.html (newer Kimi Code CLI), and https://moonshotai.github.io/kimi-cli/en/configuration/env-vars.html (older kimi-cli). The two conflict: the newer CLI says shell API keys are ignored, and the older one reads `KIMI_API_KEY`. Both names are passed. |
| amp_cli | `AMP_API_KEY` (an access token for non-interactive use) | Found by search on ampcode.com docs. `AMP_URL` is not documented on the pages checked, so it is not passed. |

Deliberately not passed:

- `ANTHROPIC_API_KEY` to claude. Per the Claude Code env-vars page it is used instead of a subscription sign-in when set, so passing it would switch the user off their subscription.
- `OPENAI_API_KEY` to codex_cli. Codex documents it as a login-time input (`codex login --with-api-key`), not a runtime one.
- Provider keys for other vendors to any CLI.
