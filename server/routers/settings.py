"""Settings: model connections, per-role routing and the streaming playground.

Keys are stored in the `connection` table and never returned: responses expose
`has_key` and the last four characters only.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import urllib.request
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session, select

from core import model_catalog
from core.llm_client import OPENAI_COMPAT_ALIASES, ollama_local_base

from .. import keystore, llm
from ..db import get_session
from ..models import Connection
from ..models.base import now
from ..models.settings_extra import RoleDefault
from ..providers_guard import check_provider

router = APIRouter(prefix="/settings", tags=["settings"])

ROLES = ["architect", "scribe", "editor", "guardian", "curator", "researcher"]

# --------------------------------------------------------------- provider catalogue

PROVIDERS: list[dict[str, Any]] = [
    {"id": "ollama_cloud", "label": "Ollama Cloud", "description": "Hosted open models on ollama.com.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://ollama.com/v1",
     "default_model": "gpt-oss:120b", "help_url": "https://ollama.com/settings/keys"},
    {"id": "ollama", "label": "Ollama (local)", "description": "Free and private, on this machine.",
     "fields": ["base_url", "default_model"], "needs_key": False, "default_base_url": "http://localhost:11434",
     "default_model": "llama3.2", "help_url": "https://ollama.com/download"},
    {"id": "claude_cli", "label": "Claude Code login", "description": "Uses your Claude subscription through the claude CLI.",
     "fields": ["default_model"], "needs_key": False, "default_base_url": "",
     "default_model": "", "help_url": "https://docs.claude.com/claude-code"},
    {"id": "codex_cli", "label": "Codex login", "description": "Uses your ChatGPT or OpenAI login through the codex CLI. No API key.",
     "fields": ["default_model"], "needs_key": False, "default_base_url": "",
     "default_model": "", "help_url": "https://github.com/openai/codex"},
    {"id": "cursor_cli", "label": "Cursor login", "description": "Uses your Cursor subscription through the cursor-agent CLI. No API key.",
     "fields": ["default_model"], "needs_key": False, "default_base_url": "",
     "default_model": "", "help_url": "https://cursor.com/cli"},
    {"id": "copilot_cli", "label": "GitHub Copilot login", "description": "Uses your GitHub Copilot subscription through the copilot CLI. No API key.",
     "fields": ["default_model"], "needs_key": False, "default_base_url": "", "default_model": "",
     "help_url": "https://github.com/features/copilot/cli"},
    {"id": "opencode_cli", "label": "opencode login", "description": "Uses the providers you signed into with the opencode CLI. No API key.",
     "fields": ["default_model"], "needs_key": False, "default_base_url": "", "default_model": "",
     "help_url": "https://opencode.ai"},
    {"id": "qwen_cli", "label": "Qwen Code login", "description": "Uses your Qwen account through the qwen CLI. No API key.",
     "fields": ["default_model"], "needs_key": False, "default_base_url": "", "default_model": "",
     "help_url": "https://github.com/QwenLM/qwen-code"},
    {"id": "kimi_cli", "label": "Kimi CLI login", "description": "Uses your Kimi account through the kimi CLI. No API key.",
     "fields": ["default_model"], "needs_key": False, "default_base_url": "", "default_model": "",
     "help_url": "https://www.kimi.com"},
    {"id": "amp_cli", "label": "Amp login", "description": "Uses your Amp account through the amp CLI. No API key.",
     "fields": ["default_model"], "needs_key": False, "default_base_url": "", "default_model": "",
     "help_url": "https://ampcode.com"},
    {"id": "gemini_cli", "label": "Gemini CLI login", "description": "Uses your Google sign-in through the gemini CLI. No API key.",
     "fields": ["default_model"], "needs_key": False, "default_base_url": "",
     "default_model": "", "help_url": "https://github.com/google-gemini/gemini-cli"},
    {"id": "anthropic", "label": "Anthropic", "description": "Claude models with an API key.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "",
     "default_model": "claude-sonnet-5-5", "help_url": "https://console.anthropic.com/settings/keys"},
    {"id": "openai", "label": "OpenAI", "description": "GPT models with an API key.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "",
     "default_model": "gpt-6.1-sol", "help_url": "https://platform.openai.com/api-keys"},
    {"id": "gemini", "label": "Google Gemini", "description": "Gemini models from Google AI Studio.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "",
     "default_model": "gemini-3.8-flash", "help_url": "https://aistudio.google.com/apikey"},
    {"id": "vertex", "label": "Google Vertex AI",
     "description": "Gemini and partner models on Google Cloud, using your gcloud sign-in (ADC). No API key.",
     "fields": ["base_url", "default_model"], "needs_key": False,
     "labels": {"base_url": "Project id", "default_model": "Model id"},
     "default_base_url": "", "default_model": "gemini-2.5-flash",
     "help_url": "https://cloud.google.com/vertex-ai/generative-ai/docs/start/quickstarts/quickstart-multimodal"},
    {"id": "openrouter", "label": "OpenRouter", "description": "Hundreds of models behind one key.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://openrouter.ai/api/v1",
     "default_model": "~anthropic/claude-sonnet-latest", "help_url": "https://openrouter.ai/keys"},
    {"id": "groq", "label": "Groq", "description": "Very fast open models.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://api.groq.com/openai/v1",
     "default_model": "llama-3.3-70b-versatile", "help_url": "https://console.groq.com/keys"},
    {"id": "deepseek", "label": "DeepSeek", "description": "DeepSeek chat and reasoning models.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://api.deepseek.com",
     "default_model": "deepseek-flash", "help_url": "https://platform.deepseek.com/api_keys"},
    {"id": "mistral", "label": "Mistral", "description": "Mistral's hosted models.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://api.mistral.ai/v1",
     "default_model": "mistral-large-latest", "help_url": "https://console.mistral.ai/api-keys"},
    {"id": "azure", "label": "Azure OpenAI", "description": "OpenAI models deployed in your Azure subscription.",
     "fields": ["base_url", "api_key", "default_model"], "needs_key": True,
     "labels": {"base_url": "Endpoint", "default_model": "Deployment name"},
     "default_base_url": "https://YOUR-RESOURCE.openai.azure.com", "default_model": "",
     "help_url": "https://learn.microsoft.com/azure/ai-services/openai/quickstart"},
    {"id": "azure_foundry", "label": "Azure AI Foundry",
     "description": "Llama, Mistral, DeepSeek, Phi, Grok and other models deployed in Azure AI Foundry. Key, or Entra ID sign-in.",
     "fields": ["base_url", "api_key", "default_model"], "needs_key": False,
     "labels": {"base_url": "Models endpoint", "api_key": "API key (blank = Entra ID sign-in)", "default_model": "Deployment name"},
     "default_base_url": "https://YOUR-RESOURCE.services.ai.azure.com/models", "default_model": "",
     "help_url": "https://learn.microsoft.com/azure/ai-foundry/model-inference/overview"},
    {"id": "bedrock", "label": "AWS Bedrock", "description": "Claude, Llama, Nova, Mistral and DeepSeek on AWS, using your AWS credentials (env, profile or SSO).",
     "fields": ["base_url", "default_model"], "needs_key": False,
     "labels": {"base_url": "AWS region", "default_model": "Model id"},
     "default_base_url": "us-east-1", "default_model": "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
     "help_url": "https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html"},
    {"id": "xai", "label": "xAI Grok", "description": "Grok models from xAI.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://api.x.ai/v1",
     "default_model": "grok-4.7", "help_url": "https://console.x.ai/team/default/api-keys"},
    {"id": "perplexity", "label": "Perplexity", "description": "Sonar models with live web search.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://api.perplexity.ai",
     "default_model": "sonar-pro", "help_url": "https://www.perplexity.ai/settings/api"},
    {"id": "together", "label": "Together AI", "description": "Open models, fast and cheap.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://api.together.ai/v1",
     "default_model": "MiniMaxAI/MiniMax-M3.1-Flash", "help_url": "https://api.together.ai/settings/projects/~current/api-keys"},
    {"id": "fireworks", "label": "Fireworks", "description": "Hosted open models.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://api.fireworks.ai/inference/v1",
     "default_model": "accounts/fireworks/models/llama-v3p3-70b-instruct", "help_url": "https://fireworks.ai/account/api-keys"},
    {"id": "nvidia", "label": "NVIDIA NIM", "description": "NVIDIA-hosted open models.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://integrate.api.nvidia.com/v1",
     "default_model": "meta/llama-3.3-70b-instruct", "help_url": "https://build.nvidia.com"},
    {"id": "kimi", "label": "Kimi", "description": "Moonshot's Kimi models.",
     "fields": ["api_key", "default_model"], "needs_key": True, "default_base_url": "https://api.moonshot.ai/v1",
     "default_model": "kimi-k2-0905-preview", "help_url": "https://platform.moonshot.ai/console/api-keys"},
    {"id": "runway", "label": "Runway", "description": "Image generation for covers, portraits and scenes.",
     "fields": ["api_key"], "needs_key": True, "default_base_url": "", "capability": "images",
     "default_model": "gen4_image", "help_url": "https://dev.runwayml.com"},
    {"id": "google_flow", "label": "Google Flow (useapi.net)",
     "description": "Unofficial: generates images with your own Google Flow account through useapi.net. "
                    "Needs a useapi.net token and a Google AI plan; Google may rate-limit the account.",
     "fields": ["api_key", "base_url"], "needs_key": True, "default_base_url": "", "capability": "images",
     "labels": {"api_key": "useapi.net API token", "base_url": "Google account email (optional)"},
     "default_model": "nano-banana-2", "help_url": "https://useapi.net/docs/start-here/setup-google-flow"},
    {"id": "higgsfield", "label": "Higgsfield", "description": "Image generation (Soul models). Key as KEY_ID:KEY_SECRET.",
     "fields": ["api_key"], "needs_key": True, "default_base_url": "", "capability": "images",
     "labels": {"api_key": "Key ID:Secret"},
     "default_model": "higgsfield-ai/soul/v2/standard", "help_url": "https://cloud.higgsfield.ai"},
    {"id": "elevenlabs", "label": "ElevenLabs", "description": "Audiobook narration with ElevenLabs voices.",
     "fields": ["api_key"], "needs_key": True, "default_base_url": "", "capability": "audio",
     "default_model": "eleven_multilingual_v2", "help_url": "https://elevenlabs.io/app/settings/api-keys"},
    {"id": "openai_tts", "label": "OpenAI TTS", "description": "Audiobook narration only. Optional: your OpenAI "
     "connection already works for narration; add this to use a separate key.",
     "fields": ["api_key"], "needs_key": True, "default_base_url": "", "capability": "audio",
     "default_model": "gpt-4o-mini-tts", "help_url": "https://platform.openai.com/api-keys"},
    {"id": "lmstudio", "label": "LM Studio", "description": "A local server from LM Studio.",
     "fields": ["base_url", "default_model"], "needs_key": False, "default_base_url": "http://localhost:1234/v1",
     "default_model": "local-model", "help_url": "https://lmstudio.ai/docs/local-server"},
    {"id": "openai_compatible", "label": "Custom endpoint", "description": "Any OpenAI-compatible /v1 API.",
     "fields": ["base_url", "api_key", "default_model"], "needs_key": False, "default_base_url": "",
     "default_model": "", "help_url": "https://platform.openai.com/docs/api-reference/chat"},
]
# Groups for the Connections list (search + group headers). Every entry belongs to one.
GROUP_OF = {
    "claude_cli": "CLI logins", "codex_cli": "CLI logins", "cursor_cli": "CLI logins", "gemini_cli": "CLI logins",
    "copilot_cli": "CLI logins", "opencode_cli": "CLI logins", "qwen_cli": "CLI logins", "kimi_cli": "CLI logins",
    "amp_cli": "CLI logins",
    "anthropic": "Model makers", "openai": "Model makers", "gemini": "Model makers", "xai": "Model makers",
    "kimi": "Model makers", "deepseek": "Model makers", "mistral": "Model makers",
    "azure": "Clouds", "azure_foundry": "Clouds", "bedrock": "Clouds", "vertex": "Clouds",
    "ollama": "Local runtimes", "lmstudio": "Local runtimes", "openai_compatible": "Local runtimes",
    "ollama_cloud": "Inference hosts", "openrouter": "Gateways", "perplexity": "Model makers",
    "runway": "Image and audio", "google_flow": "Image and audio", "higgsfield": "Image and audio",
    "elevenlabs": "Image and audio", "openai_tts": "Image and audio",
}
# Native-key OpenAI-compatible providers added in this round: (label, group, description, help_url).
COMPAT_META = {
    "cerebras": ("Cerebras", "Inference hosts", "Very fast open models on Cerebras hardware.", "https://inference-docs.cerebras.ai/console/api-keys"),
    "sambanova": ("SambaNova", "Inference hosts", "Open models on SambaNova Cloud.", "https://docs.sambanova.ai/docs/en/get-started/api-keys-urls"),
    "huggingface": ("Hugging Face", "Inference hosts", "Models through the Hugging Face inference router.", "https://huggingface.co/settings/tokens"),
    "cohere": ("Cohere", "Model makers", "Command models through Cohere's OpenAI-compatible API.", "https://dashboard.cohere.com/api-keys"),
    "qwen": ("Qwen (Alibaba DashScope)", "Model makers", "Qwen models on DashScope, international region.", "https://www.alibabacloud.com/help/en/model-studio/get-api-key"),
    "zhipu": ("Zhipu GLM", "Model makers", "GLM models from Zhipu AI (bigmodel.cn).", "https://open.bigmodel.cn/usercenter/apikeys"),
    "deepinfra": ("DeepInfra", "Inference hosts", "Open models at low cost.", "https://deepinfra.com/dash/api_keys"),
    "novita": ("Novita AI", "Inference hosts", "Open models over an OpenAI-compatible API.", "https://novita.ai/settings/key-management"),
    "hyperbolic": ("Hyperbolic", "Inference hosts", "Open models on Hyperbolic.", "https://app.hyperbolic.xyz/settings"),
    "nebius": ("Nebius Token Factory", "Inference hosts", "Open models on Nebius AI Studio.", "https://studio.nebius.com"),
    "baseten": ("Baseten", "Inference hosts", "Model APIs on Baseten.", "https://app.baseten.co/settings/api_keys"),
    "featherless": ("Featherless", "Inference hosts", "A large catalogue of open-weight models.", "https://featherless.ai/account/api-keys"),
    "chutes": ("Chutes", "Inference hosts", "Open models served on Chutes.", "https://chutes.ai"),
    "inference_net": ("Inference.net", "Inference hosts", "Open models over an OpenAI-compatible API.", "https://inference.net"),
    "lambda": ("Lambda", "Inference hosts", "Inference API from Lambda.", "https://cloud.lambda.ai/api-keys"),
    "scaleway": ("Scaleway Generative APIs", "Inference hosts", "Open models hosted in Europe by Scaleway.", "https://console.scaleway.com/generative-api"),
    "ovhcloud": ("OVHcloud AI Endpoints", "Inference hosts", "Open models hosted by OVHcloud.", "https://endpoints.ai.cloud.ovh.net"),
    "digitalocean": ("DigitalOcean Serverless Inference", "Inference hosts", "Serverless inference on DigitalOcean.", "https://cloud.digitalocean.com/gen-ai"),
    "cloudflare": ("Cloudflare Workers AI", "Inference hosts", "Workers AI models. Needs your account id in the endpoint.", "https://dash.cloudflare.com/profile/api-tokens"),
    "siliconflow": ("SiliconFlow", "Inference hosts", "Open models hosted in China.", "https://cloud.siliconflow.cn/account/ak"),
    "friendli": ("FriendliAI", "Inference hosts", "Serverless open models on Friendli.", "https://friendli.ai/docs"),
    "venice": ("Venice AI", "Inference hosts", "Private open-model inference.", "https://venice.ai/settings/api"),
    "inception": ("Inception (Mercury)", "Model makers", "Mercury diffusion language models.", "https://platform.inceptionlabs.ai"),
    "upstage": ("Upstage Solar", "Model makers", "Solar models from Upstage.", "https://console.upstage.ai/api-keys"),
    "minimax": ("MiniMax", "Model makers", "MiniMax text models (international endpoint).", "https://platform.minimax.io"),
    "ai21": ("AI21 Labs", "Model makers", "Jamba models from AI21.", "https://studio.ai21.com/account/api-key"),
    "writer": ("Writer (Palmyra)", "Model makers", "Palmyra enterprise models from Writer.", "https://app.writer.com"),
    "reka": ("Reka", "Model makers", "Reka multimodal models.", "https://platform.reka.ai"),
    "sarvam": ("Sarvam AI", "Model makers", "Indian-language models from Sarvam.", "https://dashboard.sarvam.ai"),
    "krutrim": ("Krutrim (Ola)", "Model makers", "Krutrim Cloud models.", "https://cloud.olakrutrim.com"),
    "stepfun": ("StepFun", "Model makers", "Step models from StepFun.", "https://platform.stepfun.com"),
    "lingyi": ("01.AI (Lingyiwanwu)", "Model makers", "Yi models from 01.AI.", "https://platform.lingyiwanwu.com"),
    "qianfan": ("Baidu Qianfan", "Clouds", "ERNIE models on Baidu Qianfan (v2 API).", "https://console.bce.baidu.com/qianfan"),
    "volcengine": ("Volcengine Ark (Doubao)", "Clouds", "Doubao models on Volcengine Ark. Use your endpoint id as the model.", "https://console.volcengine.com/ark"),
    "hunyuan": ("Tencent Hunyuan", "Clouds", "Hunyuan models on Tencent Cloud.", "https://console.cloud.tencent.com/hunyuan"),
    "vercel_gateway": ("Vercel AI Gateway", "Gateways", "One key for many providers through Vercel's gateway.", "https://vercel.com/docs/ai-gateway"),
    "litellm": ("LiteLLM proxy", "Gateways", "Your own LiteLLM proxy. Set its URL (default localhost:4000).", "https://docs.litellm.ai/docs/proxy/quick_start"),
    "portkey": ("Portkey", "Gateways", "Portkey gateway with routing and logging.", "https://app.portkey.ai"),
    "requesty": ("Requesty", "Gateways", "Model router with one key.", "https://app.requesty.ai"),
    "helicone": ("Helicone AI Gateway", "Gateways", "Gateway with request logging and cost tracking.", "https://docs.helicone.ai"),
    "cloudflare_gateway": ("Cloudflare AI Gateway", "Gateways", "Cloudflare AI Gateway in front of your provider. Set the gateway URL with your account and gateway ids.", "https://developers.cloudflare.com/ai-gateway"),
    "opper": ("Opper", "Gateways", "Opper model gateway.", "https://platform.opper.ai"),
    "inworld": ("Inworld", "Gateways", "Inworld model gateway.", "https://platform.inworld.ai"),
    "databricks": ("Databricks Model Serving", "Enterprise clouds", "Serving endpoints in your Databricks workspace. Set the workspace URL.", "https://docs.databricks.com/en/machine-learning/model-serving"),
    "snowflake": ("Snowflake Cortex", "Enterprise clouds", "Cortex LLM REST API in your Snowflake account. Set the account URL.", "https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-rest-api"),
    "vllm": ("vLLM server", "Local runtimes", "Your own vLLM OpenAI server. No key needed.", "https://docs.vllm.ai"),
    "llamacpp": ("llama.cpp server", "Local runtimes", "llama-server from llama.cpp. No key needed.", "https://github.com/ggml-org/llama.cpp"),
    "localai": ("LocalAI", "Local runtimes", "LocalAI server. No key needed.", "https://localai.io"),
    "jan": ("Jan", "Local runtimes", "Jan's local API server. No key needed.", "https://jan.ai"),
    "koboldcpp": ("KoboldCpp", "Local runtimes", "KoboldCpp OpenAI-compatible server. No key needed.", "https://github.com/LostRuins/koboldcpp"),
    "textgen_webui": ("text-generation-webui", "Local runtimes", "oobabooga's server with the OpenAI extension. No key needed.", "https://github.com/oobabooga/text-generation-webui"),
    "gpt4all": ("GPT4All", "Local runtimes", "GPT4All local API server. No key needed.", "https://www.nomic.ai/gpt4all"),
    "docker_model_runner": ("Docker Model Runner", "Local runtimes", "Models run by Docker Desktop. No key needed.", "https://docs.docker.com/ai/model-runner"),
}
_LOCAL_COMPAT = {"vllm", "llamacpp", "localai", "jan", "koboldcpp", "textgen_webui", "gpt4all", "docker_model_runner"}
_NEEDS_BASE = {"cloudflare", "cloudflare_gateway", "litellm", "databricks", "snowflake"}
for _pid, (_label, _group, _desc, _help) in COMPAT_META.items():
    _base, _model, _key_env = OPENAI_COMPAT_ALIASES[_pid]
    PROVIDERS.append({
        "id": _pid, "label": _label, "description": _desc,
        "fields": (["base_url", "default_model"] if _pid in _LOCAL_COMPAT
                   else ["base_url", "api_key", "default_model"] if _pid in _NEEDS_BASE
                   else ["api_key", "default_model"]),
        "needs_key": _pid not in _LOCAL_COMPAT,
        "default_base_url": _base, "default_model": _model, "help_url": _help,
    })
    GROUP_OF[_pid] = _group
for _p in PROVIDERS:
    _p.setdefault("group", GROUP_OF.get(_p["id"], "Model makers"))
PROVIDER_IDS = {p["id"] for p in PROVIDERS}
# Image-only and audio-only services (Runway, ElevenLabs...) can never be the default *writing* model.
IMAGE_ONLY = {p["id"] for p in PROVIDERS if p.get("capability") in ("images", "audio")}
_BY_ID = {p["id"]: p for p in PROVIDERS}


@router.get("/providers")
def providers() -> list[dict]:
    return PROVIDERS


# --------------------------------------------------------------- desktop memory-only keys

class SessionKeysIn(BaseModel):
    keys: dict[str, str]


def _desktop_only() -> None:
    if not keystore.desktop_mode():
        raise HTTPException(404, "Session keys exist only in the desktop app.")


@router.get("/desktop/session-keys")
def session_keys() -> dict:
    """Which providers have a key in memory. Values are never returned."""
    _desktop_only()
    return {"providers": keystore.store.providers()}


@router.put("/desktop/session-keys")
def put_session_keys(body: SessionKeysIn) -> dict:
    """Replace the in-memory keys. The shell's keychain is the source; nothing is written to the database."""
    _desktop_only()
    if len(body.keys) > 200:
        raise HTTPException(422, "Too many keys.")
    try:
        keystore.store.replace(body.keys)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"providers": keystore.store.providers()}


# --------------------------------------------------------------- schemas

class ConnectionIn(BaseModel):
    provider: str
    label: str = ""
    base_url: str = ""
    api_key: str = ""
    default_model: str = ""
    is_default: Optional[bool] = None


class ConnectionPatch(BaseModel):
    label: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None  # empty keeps the stored key
    default_model: Optional[str] = None


def out(c: Connection) -> dict:
    key = keystore.resolve_key(c.provider, c.api_key)
    return {
        "id": c.id, "provider": c.provider, "label": c.label or _BY_ID.get(c.provider, {}).get("label", c.provider),
        "base_url": c.base_url, "default_model": c.default_model, "is_default": c.is_default,
        "has_key": bool(key), "key_last4": key[-4:] if len(key) >= 8 else "",
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


# --------------------------------------------------------------- auto-detection

_probe_cache: dict[str, tuple[float, bool]] = {}


def _probe_local_ollama(base: str) -> bool:
    hit = _probe_cache.get(base)
    if hit and time.monotonic() - hit[0] < 30:
        return hit[1]
    try:
        with urllib.request.urlopen(f"{base}/api/tags", timeout=0.6):  # noqa: S310 - local probe
            ok = True
    except Exception:  # noqa: BLE001
        ok = False
    _probe_cache[base] = (time.monotonic(), ok)
    return ok


def _has_claude_cli() -> bool:
    return shutil.which("claude") is not None


# CLI-login providers offered in the UI only when their binary is on PATH.
CLI_OFFER_BINARIES = {"codex_cli": "codex", "cursor_cli": "cursor-agent", "gemini_cli": "gemini",
                      "copilot_cli": "copilot", "opencode_cli": "opencode", "qwen_cli": "qwen",
                      "kimi_cli": "kimi", "amp_cli": "amp"}


def _has_cli(provider: str) -> bool:
    if provider == "claude_cli":
        return _has_claude_cli()
    return shutil.which(CLI_OFFER_BINARIES[provider]) is not None


def ensure_detected(session: Session) -> list[dict]:
    """Create an Ollama Cloud connection from OLLAMA_API_KEY, and return offers for
    local Ollama / Claude Code that the user can add with one click."""
    conns = {c.provider: c for c in session.exec(select(Connection)).all()}
    key = os.environ.get("OLLAMA_API_KEY", "").strip()
    if key and "ollama_cloud" not in conns:
        c = Connection(provider="ollama_cloud", label="Ollama Cloud", base_url="",
                       api_key=_store_key("ollama_cloud", key), default_model=_BY_ID["ollama_cloud"]["default_model"],
                       is_default=not any(x.is_default for x in conns.values()))
        session.add(c)
        session.commit()
        conns["ollama_cloud"] = c
    elif key and keystore.desktop_mode():
        keystore.store.set("ollama_cloud", key)
    offers = []
    if "ollama" not in conns:
        base = ollama_local_base()
        if _probe_local_ollama(base):
            offers.append({"provider": "ollama", "label": "Ollama (local)", "base_url": base,
                           "reason": f"Ollama is answering on {base}."})
    for pid in ["claude_cli", *CLI_OFFER_BINARIES]:
        if pid not in conns and _has_cli(pid):
            offers.append({"provider": pid, "label": _BY_ID[pid]["label"], "base_url": "",
                           "reason": f"The {'claude' if pid == 'claude_cli' else CLI_OFFER_BINARIES[pid]} CLI is installed on this machine."})
    return offers


# --------------------------------------------------------------- connections CRUD

def _checked_base(url: str) -> str:
    try:
        return model_catalog.check_base_url(url)
    except ValueError as e:
        raise HTTPException(422, str(e))


def _store_key(provider: str, key: str) -> str:
    """Where a key goes. Desktop: the memory-only store, and the database keeps no key. Web: the row."""
    key = key.strip()
    if not keystore.desktop_mode():
        return key
    if key:
        keystore.store.set(provider, key)
    return ""


def _get(session: Session, cid: str) -> Connection:
    c = session.get(Connection, cid)
    if not c:
        raise HTTPException(404, "Connection not found")
    return c


@router.get("/connections")
def list_connections(session: Session = Depends(get_session)) -> dict:
    offers = ensure_detected(session)
    rows = session.exec(select(Connection).order_by(Connection.created_at)).all()
    return {"connections": [out(c) for c in rows], "detected": offers, "env_model": _env_model()}


def _env_model() -> bool:
    """True when the environment already names a writing model (fake, an explicit provider or a
    key), so the first-run picker is not needed. The bare Claude CLI fallback does not count:
    the picker offers it."""
    from core.llm_client import LLMClient
    from core.llm_fake import forced
    if forced():
        return True
    try:
        return LLMClient._resolve_provider() != "claude_cli"
    except Exception:
        return False


@router.post("/connections", status_code=201)
def create_connection(body: ConnectionIn, session: Session = Depends(get_session)) -> dict:
    if body.provider not in PROVIDER_IDS:
        raise HTTPException(422, f"Unknown provider '{body.provider}'")
    body.base_url = _checked_base(body.base_url)
    existing = session.exec(select(Connection).where(Connection.provider == body.provider)).first()
    if existing:  # one connection per provider: treat as update
        return update_connection(existing.id, ConnectionPatch(**body.model_dump(exclude={"provider", "is_default"})),
                                 session)
    has_default = session.exec(select(Connection).where(Connection.is_default == True)).first()  # noqa: E712
    c = Connection(provider=body.provider, label=body.label.strip(), base_url=body.base_url.strip(),
                   api_key=_store_key(body.provider, body.api_key), default_model=body.default_model.strip(),
                   is_default=body.provider not in IMAGE_ONLY and (bool(body.is_default) or not has_default))
    if c.is_default and has_default:
        for other in session.exec(select(Connection)).all():
            other.is_default = False
            session.add(other)
    session.add(c)
    session.commit()
    session.refresh(c)
    return out(c)


@router.patch("/connections/{cid}")
def update_connection(cid: str, body: ConnectionPatch, session: Session = Depends(get_session)) -> dict:
    c = _get(session, cid)
    if body.label is not None:
        c.label = body.label.strip()
    if body.base_url is not None:
        c.base_url = _checked_base(body.base_url)
    if body.default_model is not None:
        c.default_model = body.default_model.strip()
    if body.api_key:  # empty keeps the existing key
        c.api_key = _store_key(c.provider, body.api_key)
    session.add(c)
    session.commit()
    session.refresh(c)
    return out(c)


@router.delete("/connections/{cid}", status_code=204)
def delete_connection(cid: str, session: Session = Depends(get_session)):
    c = _get(session, cid)
    was_default = c.is_default
    keystore.store.delete(c.provider)
    session.delete(c)
    session.commit()
    if was_default:
        nxt = session.exec(select(Connection).where(Connection.provider.not_in(IMAGE_ONLY))
                           .order_by(Connection.created_at)).first()
        if nxt:
            nxt.is_default = True
            session.add(nxt)
            session.commit()


@router.post("/connections/{cid}/default")
def set_default(cid: str, session: Session = Depends(get_session)) -> dict:
    target = _get(session, cid)
    if target.provider in IMAGE_ONLY:
        raise HTTPException(400, f"{target.label or target.provider} makes images or audio, so it can't be the writing model.")
    for c in session.exec(select(Connection)).all():
        c.is_default = c.id == target.id
        session.add(c)
    session.commit()
    session.refresh(target)
    return out(target)


def _friendly(e: Exception) -> str:
    msg = str(e) or e.__class__.__name__
    low = msg.lower()
    if "401" in low or "unauthorized" in low or "invalid api key" in low or "authentication" in low:
        return "The key was refused. Check it and try again."
    if "connection" in low or "refused" in low or "timed out" in low:
        return "Couldn't reach the server. Is it running, and is the URL right?"
    if "404" in low or "not found" in low:
        return "The server answered but doesn't know that model."
    return msg[:240]


# Outcome of the last Test action per connection provider, for the offline notice. Only real
# provider calls the author asked for feed this; nothing pings the internet on its own.
_last_test: dict[str, dict] = {}


@router.get("/reachability")
def reachability() -> dict:
    """ok: some provider answered at its last test. unreachable: every tested provider failed to
    connect. failing: tests failed for other reasons (bad key, unknown model). unknown: nothing tested."""
    if not _last_test:
        return {"state": "unknown", "failing": []}
    if any(r["ok"] for r in _last_test.values()):
        return {"state": "ok", "failing": []}
    failing = sorted(p for p, r in _last_test.items() if not r["ok"])
    if all(r["unreachable"] for r in _last_test.values()):
        return {"state": "unreachable", "failing": failing}
    return {"state": "failing", "failing": failing}


@router.post("/connections/{cid}/test")
def test_connection(cid: str, session: Session = Depends(get_session)) -> dict:
    c = _get(session, cid)
    route = llm.route_for_connection(c)
    t0 = time.perf_counter()
    try:
        client = llm.client_for(route, max_tokens=40)
        text = client.complete(system="You are a terse assistant.",
                               user="Say hello to a novelist in one short sentence.")
    except Exception as e:  # noqa: BLE001
        friendly = _friendly(e)
        _last_test[c.provider] = {"ok": False, "unreachable": friendly.startswith("Couldn't reach")}
        return {"ok": False, "latency_ms": int((time.perf_counter() - t0) * 1000), "error": friendly,
                "model": route.model}
    _last_test[c.provider] = {"ok": True, "unreachable": False}
    secs = max(time.perf_counter() - t0, 1e-3)
    words = text.strip().split()
    return {"ok": True, "latency_ms": int(secs * 1000), "model": client.model,
            "sample": " ".join(words[:12]), "tokens_per_s": round(max(len(text) / 4, 1) / secs, 1),
            "error": None}


@router.get("/connections/{cid}/models")
def connection_models(cid: str, session: Session = Depends(get_session)) -> dict:
    c = _get(session, cid)
    if c.provider == "claude_cli":
        models = [{"id": m} for m in ("sonnet", "opus", "haiku")]
        return {"ok": True, "provider": c.provider, "endpoint": "", "models": models, "error": None,
                "default_model": c.default_model}
    try:
        base = model_catalog.check_base_url(c.base_url) or None
    except ValueError as e:  # a stored URL from before the rule: never send the key there
        return {"ok": False, "provider": c.provider, "endpoint": "", "models": [], "error": str(e),
                "default_model": c.default_model}
    if c.provider == "anthropic" or c.provider == "gemini":
        base = None
    res = model_catalog.list_models(c.provider, base_url=base, api_key=keystore.resolve_key(c.provider, c.api_key) or None)
    res["default_model"] = c.default_model
    return res


# --------------------------------------------------------------- per-role routing

class RoleIn(BaseModel):
    role: str
    provider: str = ""
    model: str = ""
    temperature: float = 0.7


def _role_out(role: str, rd: Optional[RoleDefault]) -> dict:
    return {"role": role, "provider": rd.provider if rd else "", "model": rd.model if rd else "",
            "temperature": rd.temperature if rd else 0.7}


@router.get("/roles")
def get_roles(session: Session = Depends(get_session)) -> list[dict]:
    rows = {r.role: r for r in session.exec(select(RoleDefault)).all()}
    return [_role_out(role, rows.get(role)) for role in ROLES]


@router.put("/roles")
def put_roles(body: list[RoleIn], session: Session = Depends(get_session)) -> list[dict]:
    for item in body:
        if item.role not in ROLES:
            raise HTTPException(422, f"Unknown role '{item.role}'")
        provider = check_provider(item.provider)
        rd = session.exec(select(RoleDefault).where(RoleDefault.role == item.role)).first() \
            or RoleDefault(role=item.role)
        rd.provider = provider
        rd.model = item.model.strip()
        rd.temperature = min(max(item.temperature, 0.0), 2.0)
        rd.updated_at = now()
        session.add(rd)
    session.commit()
    return get_roles(session)


# --------------------------------------------------------------- playground (SSE)

SAMPLES = {
    "architect": "Outline, in three short beats, a chapter where a lighthouse keeper finds a letter.",
    "scribe": "Write the first paragraph of a chapter set in a rain-soaked orchard.",
    "editor": "Tighten this sentence: 'She walked slowly and carefully across the very old bridge.'",
    "guardian": "List two continuity risks when a character changes their name mid-book.",
    "curator": "Describe the voice of this line in one sentence: 'The sea kept its own counsel.'",
    "researcher": "Give two facts about how 19th-century lighthouses were lit.",
}


class PlaygroundIn(BaseModel):
    connection_id: Optional[str] = None
    provider: Optional[str] = None
    model: str = ""
    role: Optional[str] = None
    prompt: str = ""
    max_tokens: int = 300


def _sse(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"


@router.post("/playground")
def playground(body: PlaygroundIn, session: Session = Depends(get_session)) -> StreamingResponse:
    route: Optional[llm.Route]
    if body.provider:
        check_provider(body.provider)
    if body.connection_id:
        route = llm.route_for_connection(_get(session, body.connection_id), body.model, "playground")
    elif body.provider:
        c = session.exec(select(Connection).where(Connection.provider == body.provider)).first()
        route = llm.route_for_connection(c, body.model, "playground") if c else llm.Route(body.provider, body.model)
    else:
        route = llm.resolve(session, role=body.role)
    prompt = body.prompt.strip() or SAMPLES.get(body.role or "", SAMPLES["scribe"])
    system = f"You are the {body.role or 'scribe'} in a novel-writing studio. Be brief."
    max_tokens = min(max(body.max_tokens, 16), 1200)

    def gen():
        t0 = time.perf_counter()
        chars = 0
        try:
            for chunk in llm.stream(route, system, prompt, max_tokens=max_tokens):
                chars += len(chunk)
                yield _sse({"text": chunk})
        except Exception as e:  # noqa: BLE001
            yield _sse({"error": _friendly(e)})
            return
        secs = max(time.perf_counter() - t0, 1e-3)
        yield _sse({"done": True, "provider": route.provider if route else "auto",
                    "model": route.model if route else "", "latency_ms": int(secs * 1000),
                    "tokens_per_s": round(max(chars / 4, 1) / secs, 1)})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
