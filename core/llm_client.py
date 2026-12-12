"""
Novel OS - Pluggable LLM Client

Supports every major provider through these backend types:

  CLI logins (no API key; the CLI's own sign-in; subprocess, prompt on stdin):
  - claude_cli     Claude Code `claude -p`, streams
  - codex_cli      OpenAI Codex `codex exec` (read-only sandbox), streams
  - cursor_cli     Cursor `cursor-agent -p`, streams
  - gemini_cli     Gemini CLI `gemini -p`, streams
  - copilot_cli, opencode_cli, qwen_cli, kimi_cli, amp_cli   print/run modes, one answer each

  SDK and cloud backends:
  - anthropic      Claude (anthropic SDK), streams
  - openai         OpenAI (openai SDK), streams
  - azure          Azure OpenAI deployments (AzureOpenAI client)
  - azure_foundry  Azure AI Foundry models endpoint (Llama, Mistral, DeepSeek, Phi, Grok):
                   api-key header, or Entra ID via azure-identity
  - bedrock        AWS Bedrock Converse / ConverseStream via boto3, any model
  - vertex         Gemini on Google Cloud Vertex AI (google-genai, vertexai=True, ADC)
  - gemini         Google Gemini (google-genai SDK)

  openai_compatible  ANY endpoint that speaks OpenAI's /v1/chat/completions. Every
                     alias in OPENAI_COMPAT_ALIASES is a preset of this (hosted
                     inference, gateways, enterprise endpoints, local runtimes such
                     as vLLM, llama.cpp, Ollama and LM Studio).

Convenience aliases are listed in OPENAI_COMPAT_ALIASES (e.g. groq, openrouter,
deepseek, cerebras, cloudflare, vllm). Provider ids match the catalogue in
server/routers/settings.py.

Configure via environment (or .env in project root):

  NOVEL_OS_LLM_PROVIDER    one of the names above (auto-detected if unset)
  NOVEL_OS_MODEL           model id / Azure deployment name
  NOVEL_OS_API_KEY         generic key for openai_compatible / aliases
  NOVEL_OS_BASE_URL        endpoint URL for 'openai_compatible'
  NOVEL_OS_MAX_TOKENS      int, default 8192

Provider-native keys also work as fallbacks:
  ANTHROPIC_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY / GOOGLE_API_KEY,
  KIMI_API_KEY / MOONSHOT_API_KEY, GROQ_API_KEY, TOGETHER_API_KEY,
  OPENROUTER_API_KEY, DEEPSEEK_API_KEY, MISTRAL_API_KEY, FIREWORKS_API_KEY,
  AZURE_OPENAI_API_KEY + AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_API_VERSION.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, TypeVar

try:  # package import (server) or top-level import (orchestrator, tests)
    from . import llm_fake
except ImportError:  # pragma: no cover - core/ on sys.path as a bare module
    import llm_fake  # type: ignore[no-redef]


DEFAULT_MAX_TOKENS = 8192
# Per-request timeout in seconds (NOVEL_OS_LLM_TIMEOUT overrides).
DEFAULT_LLM_TIMEOUT = 120.0
# Attempts for one completion (first try plus retries) and the sleep before each retry.
LLM_MAX_ATTEMPTS = 3
LLM_RETRY_DELAYS = (1.0, 2.0)
_RETRYABLE_NAMES = {"APITimeoutError", "APIConnectionError", "RateLimitError", "InternalServerError",
                    "ServiceUnavailableError", "Timeout", "ReadTimeout", "ConnectTimeout", "TimeoutException"}
_T = TypeVar("_T")


def llm_timeout() -> float:
    """Request timeout from NOVEL_OS_LLM_TIMEOUT (seconds); bad or non-positive values fall back."""
    try:
        value = float(os.environ.get("NOVEL_OS_LLM_TIMEOUT", DEFAULT_LLM_TIMEOUT))
    except ValueError:
        return DEFAULT_LLM_TIMEOUT
    return value if value > 0 else DEFAULT_LLM_TIMEOUT


_RETRYABLE_AWS_CODES = {"ThrottlingException", "Throttling", "ServiceUnavailableException",
                        "ModelTimeoutException", "ModelNotReadyException", "InternalServerException"}


def _status_of(exc: BaseException) -> int | None:
    resp = getattr(exc, "response", None)
    if isinstance(resp, dict):  # botocore ClientError
        meta = resp.get("ResponseMetadata") or {}
        if isinstance(meta.get("HTTPStatusCode"), int):
            return meta["HTTPStatusCode"]
    for obj in (exc, getattr(exc, "response", None)):
        for attr in ("status_code", "status", "code"):
            v = getattr(obj, attr, None) if obj is not None else None
            if isinstance(v, int) and not isinstance(v, bool):
                return v
    return None


def is_retryable(exc: BaseException) -> bool:
    """429, 5xx, timeouts and dropped connections are worth another try. Auth and
    bad-request errors are not."""
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    if any(c.__name__ in _RETRYABLE_NAMES for c in type(exc).__mro__):
        return True
    resp = getattr(exc, "response", None)
    if isinstance(resp, dict) and (resp.get("Error") or {}).get("Code") in _RETRYABLE_AWS_CODES:
        return True
    status = _status_of(exc)
    return status == 429 or (status is not None and 500 <= status < 600)


def with_retry(call: Callable[[], _T], *, sleep: Callable[[float], None] | None = None) -> _T:
    """Run call(); on a retryable failure wait with backoff and try again, up to
    LLM_MAX_ATTEMPTS in total. The last error is re-raised."""
    for attempt in range(LLM_MAX_ATTEMPTS):
        try:
            return call()
        except Exception as e:
            if attempt == LLM_MAX_ATTEMPTS - 1 or not is_retryable(e):
                raise
            (sleep or time.sleep)(LLM_RETRY_DELAYS[min(attempt, len(LLM_RETRY_DELAYS) - 1)])
    raise AssertionError("unreachable")  # pragma: no cover

# Convenience aliases -> (base_url, default_model, env_var_name for key)
OPENAI_COMPAT_ALIASES = {
    "kimi":       ("https://api.moonshot.ai/v1",      "kimi-k2-0905-preview",        "KIMI_API_KEY"),
    "moonshot":   ("https://api.moonshot.ai/v1",      "kimi-k2-0905-preview",        "MOONSHOT_API_KEY"),
    "groq":       ("https://api.groq.com/openai/v1",  "llama-3.3-70b-versatile",     "GROQ_API_KEY"),
    "together":   ("https://api.together.ai/v1",      "MiniMaxAI/MiniMax-M3.1-Flash", "TOGETHER_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1",    "~anthropic/claude-sonnet-latest", "OPENROUTER_API_KEY"),
    "deepseek":   ("https://api.deepseek.com",          "deepseek-flash",              "DEEPSEEK_API_KEY"),
    "mistral":    ("https://api.mistral.ai/v1",       "mistral-large-latest",        "MISTRAL_API_KEY"),
    "fireworks":  ("https://api.fireworks.ai/inference/v1", "accounts/fireworks/models/llama-v3p3-70b-instruct", "FIREWORKS_API_KEY"),
    # Local Ollama needs no key; OLLAMA_HOST overrides the server (see _ollama_local_base).
    "ollama":     ("http://localhost:11434/v1",       "llama3.2",                    "OLLAMA_LOCAL_API_KEY"),
    # Ollama Cloud: same API, hosted at ollama.com, Bearer key from ollama.com/settings/keys.
    "ollama_cloud": ("https://ollama.com/v1",         "gpt-oss:120b",                "OLLAMA_API_KEY"),
    "lmstudio":   ("http://localhost:1234/v1",        "local-model",                 "LMSTUDIO_API_KEY"),
    "nvidia":     ("https://integrate.api.nvidia.com/v1", "meta/llama-3.3-70b-instruct", "NVIDIA_API_KEY"),
    "xai":        ("https://api.x.ai/v1",             "grok-4.7",                      "XAI_API_KEY"),
    "perplexity": ("https://api.perplexity.ai",       "sonar-pro",                   "PERPLEXITY_API_KEY"),
    # --- key-based hosted inference (step 5 of the provider work)
    "cerebras":   ("https://api.cerebras.ai/v1",      "qwen-3.8-27b",                "CEREBRAS_API_KEY"),
    "sambanova":  ("https://api.sambanova.ai/v1",     "MiniMax-M3.1-Flash",          "SAMBANOVA_API_KEY"),
    "huggingface": ("https://router.huggingface.co/v1", "deepseek-ai/DeepSeek-V4.1-Flash", "HUGGINGFACE_API_KEY"),
    "cohere":     ("https://api.cohere.ai/compatibility/v1", "command-a-plus-05-2026", "COHERE_API_KEY"),
    "qwen":       ("https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "qwen-plus", "DASHSCOPE_API_KEY"),
    "zhipu":      ("https://open.bigmodel.cn/api/paas/v4", "glm-4.6",              "ZHIPU_API_KEY"),
    # --- hosted open-model and specialist inference
    "deepinfra":  ("https://api.deepinfra.com/v1/openai", "deepseek-ai/DeepSeek-V4-Flash-0731", "DEEPINFRA_API_KEY"),
    "novita":     ("https://api.novita.ai/openai",    "meta-llama/llama-3.3-70b-instruct", "NOVITA_API_KEY"),
    "hyperbolic": ("https://api.hyperbolic.xyz/v1",   "meta-llama/Llama-3.3-70B-Instruct", "HYPERBOLIC_API_KEY"),
    "nebius":     ("https://api.studio.nebius.com/v1", "meta-llama/Llama-3.3-70B-Instruct", "NEBIUS_API_KEY"),
    "baseten":    ("https://inference.baseten.co/v1", "openai/gpt-oss-120b",         "BASETEN_API_KEY"),
    "featherless": ("https://api.featherless.ai/v1",  "meta-llama/Meta-Llama-3.1-8B-Instruct", "FEATHERLESS_API_KEY"),
    "chutes":     ("https://llm.chutes.ai/v1",        "deepseek-ai/DeepSeek-V3-0324", "CHUTES_API_KEY"),
    "inference_net": ("https://api.inference.net/v1", "meta-llama/llama-3.2-3b-instruct", "INFERENCE_NET_API_KEY"),
    "lambda":     ("https://api.lambda.ai/v1",        "llama3.3-70b-instruct",       "LAMBDA_API_KEY"),
    "scaleway":   ("https://api.scaleway.ai/v1",      "meta-llama/llama-3.3-70b-instruct", "SCALEWAY_API_KEY"),
    "ovhcloud":   ("https://oai.endpoints.kepler.ai.cloud.ovh.net/v1", "Meta-Llama-3_3-70B-Instruct", "OVHCLOUD_API_KEY"),
    "digitalocean": ("https://inference.do-ai.run/v1", "llama3.3-70b-instruct",     "DIGITALOCEAN_API_KEY"),
    # Cloudflare Workers AI: the account id is part of the URL, so the connection's base_url must be set.
    "cloudflare": ("https://api.cloudflare.com/client/v4/accounts/ACCOUNT_ID/ai/v1", "@cf/meta/llama-3.3-70b-instruct-fp8-fast", "CLOUDFLARE_API_TOKEN"),
    "siliconflow": ("https://api.siliconflow.com/v1",  "Qwen/Qwen2.5-72B-Instruct",   "SILICONFLOW_API_KEY"),
    "friendli":   ("https://api.friendli.ai/serverless/v1", "meta-llama-3.3-70b-instruct", "FRIENDLI_TOKEN"),
    "venice":     ("https://api.venice.ai/api/v1",    "llama-3.3-70b",               "VENICE_API_KEY"),
    "inception":  ("https://api.inceptionlabs.ai/v1", "mercury",                     "INCEPTION_API_KEY"),
    "upstage":    ("https://api.upstage.ai/v1",       "solar-pro2",                  "UPSTAGE_API_KEY"),
    "minimax":    ("https://api.minimax.io/v1",       "MiniMax-M2",                  "MINIMAX_API_KEY"),
    "ai21":       ("https://api.ai21.com/studio/v1",  "jamba-large-1.7",             "AI21_API_KEY"),
    "writer":     ("https://api.writer.com/v1",       "palmyra-x5",                  "WRITER_API_KEY"),
    "reka":       ("https://api.reka.ai/v1",          "reka-flash",                  "REKA_API_KEY"),
    "sarvam":     ("https://api.sarvam.ai/v1",        "sarvam-m",                    "SARVAM_API_KEY"),
    "krutrim":    ("https://cloud.olakrutrim.com/v1", "Llama-3.3-70B-Instruct",      "KRUTRIM_API_KEY"),
    "stepfun":    ("https://api.stepfun.com/v1",      "step-2-16k",                  "STEPFUN_API_KEY"),
    "lingyi":     ("https://api.lingyiwanwu.com/v1",  "yi-large",                    "LINGYI_API_KEY"),
    "qianfan":    ("https://qianfan.baidubce.com/v2", "ernie-4.5-turbo-128k",        "QIANFAN_API_KEY"),
    # Volcengine Ark: the model field takes an endpoint id (ep-...) or a model name the account can use.
    "volcengine": ("https://ark.cn-beijing.volces.com/api/v3", "doubao-seed-1-6-250615", "ARK_API_KEY"),
    "hunyuan":    ("https://api.hunyuan.cloud.tencent.com/v1", "hunyuan-turbos-latest", "HUNYUAN_API_KEY"),
    # --- gateways and routers (base URLs are presets; the key goes to the gateway)
    "vercel_gateway": ("https://ai-gateway.vercel.sh/v1", "anthropic/claude-opus-5", "AI_GATEWAY_API_KEY"),
    "litellm":    ("http://localhost:4000/v1",        "gpt-4o",                      "LITELLM_API_KEY"),
    "portkey":    ("https://api.portkey.ai/v1",       "gpt-4o",                      "PORTKEY_API_KEY"),
    "requesty":   ("https://router.requesty.ai/v1",   "anthropic/claude-sonnet-4-5", "REQUESTY_API_KEY"),
    "helicone":   ("https://ai-gateway.helicone.ai/v1", "gpt-4o-mini",               "HELICONE_API_KEY"),
    # Cloudflare AI Gateway: {account}/{gateway} in the URL; the upstream provider key is sent by the gateway config.
    "cloudflare_gateway": ("https://gateway.ai.cloudflare.com/v1/ACCOUNT_ID/GATEWAY_ID/openai", "gpt-4o-mini", "CLOUDFLARE_AI_GATEWAY_TOKEN"),
    "opper":      ("https://api.opper.ai/v2",         "gpt-4o",                      "OPPER_API_KEY"),
    "inworld":    ("https://api.inworld.ai/v1",       "openai/gpt-4o",               "INWORLD_API_KEY"),
    # --- enterprise clouds with an OpenAI-compatible endpoint (set the workspace/account in base_url)
    "databricks": ("https://YOUR-WORKSPACE.cloud.databricks.com/serving-endpoints", "databricks-meta-llama-3-3-70b-instruct", "DATABRICKS_TOKEN"),
    "snowflake":  ("https://YOUR-ACCOUNT.snowflakecomputing.com/api/v2/cortex/v1", "claude-sonnet-4-5", "SNOWFLAKE_TOKEN"),
    # --- local runtimes: no key needed; base URLs are the server defaults
    "vllm":       ("http://localhost:8000/v1",        "local-model",                 "VLLM_API_KEY"),
    "llamacpp":   ("http://localhost:8080/v1",        "local-model",                 "LLAMACPP_API_KEY"),
    "localai":    ("http://localhost:8080/v1",        "local-model",                 "LOCALAI_API_KEY"),
    "jan":        ("http://localhost:1337/v1",        "local-model",                 "JAN_API_KEY"),
    "koboldcpp":  ("http://localhost:5001/v1",        "local-model",                 "KOBOLDCPP_API_KEY"),
    "textgen_webui": ("http://localhost:5000/v1",     "local-model",                 "TEXTGEN_WEBUI_API_KEY"),
    "gpt4all":    ("http://localhost:4891/v1",        "local-model",                 "GPT4ALL_API_KEY"),
    "docker_model_runner": ("http://localhost:12434/engines/v1", "ai/llama3.2",      "DOCKER_MODEL_RUNNER_API_KEY"),
}

def ollama_local_base() -> str:
    """Root URL of the local Ollama server, honouring OLLAMA_HOST like the ollama CLI does."""
    host = (os.environ.get("OLLAMA_HOST") or "http://localhost:11434").strip().rstrip("/")
    if not host.startswith(("http://", "https://")):
        host = "http://" + host
    if host.endswith("/v1"):
        host = host[:-3]
    return host


DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
DEFAULT_OPENAI_MODEL = "gpt-6.1-sol"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEFAULT_AZURE_API_VERSION = "2024-10-21"
DEFAULT_FOUNDRY_API_VERSION = "2024-05-01-preview"


# CLI-login providers: the user's existing CLI sign-in is the credential, no API key.
# provider -> (binary on PATH, label used in errors, hint shown when the CLI fails)
CLI_BINARIES = {
    "codex_cli": ("codex", "Codex CLI", "Install the OpenAI Codex CLI (npm i -g @openai/codex), then run `codex login`."),
    "cursor_cli": ("cursor-agent", "Cursor agent", "Install Cursor's CLI (cursor.com/cli), then run `cursor-agent login`."),
    "gemini_cli": ("gemini", "Gemini CLI", "Install the Gemini CLI (npm i -g @google/gemini-cli), then start `gemini` once to sign in."),
    "copilot_cli": ("copilot", "GitHub Copilot CLI", "Install the GitHub Copilot CLI, then run `copilot` and sign in with /login."),
    "opencode_cli": ("opencode", "opencode CLI", "Install opencode (opencode.ai), then run `opencode auth login`."),
    "qwen_cli": ("qwen", "Qwen Code CLI", "Install Qwen Code (npm i -g @qwen-code/qwen-code), then run `qwen` once to sign in."),
    "kimi_cli": ("kimi", "Kimi CLI", "Install Kimi CLI (Moonshot), then run `kimi` once to log in."),
    "amp_cli": ("amp", "Amp CLI", "Install the Amp CLI (ampcode.com), then run `amp login`."),
}
# CLIs whose non-interactive mode streams JSON events; the others return one text answer.
STREAMING_CLIS = {"codex_cli", "cursor_cli", "gemini_cli"}

_NON_INTERACTIVE_PREAMBLE = (
    "You are operating as a non-interactive text-generation engine, not a "
    "conversational assistant. Follow the ROLE and TASK below exactly and "
    "output ONLY the requested artifact (e.g. the prose, the outline, the "
    "JSON). Do not ask questions, do not add preamble, commentary, or "
    "meta-discussion. If information is missing, make reasonable creative "
    "choices and proceed.\n\n"
)


# Environment passed to every CLI subprocess. The full os.environ would hand every
# provider key and secret on this machine to a third-party binary. Base variables let
# the CLI start and find its own sign-in; the per-CLI names are that CLI's auth.
_BASE_ENV_KEYS = ("PATH", "PATHEXT", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT",
                  "SYSTEMDRIVE", "COMSPEC", "TEMP", "TMP", "LANG", "LC_ALL", "XDG_CONFIG_HOME",
                  "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME")
# Per-CLI auth and config variables, from each CLI's documentation (sources in docs/PROVIDERS.md).
# Only names a CLI documents as reading at run time are listed. Login-time-only variables (for
# example OPENAI_API_KEY for `codex login --with-api-key`) are left out, and so is ANTHROPIC_API_KEY
# for claude: when it is set, Claude Code uses it instead of the user's subscription sign-in.
_CLI_AUTH_ENV = {
    "claude": ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_CLIENT_CERT",
               "CLAUDE_CODE_CLIENT_KEY", "CLAUDE_CODE_CLIENT_KEY_PASSPHRASE"),
    "codex_cli": ("CODEX_HOME", "CODEX_CA_CERTIFICATE", "SSL_CERT_FILE"),
    "cursor_cli": ("CURSOR_API_KEY",),
    "gemini_cli": ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_CLOUD_PROJECT",
                   "GOOGLE_CLOUD_PROJECT_ID", "GOOGLE_CLOUD_LOCATION", "GOOGLE_APPLICATION_CREDENTIALS"),
    "copilot_cli": ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "COPILOT_PROVIDER_BASE_URL",
                    "COPILOT_PROVIDER_API_KEY", "COPILOT_GH_HOST", "GH_HOST"),
    "opencode_cli": ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT", "OPENCODE_CLAUDE_PATH",
                     "OPENROUTER_API_KEY", "LITELLM_API_KEY", "LITELLM_PROXY_API_KEY", "LITELLM_BASE_URL",
                     "LITELLM_PROXY_URL", "AWS_PROFILE", "AWS_REGION", "AWS_DEFAULT_REGION",
                     "AWS_ACCESS_KEY_ID", "AWS_BEARER_TOKEN_BEDROCK", "GOOGLE_VERTEX_PROJECT",
                     "GOOGLE_VERTEX_LOCATION", "GOOGLE_APPLICATION_CREDENTIALS", "AZURE_RESOURCE_NAME"),
    "qwen_cli": ("DASHSCOPE_API_KEY", "QWENCLOUD_API_KEY", "QWENCLOUD_TOKEN_PLAN_API_KEY",
                 "BAILIAN_CODING_PLAN_API_KEY", "BAILIAN_TOKEN_PLAN_API_KEY", "OPENAI_API_KEY",
                 "OPENAI_BASE_URL", "OPENAI_MODEL"),
    "kimi_cli": ("KIMI_CODE_HOME", "KIMI_API_KEY", "KIMI_BASE_URL", "KIMI_MODEL_NAME"),
    "amp_cli": ("AMP_API_KEY",),
}
# Windows caps a whole command line at 32767 characters; a prompt above this cannot go on argv.
_ARGV_PROMPT_LIMIT = 30_000 if os.name == "nt" else 120_000


def _cli_env(name: str) -> dict[str, str]:
    """Minimal environment for one CLI subprocess: base variables plus that CLI's own auth."""
    keys = _BASE_ENV_KEYS + _CLI_AUTH_ENV.get(name, ())
    return {k: os.environ[k] for k in keys if k in os.environ}


def _argv_prompt(label: str, prompt: str) -> str:
    """Make a prompt safe to pass as a command-line argument. Too long is refused with a
    clear error. A leading "-" would be read as a flag, so a newline goes in front of it."""
    if len(prompt) > _ARGV_PROMPT_LIMIT:
        raise LLMError(
            f"The prompt is too long for the {label} ({len(prompt)} characters; this platform takes "
            f"up to {_ARGV_PROMPT_LIMIT}). Use a CLI that reads the prompt on stdin, or a shorter request.")
    return "\n" + prompt if prompt.startswith("-") else prompt


def _feed_stdin(stream, text: str) -> threading.Thread:
    """Write the prompt from a thread and close stdin. Writing it on the caller's thread can
    deadlock: a child that fills its stdout pipe before reading all of stdin blocks both ends."""
    def run() -> None:
        try:
            stream.write(text)
        except (OSError, ValueError):  # the CLI exited before reading; its exit status says why
            pass
        finally:
            with contextlib.suppress(OSError, ValueError):
                stream.close()

    feeder = threading.Thread(target=run, name="cli-stdin", daemon=True)
    feeder.start()
    return feeder


def _cli_prompt(system: str, user: str) -> str:
    """Fold system + user into one message turn for a CLI agent. Passing the system
    prompt as a separate flag makes interactive CLIs ask for confirmation instead of
    producing the artifact, so the directive is inlined and kept imperative."""
    return f"{_NON_INTERACTIVE_PREAMBLE}# ROLE\n{system}\n\n# TASK / CONTEXT\n{user}" if system else user


def _gemini_usage(stats) -> dict:
    total = {"input": 0, "output": 0}
    for m in ((stats or {}).get("models") or {}).values():
        tokens = (m or {}).get("tokens") or {}
        total["input"] += int(tokens.get("prompt", 0) or 0)
        total["output"] += int(tokens.get("candidates", 0) or 0)
    return total


# --------------------------------------------------------------------------- .env

def _load_dotenv_if_present() -> None:
    """Load .env from cwd. Uses python-dotenv if installed, else a minimal parser."""
    env_path = Path.cwd() / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv  # type: ignore
        load_dotenv(env_path)
        return
    except ImportError:
        pass
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv_if_present()


def _last_json_object(out: str) -> dict:
    """Parse a CLI's JSON output, tolerating warning lines printed before it."""
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        data = None
        for line in reversed(out.strip().splitlines()):
            if line.strip().startswith("{"):
                try:
                    data = json.loads(line)
                    break
                except json.JSONDecodeError:
                    continue
    if not isinstance(data, dict):
        raise LLMError(f"Could not parse CLI output as JSON: {out[:200]}")
    return data


class LLMError(RuntimeError):
    """Raised when the LLM call cannot be made or fails."""


# --------------------------------------------------------------------------- client

class LLMClient:
    """Provider-agnostic LLM client.

    Resolution order when ``provider`` is None:
      1. NOVEL_OS_LLM_PROVIDER env var
      2. First provider whose native key is set, in this order:
         anthropic, openai, azure, gemini, then any openai_compatible alias.
    """

    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        max_tokens: int | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        temperature: float | None = None,
    ):
        # NOVEL_OS_LLM=fake routes every call to the deterministic stub (core/llm_fake.py).
        self.provider_name = (llm_fake.FAKE_PROVIDER if llm_fake.forced()
                              else (provider or self._resolve_provider())).lower()
        self.max_tokens = max_tokens or int(os.environ.get("NOVEL_OS_MAX_TOKENS", DEFAULT_MAX_TOKENS))
        self._explicit_base_url = base_url
        self._explicit_api_key = api_key
        # None leaves each provider at its own default.
        self.temperature = temperature
        self.timeout = llm_timeout()
        # Token usage of the most recent completion: {"input": int, "output": int}.
        self.last_usage: dict = {}

        # Map alias -> openai_compatible with preset base_url/model/key
        self._backend, self.model = self._build_backend(model)

    # ----- resolution

    @staticmethod
    def _resolve_provider() -> str:
        env_pick = os.environ.get("NOVEL_OS_LLM_PROVIDER")
        if env_pick:
            return env_pick
        if os.environ.get("ANTHROPIC_API_KEY"):
            return "anthropic"
        if os.environ.get("OPENAI_API_KEY"):
            return "openai"
        if os.environ.get("AZURE_OPENAI_API_KEY") and os.environ.get("AZURE_OPENAI_ENDPOINT"):
            return "azure"
        if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
            return "gemini"
        for alias, (_, _, key_env) in OPENAI_COMPAT_ALIASES.items():
            if os.environ.get(key_env):
                return alias
        if os.environ.get("NOVEL_OS_API_KEY") and os.environ.get("NOVEL_OS_BASE_URL"):
            return "openai_compatible"
        # No paid key anywhere fall back to the Claude Code CLI if it's installed,
        # so subscription users get zero-config, zero-cost generation.
        if shutil.which("claude"):
            return "claude_cli"
        raise LLMError(
            "No LLM provider configured. Set NOVEL_OS_LLM_PROVIDER and a key, or "
            "one of: ANTHROPIC_API_KEY, OPENAI_API_KEY, AZURE_OPENAI_API_KEY, "
            "GEMINI_API_KEY, KIMI_API_KEY, GROQ_API_KEY, TOGETHER_API_KEY, "
            "OPENROUTER_API_KEY, DEEPSEEK_API_KEY, MISTRAL_API_KEY, "
            "FIREWORKS_API_KEY, or NOVEL_OS_BASE_URL+NOVEL_OS_API_KEY. "
            "Or install the Claude Code CLI and run `claude login` (no API key needed), "
            "then run `python -m core.setup_wizard`."
        )

    def _build_backend(self, model: str | None) -> tuple[Any, str]:
        name = self.provider_name
        env_model = os.environ.get("NOVEL_OS_MODEL")

        if name == "fake":
            # Deterministic stub: no client, no network, no key.
            return None, model or llm_fake.FAKE_MODEL
        if name == "claude_cli":
            # No SDK/client to build; the backend is the `claude` CLI itself.
            # A model is optional if unset, the CLI uses its configured default.
            return self._build_claude_cli(), model or env_model or ""
        if name in CLI_BINARIES:
            # Same shape as claude_cli: the backend is the binary; the model is optional.
            return self._build_cli_binary(name), model or env_model or ""
        if name == "anthropic":
            return self._build_anthropic(), model or env_model or DEFAULT_ANTHROPIC_MODEL
        if name == "openai":
            return self._build_openai_native(), model or env_model or DEFAULT_OPENAI_MODEL
        if name == "azure":
            backend, deployment = self._build_azure(model or env_model)
            return backend, deployment
        if name == "azure_foundry":
            return self._build_azure_foundry(), self._require_model(model or env_model, "Azure AI Foundry")
        if name == "gemini":
            return self._build_gemini(), model or env_model or DEFAULT_GEMINI_MODEL
        if name == "vertex":
            return self._build_vertex(), model or env_model or DEFAULT_GEMINI_MODEL
        if name == "bedrock":
            if not (model or env_model):
                raise LLMError("Bedrock needs a model id, e.g. us.anthropic.claude-sonnet-4-5-20250929-v1:0.")
            return self._build_bedrock(), model or env_model or ""  # both guarded above
        if name in OPENAI_COMPAT_ALIASES:
            base_url, default_model, key_env = OPENAI_COMPAT_ALIASES[name]
            key = self._explicit_api_key or os.environ.get(key_env) or os.environ.get("NOVEL_OS_API_KEY") or "not-needed"
            if name == "ollama":
                base_url = ollama_local_base() + "/v1"
            base_url = self._explicit_base_url or os.environ.get(f"{name.upper()}_BASE_URL", base_url)
            return self._build_openai_compatible(base_url, key), model or env_model or default_model
        if name == "openai_compatible":
            compat_url = self._explicit_base_url or os.environ.get("NOVEL_OS_BASE_URL")
            key = self._explicit_api_key or os.environ.get("NOVEL_OS_API_KEY") or "not-needed"
            if not compat_url:
                raise LLMError("openai_compatible requires NOVEL_OS_BASE_URL (or base_url=).")
            if not (model or env_model):
                raise LLMError("openai_compatible requires NOVEL_OS_MODEL (or model=).")
            return self._build_openai_compatible(compat_url, key), model or env_model or ""  # guarded above
        raise LLMError(f"Unknown provider '{name}'.")

    # ----- backend builders

    def _build_claude_cli(self) -> str:
        """Locate the Claude Code CLI. The 'backend' is just the path to the binary."""
        cli = shutil.which("claude")
        if not cli:
            raise LLMError(
                "The Claude Code CLI ('claude') was not found on PATH. Install it from "
                "https://docs.claude.com/claude-code, then run `claude login`."
            )
        return cli

    def _build_cli_binary(self, name: str) -> str:
        binary, label, install = CLI_BINARIES[name]
        cli = shutil.which(binary)
        if not cli:
            raise LLMError(f"The {label} ('{binary}') was not found on PATH. {install}")
        return cli

    def _build_anthropic(self):
        try:
            import anthropic  # type: ignore
        except ImportError as e:
            raise LLMError("Install: pip install anthropic") from e
        key = self._explicit_api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise LLMError("ANTHROPIC_API_KEY is not set.")
        kwargs = {"api_key": key, "timeout": self.timeout, "max_retries": 0}
        if self._explicit_base_url:
            kwargs["base_url"] = self._explicit_base_url
        return anthropic.Anthropic(**kwargs)

    def _build_openai_native(self):
        try:
            from openai import OpenAI  # type: ignore
        except ImportError as e:
            raise LLMError("Install: pip install openai") from e
        key = self._explicit_api_key or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise LLMError("OPENAI_API_KEY is not set.")
        base = self._explicit_base_url or os.environ.get("OPENAI_BASE_URL")
        kw = {"api_key": key, "timeout": self.timeout, "max_retries": 0}
        if base:
            kw["base_url"] = base
        return OpenAI(**kw)

    def _build_openai_compatible(self, base_url: str, api_key: str):
        try:
            from openai import OpenAI  # type: ignore
        except ImportError as e:
            raise LLMError("Install: pip install openai") from e
        return OpenAI(api_key=api_key, base_url=base_url, timeout=self.timeout, max_retries=0)

    def _build_azure(self, deployment: str | None):
        try:
            from openai import AzureOpenAI  # type: ignore
        except ImportError as e:
            raise LLMError("Install: pip install openai") from e
        key = self._explicit_api_key or os.environ.get("AZURE_OPENAI_API_KEY")
        endpoint = self._explicit_base_url or os.environ.get("AZURE_OPENAI_ENDPOINT")
        api_version = os.environ.get("AZURE_OPENAI_API_VERSION", DEFAULT_AZURE_API_VERSION)
        if not (key and endpoint):
            raise LLMError("Azure needs AZURE_OPENAI_API_KEY and AZURE_OPENAI_ENDPOINT.")
        if not deployment:
            raise LLMError("Azure needs NOVEL_OS_MODEL set to the deployment name.")
        client = AzureOpenAI(api_key=key, api_version=api_version, azure_endpoint=endpoint,
                             timeout=self.timeout, max_retries=0)
        return client, deployment

    def _require_model(self, model: str | None, label: str) -> str:
        if not model:
            raise LLMError(f"{label} needs a model (deployment or model id) in the connection's default model.")
        return model

    def _build_azure_foundry(self):
        """Azure AI Foundry models endpoint (Llama, Mistral, DeepSeek, Phi, Grok, ...).

        The endpoint speaks OpenAI chat completions at {endpoint}/chat/completions with an
        api-version query. Auth is the `api-key` header; when no key is given and
        azure-identity is installed, an Entra ID bearer token from DefaultAzureCredential is used."""
        try:
            from openai import OpenAI  # type: ignore
        except ImportError as e:
            raise LLMError("Install: pip install openai") from e
        endpoint = (self._explicit_base_url or os.environ.get("AZURE_AI_FOUNDRY_ENDPOINT") or "").strip().rstrip("/")
        if not endpoint:
            raise LLMError("Azure AI Foundry needs an endpoint, e.g. https://RESOURCE.services.ai.azure.com/models.")
        version = os.environ.get("AZURE_AI_FOUNDRY_API_VERSION", DEFAULT_FOUNDRY_API_VERSION)
        key = self._explicit_api_key or os.environ.get("AZURE_AI_FOUNDRY_API_KEY") or os.environ.get("AZURE_OPENAI_API_KEY")
        headers: dict = {}
        if key:
            headers["api-key"] = key
            bearer = key
        else:
            bearer = self._entra_token()
        return OpenAI(api_key=bearer, base_url=endpoint, default_query={"api-version": version},
                      default_headers=headers, timeout=self.timeout, max_retries=0)

    @staticmethod
    def _entra_token() -> str:
        try:
            from azure.identity import DefaultAzureCredential  # type: ignore
        except ImportError as e:
            raise LLMError("No Azure key set. Add AZURE_AI_FOUNDRY_API_KEY, or install Entra sign-in: "
                           "pip install azure-identity") from e
        try:
            token = DefaultAzureCredential().get_token("https://cognitiveservices.azure.com/.default")
        except Exception as e:
            raise LLMError(f"Azure sign-in failed: {e}") from e
        return token.token

    def _build_bedrock(self):
        """AWS Bedrock through the Converse API (boto3 bedrock-runtime), so any model
        works: Claude, Llama, Nova, Mistral, DeepSeek. Credentials come from the normal
        AWS chain (env vars, ~/.aws profile, SSO). Region: base_url, else AWS_REGION /
        AWS_DEFAULT_REGION. Profile: NOVEL_OS_AWS_PROFILE, else AWS_PROFILE."""
        try:
            import boto3  # type: ignore
            from botocore.config import Config  # type: ignore
        except ImportError as e:
            raise LLMError("Install: pip install boto3") from e
        region = (self._explicit_base_url or os.environ.get("AWS_REGION")
                  or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1")
        profile = os.environ.get("NOVEL_OS_AWS_PROFILE") or os.environ.get("AWS_PROFILE") or None
        try:
            session = boto3.Session(profile_name=profile, region_name=region)
            return session.client("bedrock-runtime", config=Config(
                read_timeout=max(self.timeout, 1.0), connect_timeout=min(self.timeout, 10.0),
                retries={"max_attempts": 1, "mode": "standard"}))
        except Exception as e:  # missing profile, bad region, no credentials library
            raise LLMError(f"AWS Bedrock isn't configured: {e}") from e

    def _converse_kwargs(self, system: str, user: str, limit: int) -> dict:
        inference: dict = {"maxTokens": limit}
        if self.temperature is not None:
            inference["temperature"] = float(self.temperature)
        kw: dict = {"modelId": self.model,
                    "messages": [{"role": "user", "content": [{"text": user}]}],
                    "inferenceConfig": inference}
        if system:
            kw["system"] = [{"text": system}]
        return kw

    def _complete_bedrock(self, system: str, user: str) -> str:
        resp = self._backend.converse(**self._converse_kwargs(system, user, self.max_tokens))
        content = (((resp.get("output") or {}).get("message") or {}).get("content")) or []
        text = "".join(block.get("text", "") for block in content if isinstance(block, dict))
        usage = resp.get("usage") or {}
        self.last_usage = {"input": int(usage.get("inputTokens", 0) or 0),
                           "output": int(usage.get("outputTokens", 0) or 0)}
        return text

    def _stream_bedrock(self, system: str, user: str, limit: int) -> Iterator[str]:
        resp = self._backend.converse_stream(**self._converse_kwargs(system, user, limit))
        for event in resp.get("stream", []):
            if "contentBlockDelta" in event:
                text = ((event["contentBlockDelta"] or {}).get("delta") or {}).get("text")
                if text:
                    yield text
            elif "metadata" in event:
                usage = (event["metadata"] or {}).get("usage") or {}
                self.last_usage = {"input": int(usage.get("inputTokens", 0) or 0),
                                   "output": int(usage.get("outputTokens", 0) or 0)}
            else:
                for key, value in event.items():  # error members such as throttlingException
                    if key.endswith("Exception"):
                        raise LLMError(f"AWS Bedrock error ({key}): {(value or {}).get('message', '')}")

    def _build_gemini(self):
        try:
            from google import genai  # type: ignore
        except ImportError as e:
            raise LLMError("Install: pip install google-genai") from e
        key = self._explicit_api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise LLMError("GEMINI_API_KEY (or GOOGLE_API_KEY) is not set.")
        from google.genai import types  # type: ignore
        opts = {"timeout": int(self.timeout * 1000)}  # genai takes milliseconds
        if self._explicit_base_url:
            opts["base_url"] = self._explicit_base_url
        return genai.Client(api_key=key, http_options=types.HttpOptions(**opts))

    # ----- CLI-login backends: codex_cli, cursor_cli, gemini_cli

    def _cli_invocation(self, name: str, system: str, user: str, *, stream: bool,
                        out_file: str | None = None) -> tuple[list, str]:
        """Command line and stdin text. Cursor takes the prompt as an argument; the others read stdin."""
        binary, prompt = self._backend, _cli_prompt(system, user)
        if name == "codex_cli":
            # Read-only sandbox: text generation never edits files. JSONL events when streaming,
            # otherwise the final message is written to a file we read back.
            cmd = [binary, "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only",
                   "--color", "never"]
            cmd += ["--json"] if stream else ["--output-last-message", out_file or ""]
            if self.model:
                cmd += ["--model", self.model]
            return [*cmd, "-"], prompt
        if name == "cursor_cli":
            cmd = [binary, "-p", "--trust", "--output-format", "stream-json" if stream else "text"]
            if self.model:
                cmd += ["--model", self.model]
            return [*cmd, _argv_prompt(CLI_BINARIES[name][1], prompt)], ""
        if name == "gemini_cli":
            cmd = [binary, "-p", "Complete the task given on stdin.", "--approval-mode", "plan", "--skip-trust",
                   "--output-format", "stream-json" if stream else "json"]
            if self.model:
                cmd += ["--model", self.model]
            return cmd, prompt
        # Text-only CLIs: the prompt is the argument of their print/run flag.
        text_cmds = {
            "copilot_cli": [binary, "--prompt"],
            "opencode_cli": [binary, "run"],
            "qwen_cli": [binary, "-p"],
            "kimi_cli": [binary, "--print", "-p"],
            "amp_cli": [binary, "-x"],
        }
        if name in text_cmds:
            cmd = list(text_cmds[name])
            if self.model and name in ("opencode_cli", "qwen_cli", "copilot_cli"):
                cmd += ["--model", self.model]
            return [*cmd, _argv_prompt(CLI_BINARIES[name][1], prompt)], ""
        raise LLMError(f"Unknown CLI provider '{name}'.")

    def _cli_error(self, name: str, detail: str) -> LLMError:
        label, hint = CLI_BINARIES[name][1], CLI_BINARIES[name][2]
        return LLMError(f"{label} failed: {detail or 'no details'}. {hint}")

    def _complete_cli(self, name: str, system: str, user: str) -> str:
        """One completion through a CLI's non-interactive mode. Uses the CLI's own login."""
        label = CLI_BINARIES[name][1]
        out_path = None
        if name == "codex_cli":
            fd, out_path = tempfile.mkstemp(prefix="novelos-codex-", suffix=".txt")
            os.close(fd)
        try:
            cmd, stdin_text = self._cli_invocation(name, system, user, stream=False, out_file=out_path)
            try:
                proc = subprocess.run(cmd, input=stdin_text, capture_output=True, text=True,
                                      encoding="utf-8", timeout=self.timeout, env=_cli_env(name))
            except subprocess.TimeoutExpired as e:
                raise TimeoutError(f"The {label} did not answer within {self.timeout:.0f}s") from e
            except OSError as e:
                raise LLMError(f"Failed to invoke the {label}: {e}") from e
            stderr = (proc.stderr or "").strip()
            if proc.returncode != 0:
                raise self._cli_error(name, f"exit {proc.returncode}: {stderr[-400:]}")
            if name == "codex_cli":
                text = Path(out_path).read_text(encoding="utf-8").strip() if out_path else ""
            elif name not in ("gemini_cli",):
                text = (proc.stdout or "").strip()
            else:
                data = _last_json_object(proc.stdout or "")
                if data.get("error"):
                    raise self._cli_error(name, str(data["error"]))
                text = str(data.get("response") or "").strip()
                self.last_usage = _gemini_usage(data.get("stats"))
            if not text:
                raise LLMError(f"The {label} returned no output.")
            return text
        finally:
            if out_path and os.path.exists(out_path):
                os.unlink(out_path)

    def _stream_cli(self, name: str, system: str, user: str) -> Iterator[str]:
        """Stream text from a CLI's JSON event stream. Each event is turned into zero or
        more text chunks by a small per-CLI handler. The timeout kills the process."""
        label = CLI_BINARIES[name][1]
        cmd, stdin_text = self._cli_invocation(name, system, user, stream=True)
        handler = {"codex_cli": self._codex_events, "cursor_cli": self._cursor_events,
                   "gemini_cli": self._gemini_events}[name]
        err_file = tempfile.TemporaryFile(mode="w+", encoding="utf-8")  # noqa: SIM115  closed in the finally block or on the Popen error path
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err_file,
                                    text=True, encoding="utf-8", env=_cli_env(name))
        except OSError as e:
            err_file.close()
            raise LLMError(f"Failed to invoke the {label}: {e}") from e
        timed_out = threading.Event()

        def expire() -> None:
            timed_out.set()
            proc.kill()

        timer = threading.Timer(self.timeout, expire)
        timer.daemon = True
        timer.start()
        feeder = _feed_stdin(proc.stdin, stdin_text)
        streamed = False
        try:
            if proc.stdout is None:
                raise LLMError(f"The {label} has no output pipe.")
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    evt = json.loads(line)
                except json.JSONDecodeError:
                    continue
                for text in handler(evt, streamed):
                    if text:
                        streamed = True
                        yield text
            rc = proc.wait()
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            feeder.join(timeout=5)
            err_file.seek(0)
            stderr = err_file.read().strip()
            err_file.close()
        if timed_out.is_set():
            raise TimeoutError(f"The {label} did not answer within {self.timeout:.0f}s")
        if rc != 0:
            raise self._cli_error(name, f"exit {rc}: {stderr[-400:]}")
        if not streamed:
            raise LLMError(f"The {label} returned no output.")

    def _codex_events(self, evt: dict, streamed: bool) -> list:
        kind = evt.get("type")
        if kind == "item.completed":
            item = evt.get("item") or {}
            if item.get("type") == "agent_message" and item.get("text"):
                return [item["text"]]
        elif kind == "turn.completed":
            usage = evt.get("usage") or {}
            self.last_usage = {"input": int(usage.get("input_tokens", 0) or 0),
                               "output": int(usage.get("output_tokens", 0) or 0)}
        elif kind == "turn.failed":
            err = evt.get("error") or {}
            raise self._cli_error("codex_cli", str(err.get("message") if isinstance(err, dict) else err))
        return []

    def _gemini_events(self, evt: dict, streamed: bool) -> list:
        kind = evt.get("type")
        if kind == "message" and evt.get("role") == "assistant":
            content = evt.get("content")
            return [content] if isinstance(content, str) and content else []
        if kind == "result":
            if evt.get("status") not in (None, "success"):
                raise self._cli_error("gemini_cli", str(evt.get("error") or evt.get("status")))
            self.last_usage = _gemini_usage(evt.get("stats"))
        return []

    def _cursor_events(self, evt: dict, streamed: bool) -> list:
        kind = evt.get("type")
        if kind == "assistant":
            parts = (evt.get("message") or {}).get("content") or []
            return [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("type") == "text"]
        if kind == "result":
            if evt.get("is_error"):
                raise self._cli_error("cursor_cli", str(evt.get("result") or "unknown error"))
            usage = evt.get("usage") or {}
            self.last_usage = {"input": int(usage.get("input_tokens", usage.get("inputTokens", 0)) or 0),
                               "output": int(usage.get("output_tokens", usage.get("outputTokens", 0)) or 0)}
            if not streamed and evt.get("result"):
                return [evt["result"]]
        return []

    def _build_vertex(self):
        """Gemini on Google Cloud Vertex AI through google-genai (vertexai=True).

        Auth is Application Default Credentials (gcloud auth application-default login,
        a service account, or workload identity). Project: the connection's base_url field,
        else GOOGLE_CLOUD_PROJECT or VERTEX_PROJECT. Location: GOOGLE_CLOUD_LOCATION or VERTEX_LOCATION (default us-central1)."""
        try:
            from google import genai  # type: ignore
            from google.genai import types  # type: ignore
        except ImportError as e:
            raise LLMError("Install: pip install google-genai") from e
        project = (self._explicit_base_url or os.environ.get("GOOGLE_CLOUD_PROJECT")
                   or os.environ.get("VERTEX_PROJECT"))
        if not project:
            raise LLMError("Vertex AI needs GOOGLE_CLOUD_PROJECT (or VERTEX_PROJECT) set to your project id.")
        location = os.environ.get("GOOGLE_CLOUD_LOCATION") or os.environ.get("VERTEX_LOCATION") or "us-central1"
        return genai.Client(vertexai=True, project=project, location=location,
                            http_options=types.HttpOptions(timeout=int(self.timeout * 1000)))

    # ----- public API

    @property
    def provider(self) -> str:
        return self.provider_name

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> str:
        """Single-turn message → assistant text."""
        if max_tokens:
            saved, self.max_tokens = self.max_tokens, max_tokens
            try:
                return self.complete(system, user)
            finally:
                self.max_tokens = saved
        return with_retry(lambda: self._complete_once(system, user))

    def _complete_once(self, system: str, user: str) -> str:
        if self.provider_name == "fake":
            return llm_fake.reply(system, user)
        if self.provider_name == "claude_cli":
            return self._complete_claude_cli(system, user)
        if self.provider_name in CLI_BINARIES:
            return self._complete_cli(self.provider_name, system, user)
        if self.provider_name == "bedrock":
            return self._complete_bedrock(system, user)
        if self.provider_name == "anthropic":
            return self._complete_anthropic(system, user)
        if self.provider_name in ("gemini", "vertex"):
            return self._complete_gemini(system, user)
        # openai, azure, openai_compatible, and all aliases share the chat-completions shape
        return self._complete_openai_shape(system, user)

    def complete_stream(self, system: str, user: str, max_tokens: int | None = None) -> Iterator[str]:
        """Yield text chunks as they arrive. Anthropic and every OpenAI-shaped backend
        stream natively; other backends yield the whole completion once."""
        limit = max_tokens or self.max_tokens
        if self.provider_name == "fake":
            yield from llm_fake.chunks(llm_fake.reply(system, user))
            return
        if self.provider_name == "bedrock":
            yield from self._stream_bedrock(system, user, limit)
            return
        if self.provider_name == "anthropic":
            with self._backend.messages.stream(
                model=self.model, max_tokens=limit, system=system,
                messages=[{"role": "user", "content": user}], **self._temperature_kw(),
            ) as stream:
                for text in stream.text_stream:
                    if text:
                        yield text
            return
        if self.provider_name == "claude_cli":
            yield from self._stream_claude_cli(system, user)
            return
        if self.provider_name in CLI_BINARIES:
            if self.provider_name in STREAMING_CLIS:
                yield from self._stream_cli(self.provider_name, system, user)
            else:
                yield self._complete_cli(self.provider_name, system, user)
            return
        if self.provider_name in ("gemini", "vertex"):
            yield self.complete(system, user, max_tokens=limit)
            return
        stream = self._backend.chat.completions.create(
            model=self.model, max_tokens=limit, stream=True,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            **self._temperature_kw(),
        )
        for event in stream:
            choices = getattr(event, "choices", None) or []
            if not choices:
                continue
            delta = getattr(choices[0], "delta", None)
            text = getattr(delta, "content", None) if delta is not None else None
            if text:
                yield text

    def _temperature_kw(self) -> dict:
        return {} if self.temperature is None else {"temperature": float(self.temperature)}

    def run_agent(self, agent_name: str, user: str, agents_dir: Path | None = None) -> str:
        base = agents_dir or (Path(__file__).resolve().parent.parent / "agents")
        prompt_path = base / agent_name / "prompt.md"
        if not prompt_path.exists():
            raise LLMError(f"Agent prompt not found: {prompt_path}")
        return self.complete(prompt_path.read_text(encoding="utf-8"), user)

    # ----- backend completions

    def _claude_cli_call(self, system: str, user: str, *, stream: bool) -> tuple[list, str]:
        """Command line and stdin prompt for the Claude Code CLI (print mode)."""
        cmd = [self._backend, "-p"]  # backend is the path to the claude binary
        if stream:
            cmd += ["--output-format", "stream-json", "--verbose", "--include-partial-messages"]
        else:
            cmd += ["--output-format", "json"]
        if self.model:
            cmd += ["--model", self.model]
        # Fold the agent's system prompt into the message turn. Passing it via
        # --append-system-prompt buries the instruction beneath Claude Code's own
        # interactive base prompt, which makes the model ask for confirmation
        # instead of executing the task. Inlining the directive keeps it imperative.
        #
        # The preamble makes the CLI behave like a plain completion API: other
        # providers treat the system prompt as a standing order and just produce
        # the artifact; the `claude` CLI is interactive by default and will ask
        # clarifying questions unless told to act. This keeps behavior consistent.
        prompt = _cli_prompt(system, user)
        return cmd, prompt

    def _stream_claude_cli(self, system: str, user: str) -> Iterator[str]:
        """Stream text deltas from `claude -p --output-format stream-json --include-partial-messages`.
        Same process handling as _stream_cli: a timeout kills the process, stderr goes to a
        temp file (a full stderr pipe would stall the child), and cleanup always runs."""
        label = "Claude Code CLI"
        cmd, prompt = self._claude_cli_call(system, user, stream=True)
        err_file = tempfile.TemporaryFile(mode="w+", encoding="utf-8")  # noqa: SIM115  closed in the finally block or on the Popen error path
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err_file,
                                    text=True, encoding="utf-8", env=_cli_env("claude"))
        except OSError as e:
            err_file.close()
            raise LLMError(f"Failed to invoke the {label}: {e}") from e
        timed_out = threading.Event()

        def expire() -> None:
            timed_out.set()
            proc.kill()

        timer = threading.Timer(self.timeout, expire)
        timer.daemon = True
        timer.start()
        feeder = _feed_stdin(proc.stdin, prompt)
        streamed = False
        rc = None
        try:
            if proc.stdout is None:
                raise LLMError(f"The {label} has no output pipe.")
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    evt = json.loads(line)
                except json.JSONDecodeError:
                    continue
                kind = evt.get("type")
                if kind == "stream_event":
                    inner = evt.get("event") or {}
                    delta = inner.get("delta") or {}
                    if inner.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                        text = delta.get("text") or ""
                        if text:
                            streamed = True
                            yield text
                elif kind == "result":
                    usage = evt.get("usage") or {}
                    self.last_usage = {
                        "input": int(usage.get("input_tokens", 0)) + int(usage.get("cache_read_input_tokens", 0))
                        + int(usage.get("cache_creation_input_tokens", 0)),
                        "output": int(usage.get("output_tokens", 0)),
                    }
                    if evt.get("is_error"):
                        raise LLMError(f"Claude Code CLI error: {evt.get('result') or 'unknown'}")
                    if not streamed and evt.get("result"):  # older CLIs without partial messages
                        yield evt["result"]
            rc = proc.wait()
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            feeder.join(timeout=5)
            err_file.seek(0)
            stderr = err_file.read().strip()
            err_file.close()
        if timed_out.is_set():
            raise TimeoutError(f"The {label} did not answer within {self.timeout:.0f}s")
        if rc != 0 and not streamed:
            raise LLMError(f"{label} failed (exit {rc}): {stderr}")

    def _complete_claude_cli(self, system: str, user: str) -> str:
        """Run the prompt through the Claude Code CLI in non-interactive print mode.

        Uses the user's `claude` login (subscription): no API key, no per-token billing.
        The prompt is passed on stdin (not argv) to avoid length/quoting limits.
        """
        cmd, prompt = self._claude_cli_call(system, user, stream=False)
        try:
            proc = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=self.timeout,
                env=_cli_env("claude"),
            )
        except subprocess.TimeoutExpired as e:
            raise TimeoutError(f"The Claude Code CLI did not answer within {self.timeout:.0f}s") from e
        except OSError as e:
            raise LLMError(f"Failed to invoke the Claude Code CLI: {e}") from e
        if proc.returncode != 0:
            stderr = (proc.stderr or "").strip()
            hint = ""
            if "login" in stderr.lower() or "auth" in stderr.lower() or not stderr:
                hint = " you may need to run `claude login`."
            raise LLMError(f"Claude Code CLI failed (exit {proc.returncode}): {stderr}{hint}")
        out = (proc.stdout or "").strip()
        if not out:
            raise LLMError("Claude Code CLI returned no output.")
        try:
            data = json.loads(out)
        except json.JSONDecodeError as e:
            raise LLMError(f"Could not parse Claude Code CLI output as JSON: {e}") from e
        # The print-mode JSON envelope carries the assistant text in "result".
        text = data.get("result") if isinstance(data, dict) else None
        if not text:
            raise LLMError(f"Claude Code CLI JSON had no 'result' text: {out[:200]}")
        usage = data.get("usage") or {}
        self.last_usage = {
            "input": int(usage.get("input_tokens", 0)) + int(usage.get("cache_read_input_tokens", 0))
            + int(usage.get("cache_creation_input_tokens", 0)),
            "output": int(usage.get("output_tokens", 0)),
        }
        return text

    def _complete_anthropic(self, system: str, user: str) -> str:
        resp = self._backend.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            **self._temperature_kw(),
        )
        u = getattr(resp, "usage", None)
        self.last_usage = {"input": getattr(u, "input_tokens", 0) or 0, "output": getattr(u, "output_tokens", 0) or 0}
        return "".join(getattr(b, "text", "") or "" for b in resp.content)

    def _complete_openai_shape(self, system: str, user: str) -> str:
        resp = self._backend.chat.completions.create(
            model=self.model,
            max_tokens=self.max_tokens,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            **self._temperature_kw(),
        )
        u = getattr(resp, "usage", None)
        self.last_usage = {"input": getattr(u, "prompt_tokens", 0) or 0, "output": getattr(u, "completion_tokens", 0) or 0}
        return resp.choices[0].message.content or ""

    def _complete_gemini(self, system: str, user: str) -> str:
        from google.genai import types  # type: ignore
        resp = self._backend.models.generate_content(
            model=self.model,
            contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system,
                max_output_tokens=self.max_tokens,
                **self._temperature_kw(),
            ),
        )
        u = getattr(resp, "usage_metadata", None)
        self.last_usage = {"input": getattr(u, "prompt_token_count", 0) or 0,
                           "output": getattr(u, "candidates_token_count", 0) or 0}
        return resp.text or ""
