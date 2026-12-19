from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse
from typing import Annotated, Literal

from pydantic import AliasChoices, Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[1] / ".env.local"


def is_placeholder_origin(value: str | None) -> bool:
    """True for an unset-looking or template origin, e.g. REPLACE_WITH_STABLE_API_DOMAIN."""
    text = str(value or "").strip()
    return "REPLACE_WITH" in text.upper()
# Anchored to this file, not the working directory: the API is launched from
# apps/api, so CWD-relative "apps/api/data" paths resolve to a stray
# apps/api/apps/api/data tree and split writes away from reads.
DATA_DIR = (
    Path(os.environ["HINAA_DATA_DIR"]).expanduser()
    if os.environ.get("HINAA_DATA_DIR")
    else Path(__file__).resolve().parents[1] / "data"
)
DEFAULT_LOCAL_DATABASE_URL = f"sqlite+pysqlite:///{Path.home() / '.hinaa' / 'hinaa.db'}"

# Official Anthropic defaults remain the safe default. The documented mwapi
# gateway publishes a different catalog; aliases preserve stale local browser
# preferences during the transition instead of sending unsupported model IDs.
# Current IDs per https://platform.claude.com/docs/en/about-claude/models/overview;
# the dated 4.x entries stay so previously saved selections keep resolving.
CLAUDE_DEFAULT_MODEL = "claude-sonnet-5-5"
CLAUDE_DEEP_MODEL = "claude-opus-5-5"
CLAUDE_FAST_MODEL = "claude-haiku-5-5"
OFFICIAL_CLAUDE_DEFAULT_MODELS = (
    "claude-sonnet-5-5,claude-opus-5-5,claude-haiku-5-5,"
    "claude-sonnet-4-20250514,claude-opus-4-20250514,claude-3-5-haiku-20241022"
)
MWAPI_CLAUDE_DEFAULT_MODELS = (
    "claude-sonnet-4-6,claude-opus-4-6,claude-haiku-4-5-20251001,claude-opus-5,claude-sonnet-5,claude-opus-4-8,claude-opus-4-7"
)
MWAPI_CLAUDE_MODEL_ALIASES = {
    "claude-sonnet-4-20250514": "claude-sonnet-4-6",
    "claude-opus-4-20250514": "claude-opus-4-6",
    "claude-3-5-haiku-20241022": "claude-haiku-4-5-20251001",
    "claude-haiku": "claude-haiku-4-5-20251001",
    "claude-haiku-4-5": "claude-haiku-4-5-20251001",
    "claude-sonnet": "claude-sonnet-4-6",
    "claude-opus": "claude-opus-4-6",
    "claude-3-5-sonnet": "claude-sonnet-4-6",
    "claude-3-7-sonnet": "claude-sonnet-5",
    "claude-3-opus": "claude-opus-4-6",
}


from hinaa_api.settings_properties import SettingsProperties as _SettingsProperties

class Settings(_SettingsProperties, BaseSettings):
    gmi_api_key: SecretStr | None = Field(None, validation_alias=AliasChoices('GMI_API_KEY', 'GMICLOUD_API_KEY', 'console_gmicloud_ai_api_key'))
    gmi_base_url: str = Field('https://api.gmi-serving.com/v1', validation_alias=AliasChoices('GMI_BASE_URL', 'console_gmicloud_ai_api_key_base_url'))
    gmi_model: str = Field('deepseek-ai/deepseek-v4.1-flash-1017', alias='GMI_MODEL')

    @property
    def gmi_configured(self) -> bool:
        return bool(self.gmi_api_key and self.gmi_api_key.get_secret_value().strip())

    @property
    def active_gmi_model(self) -> str:
        return self.gmi_model

    @property
    def active_gmi_base_url(self) -> str:
        from urllib.parse import urlparse
        value = self.gmi_base_url.strip().rstrip('/')
        if urlparse(value).hostname == 'console.gmicloud.ai':
            return 'https://api.gmi-serving.com/v1'
        return value

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
        populate_by_name=True,
    )

    provider_mode: Literal["gmi", "mock", "local", "groq", "openai", "custom", "real", "claude", "qwen", "agent-router", "cx-gateway", "gemini-live", "codecraft", "experiential", "ollama", "pgsgrove", "seekai", "tokentable", "xkiro", "cavoti", "apmix", "oxion", "articul8", "respan"] = Field(
        "gemini-live", alias="HINAA_PROVIDER_MODE"
    )
    azure_speech_key: SecretStr | None = Field(None, alias="AZURE_SPEECH_KEY")
    azure_speech_region: str | None = Field(None, alias="AZURE_SPEECH_REGION")
    gemini_api_key: SecretStr | None = Field(None, alias="GEMINI_API_KEY")
    gemini_model: str = Field("gemini-3.5-flash", alias="GEMINI_MODEL")
    gemini_planner_model: str = Field("gemini-3.5-flash", alias="GEMINI_PLANNER_MODEL")
    gemini_allowed_models_raw: str = Field(
        (
            "gemini-3.5-flash,gemini-3.5-flash-lite,gemini-3.8-flash,gemini-flash-latest,gemini-pro-latest,"
            "gemini-3.1-pro-preview,gemini-3.6-flash,gemini-3-flash-preview,gemini-flash-lite-latest,"
            "gemini-2.5-flash-lite,gemini-2.5-flash,gemini-2.5-pro,gemini-2.0-flash,gemini-2.0-flash-exp,"
            "gemini-2.0-flash-lite,gemini-1.5-flash,gemini-1.5-pro,gemini-3.8-flash-high"
        ),
        alias="GEMINI_ALLOWED_MODELS",
    )
    # Claude is an explicit HINAA provider. It accepts a standard Anthropic key
    # via ANTHROPIC_API_KEY for convenience, but never reuses ANTHROPIC_AUTH_TOKEN
    # because that token may belong to a separate Claude Code gateway/account.
    claude_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("HINAA_CLAUDE_API_KEY", "ANTHROPIC_API_KEY"),
    )
    claude_base_url: str = Field("https://api.anthropic.com", alias="HINAA_CLAUDE_BASE_URL")
    # auto uses the evidenced Claude-compatible Bearer route for mwapi.dev;
    # choose anthropic or openai-compatible explicitly to override.
    claude_protocol: Literal["auto", "anthropic", "openai-compatible"] = Field("auto", alias="HINAA_CLAUDE_PROTOCOL")
    # HINAA_CLAUDE_MODEL stays the backward-compatible override of the default tier.
    claude_model: str | None = Field(None, alias="HINAA_CLAUDE_MODEL")
    claude_model_default: str = Field(CLAUDE_DEFAULT_MODEL, alias="HINAA_CLAUDE_MODEL_DEFAULT")
    claude_model_deep: str = Field(CLAUDE_DEEP_MODEL, alias="HINAA_CLAUDE_MODEL_DEEP")
    claude_model_fast: str = Field(CLAUDE_FAST_MODEL, alias="HINAA_CLAUDE_MODEL_FAST")
    claude_thinking_effort: Literal["low", "medium", "high", "xhigh", "max"] = Field(
        "high", alias="HINAA_CLAUDE_THINKING_EFFORT"
    )
    # Only used for pre-adaptive models that still take manual extended thinking.
    claude_thinking_budget_tokens: int = Field(8000, ge=1024, alias="HINAA_CLAUDE_THINKING_BUDGET_TOKENS")
    claude_tool_max_steps: int = Field(8, ge=1, le=32, alias="HINAA_CLAUDE_TOOL_MAX_STEPS")
    claude_api_version: str = Field("2026-10-21", alias="HINAA_CLAUDE_API_VERSION")
    claude_prompt_cache_ttl: Literal["5m", "1h"] = Field("5m", alias="HINAA_CLAUDE_PROMPT_CACHE_TTL")
    # With a Claude key and no explicit HINAA_PROVIDER_MODE, Claude is the brain.
    claude_prefer_when_keyed: bool = Field(True, alias="HINAA_CLAUDE_PREFER_WHEN_KEYED")
    claude_allowed_models_raw: str = Field(
        OFFICIAL_CLAUDE_DEFAULT_MODELS,
        alias="HINAA_CLAUDE_ALLOWED_MODELS",
    )
    # QwenCloud supports the OpenAI-compatible Chat Completions contract. The
    # primary key name is HINAA_QWEN_API_KEY; QWEN_API_KEY and DASHSCOPE_API_KEY
    # remain accepted for the official dashboard and SDK environment examples.
    qwen_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("HINAA_QWEN_API_KEY", "QWEN_API_KEY", "DASHSCOPE_API_KEY"),
    )
    qwen_base_url: str = Field(
        "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        alias="HINAA_QWEN_BASE_URL",
    )
    qwen_model: str = Field("qwen3.7-plus", alias="HINAA_QWEN_MODEL")
    qwen_allowed_models_raw: str = Field(
        "qwen3.7-plus,qwen3.7-max,qwen3.5-flash,qwen3.6-plus",
        alias="HINAA_QWEN_ALLOWED_MODELS",
    )
    # Local ComfyUI remains private to this machine. Submitting multiple jobs
    # fills its queue promptly; GPU execution concurrency stays conservative by
    # default to avoid OOM on consumer cards such as an 8 GB RTX 4060.
    vmc_port: int = Field(39539, alias="HINAA_VMC_PORT")
    comfyui_base_url: str = Field("http://127.0.0.1:8188", alias="HINAA_COMFYUI_BASE_URL")
    comfyui_workflow_path: str | None = Field(None, alias="HINAA_COMFYUI_WORKFLOW_PATH")
    comfyui_ultra_workflow_path: str | None = Field(None, alias="HINAA_COMFYUI_ULTRA_WORKFLOW_PATH")
    comfyui_max_concurrent_jobs: int = Field(1, ge=1, le=4, alias="HINAA_COMFYUI_MAX_CONCURRENT_JOBS")
    groq_api_key: SecretStr | None = Field(None, alias="GROQ_API_KEY")
    groq_model: str = Field("llama-3.1-8b-instant", alias="GROQ_MODEL")
    openai_api_key: SecretStr | None = Field(None, alias="OPENAI_API_KEY")
    openai_model: str = Field("gpt-5-mini", alias="OPENAI_MODEL")
    # Fast brain for casual chat: reasoning models (cx/gpt-5.6-sol, agent
    # router) burn hidden tokens before the first visible one, which makes
    # small talk feel slow. Short social turns route to this non-reasoning
    # model when an OpenAI key is present; deep work keeps the reasoning brain.
    openai_fast_model: str = Field("gpt-5-mini", alias="HINAA_OPENAI_FAST_MODEL")
    openai_codex_api_key: SecretStr | None = Field(None, alias="OPENAI_CODEX_API_KEY")
    openai_codex_model: str = Field("gpt-5-mini", alias="OPENAI_CODEX_MODEL")
    openai_codex_base_url: str | None = Field(
        "https://growing-large-edges-airfare.trycloudflare.com/v1",
        alias="OPENAI_CODEX_BASE_URL",
    )
    openai_codex_allowed_models_raw: str = Field(
        (
            "auto,cx/gpt-5.6-sol,DeepSeek-V4-Flash,DeepSeek-V4-Pro,glm-5.1,glm-5.2,"
            "kat-coder-pro-v2.5,Kimi-K2.6,MiniMax-M3,Qwen3.5-397B-A17B,"
            "Qwen3.6-35B-A3B,sensenova-6.7-flash-lite,sensenova-u1-fast,"
            "step-3.5-flash,step-3.5-flash-2603,step-3.7-flash,step-router-v1,"
            "stepaudio-2.5-asr,stepaudio-2.5-chat,stepaudio-2.5-realtime,"
            "stepaudio-2.5-tts"
        ),
        alias="OPENAI_CODEX_ALLOWED_MODELS",
    )
    openai_key_source: Literal["auto", "primary", "codex"] = Field(
        "auto", alias="HINAA_OPENAI_KEY_SOURCE"
    )
    openai_allowed_models_raw: str = Field(
        "gpt-5-mini,gpt-5.6-luna,gpt-5.6-terra,gpt-5.6-sol,gpt-5.4-mini,gpt-5.4-nano",
        alias="HINAA_OPENAI_ALLOWED_MODELS",
    )
    # CX Gateway — separate provider for cx/gpt-5.6-sol and similar models
    # Set CX_GATEWAY_API_KEY + CX_GATEWAY_BASE_URL to enable.
    cx_gateway_api_key: SecretStr | None = Field(None, alias="CX_GATEWAY_API_KEY")
    cx_gateway_base_url: str | None = Field(None, alias="CX_GATEWAY_BASE_URL")
    cx_gateway_model: str = Field("cx/gpt-5.6-sol", alias="CX_GATEWAY_MODEL")
    cx_gateway_allowed_models_raw: str = Field(
        "cx/gpt-5.6-sol",
        alias="CX_GATEWAY_ALLOWED_MODELS",
    )
    agent_router_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "AGENT_ROUTER_API_KEY",
            "ROUTER_BYNARA_API_KEY",
            "ROUTER_BYNARA_AOI_kEY",
            "BYNARA_API_KEY",
            "ORCAROUTER_API_KEY",
        ),
    )
    agent_router_model: str = Field(
        "agnes-2.5-flash",
        validation_alias=AliasChoices("AGENT_ROUTER_MODEL", "ROUTER_BYNARA_MODEL", "BYNARA_MODEL"),
    )
    agent_router_base_url: str | None = Field(
        None,
        validation_alias=AliasChoices(
            "AGENT_ROUTER_BASE_URL",
            "ROUTER_BYNARA_BASE_URL",
            "BYNARA_BASE_URL",
            "ORCAROUTER_BASE_URL",
        ),
    )
    agent_router_allowed_models_raw: str = Field(
        (
            "agnes-2.5-flash,nemotron-3.5-lightning-free,laguna-s-2.1,ling-3.0-flash-fin-free,stepfun-3.7-flash,"
            "deepseek-v4-flash,deepseek-v4-pro,deepseek-v4.1-flash,deepseek-v4-flash-alibaba,deepseek-v4-pro-alibaba,deepseek-v4-flash-vision-exp,"
            "claude-sonnet-5,claude-opus-4.7,claude-opus-4.7-promo,claude-opus-4.8,claude-opus-5,claude-opus-5-promo,claude-fable-5,claude-fable-5.1,"
            "gpt-5.5,gpt-5.6-luna,gpt-5.6-sol,gpt-5.6-terra,gpt-6-astra,grok-4.6,kimi-k2.7-code,kimi-k3,minimax-m3,"
            "qwen3.7-flash,qwen3.8-flash,qwen3.8-max,qwen3.8-27b,qwen3.8-2.4t,qwen3.8-max-alibaba,"
            "glm-5.2,glm-5.3,glm-5.3-flash,gemini-3.8-flash-high,mimo-v2.5,mimo-v2.5-pro,muse-spark-1.2,muse-spark-1.3,tencent-hy4-preview"
        ),
        validation_alias=AliasChoices(
            "AGENT_ROUTER_ALLOWED_MODELS",
            "ROUTER_BYNARA_ALLOWED_MODELS",
            "BYNARA_ALLOWED_MODELS",
        ),
    )
    # CodeCraft API — 100M+ tokens, Claude Fable 5, and frontier models via codecraftapi.com
    codecraft_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "CODE_CRAFT_API_KEY",
            "CODE_CRAFTAI_API_KEY",
            "CODECRAFT_API_KEY",
        ),
    )
    codecraft_base_url: str | None = Field(
        "https://codecraftapi.com/v1",
        validation_alias=AliasChoices(
            "CODE_CRAFT_BASE_URL",
            "CODE_CRAFTAI_BASE_URL",
            "CODECRAFT_BASE_URL",
        ),
    )
    codecraft_model: str = Field(
        "claude-fable-5",
        validation_alias=AliasChoices("CODE_CRAFT_MODEL", "CODE_CRAFTAI_MODEL", "CODECRAFT_MODEL"),
    )
    codecraft_allowed_models_raw: str = Field(
        (
            "claude-fable-5,claude-fable-5.1,claude-sonnet-5,claude-opus-5,"
            "claude-3-7-sonnet,claude-3-5-sonnet,gpt-5.6-sol,gpt-6-astra,"
            "gpt-5.5,gpt-4o,deepseek-chat,deepseek-v4-pro,deepseek-v4-flash,"
            "kimi-k3,qwen3.8-max,glm-5.3"
        ),
        validation_alias=AliasChoices(
            "CODE_CRAFT_ALLOWED_MODELS",
            "CODE_CRAFTAI_ALLOWED_MODELS",
            "CODECRAFT_ALLOWED_MODELS",
        ),
    )
    # Ollama Local Engine — fast, uncensored, zero-credit offline brain
    ollama_base_url: str = Field(
        "http://localhost:11434",
        validation_alias=AliasChoices("OLLAMA_BASE_URL", "HINAA_OLLAMA_BASE_URL"),
    )
    ollama_model: str = Field(
        "dolphin-mistral:7b",
        validation_alias=AliasChoices("OLLAMA_MODEL", "HINAA_OLLAMA_MODEL"),
    )
    ollama_allowed_models_raw: str = Field(
        "*",
        validation_alias=AliasChoices("OLLAMA_ALLOWED_MODELS", "HINAA_OLLAMA_ALLOWED_MODELS"),
    )
    ollama_timeout_seconds: float = Field(
        120.0,
        validation_alias=AliasChoices("OLLAMA_TIMEOUT_SECONDS", "HINAA_OLLAMA_TIMEOUT_SECONDS"),
    )
    # Treg.to Agent Tool Gateway — unified proxy for 4,000+ catalog tools,
    # anti-bot residential scraping, Seedance 2.5, social media reels, and cloud integrations.
    treg_token: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("TREG_TOKEN", "HINAA_TREG_TOKEN", "TRIG_TOKEN", "TREG_TO_API_KEY"),
    )
    treg_base_url: str = Field(
        "https://treg.to",
        validation_alias=AliasChoices("TREG_BASE_URL", "HINAA_TREG_BASE_URL"),
    )
    # OmniRoute is a *local* fallback gateway (diegosouzapw/omniroute in a
    # container on this machine). It is opt-in and it is never a primary brain:
    # the ladder reaches it only after every configured premium brain has failed.
    omniroute_enabled: bool = Field(
        False,
        validation_alias=AliasChoices("HINAA_OMNIROUTE_ENABLED", "OMNIROUTE_ENABLED"),
    )
    omniroute_base_url: str = Field(
        "http://127.0.0.1:20128/v1",
        validation_alias=AliasChoices("HINAA_OMNIROUTE_BASE_URL", "OMNIROUTE_BASE_URL"),
    )
    # "auto" is OmniRoute's own selector: the gateway picks a live route for the
    # request instead of the app pinning one of the models behind it.
    omniroute_model: str = Field(
        "auto",
        validation_alias=AliasChoices("HINAA_OMNIROUTE_MODEL", "OMNIROUTE_MODEL"),
    )
    # The gateway keeps its upstream keys in its own local store and needs no
    # bearer token for loopback access, so this stays optional.
    omniroute_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("HINAA_OMNIROUTE_API_KEY", "OMNIROUTE_API_KEY"),
    )
    omniroute_timeout_seconds: float = Field(
        120.0,
        validation_alias=AliasChoices("HINAA_OMNIROUTE_TIMEOUT_SECONDS", "OMNIROUTE_TIMEOUT_SECONDS"),
    )
    # PGSGrove AI Gateway — high-speed frontier & open-weight models (glm-5.3-flash, deepseek-v4.1-flash)
    pgsgrove_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("PGSGROVE_API_KEY", "PGS_GROVE_API_KEY"),
    )
    pgsgrove_base_url: str = Field(
        "https://api.pgsgrove.com/v1",
        validation_alias=AliasChoices("PGSGROVE_BASE_URL", "PGS_GROVE_BASE_URL"),
    )
    pgsgrove_model: str = Field(
        "glm-5.3-flash",
        validation_alias=AliasChoices("PGSGROVE_MODEL", "PGS_GROVE_MODEL"),
    )
    pgsgrove_allowed_models_raw: str = Field(
        "glm-5.3-flash,deepseek-v4.1-flash,deepseek-v4.1-flash-turbo,deepseek-v4-flash-0731,deepseek-v4-flash-0731-turbo",
        validation_alias=AliasChoices("PGSGROVE_ALLOWED_MODELS", "PGS_GROVE_ALLOWED_MODELS"),
    )
    # SeekAI OneAPI Gateway
    seekai_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("SEEKAI_API_KEY", "SEEK_AI_API_KEY"),
    )
    seekai_base_url: str = Field(
        "https://seekai.cc/v1",
        validation_alias=AliasChoices("SEEKAI_BASE_URL", "SEEK_AI_BASE_URL"),
    )
    seekai_model: str = Field(
        "glm-5.3-flash",
        validation_alias=AliasChoices("SEEKAI_MODEL", "SEEK_AI_MODEL"),
    )
    seekai_allowed_models_raw: str = Field(
        "claude-sonnet,claude-sonnet-4-6,doubao-seed-2.0-code,claude-sonnet-4-20250514,deepseek-v4.1-flash,glm-5.3-flash,deepseek-ai/DeepSeek-V4-Flash-0731,hy4-preview-f,MiniMax-M2.7-highspeed,Qwen3.8-27B,hy3",
        validation_alias=AliasChoices("SEEKAI_ALLOWED_MODELS", "SEEK_AI_ALLOWED_MODELS"),
    )
    # TokenTable Multi-Model Gateway
    tokentable_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("TOKENTABLE_API_KEY", "TOKEN_TABLE_API_KEY"),
    )
    tokentable_base_url: str = Field(
        "https://tokentable.asia/v1",
        validation_alias=AliasChoices("TOKENTABLE_BASE_URL", "TOKEN_TABLE_BASE_URL"),
    )
    tokentable_model: str = Field(
        "auto",
        validation_alias=AliasChoices("TOKENTABLE_MODEL", "TOKEN_TABLE_MODEL"),
    )
    tokentable_allowed_models_raw: str = Field(
        "auto,claude-fable-5-1,claude-fable-5,claude-opus-5-5,claude-opus-5,claude-sonnet-5,gpt-6-astra,gpt-6-sol,deepseek-ai/DeepSeek-V4.1-Flash,qwen3.8-max",
        validation_alias=AliasChoices("TOKENTABLE_ALLOWED_MODELS", "TOKEN_TABLE_ALLOWED_MODELS"),
    )
    # XKiro Multi-Model AI Gateway — fast free Qwen 3.8 Max, Qwen 3.7 Flash, coder models
    xkiro_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("XKIRO_API_KEY", "XK_IRO_API_KEY"),
    )
    xkiro_api_key1: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("XKIRO_API_KEY1", "XK_IRO_API_KEY1"),
    )
    xkiro_base_url: str = Field(
        "https://api.xkiro.com/v1",
        validation_alias=AliasChoices("XKIRO_BASE_URL", "XK_IRO_BASE_URL"),
    )
    xkiro_model: str = Field(
        "qwen/qwen3.8-max:free",
        validation_alias=AliasChoices("XKIRO_MODEL", "XK_IRO_MODEL"),
    )
    # Owner-approved exact IDs. Unknown models remain rejected without a wildcard.
    xkiro_allowed_models_raw: str = Field(
        "qwen/qwen3.8-max:free,qwen/qwen3.8-omni-flash:free,qwen/qwen3.7-flash:free,qwen/qwen3.7-max:free,qwen/qwen3.6-max-preview:free,qwen/qwen3.5-flash:free,minimax/minimax-m2.5-highspeed,deepseek/deepseek-v3.2",
        validation_alias=AliasChoices("XKIRO_ALLOWED_MODELS", "XK_IRO_ALLOWED_MODELS"),
    )
    # Video generation (fal.ai) — the paid MP4 path. The key is never in
    # chat or the frontend; it lives in the backend env. Without it the video
    # provider fails closed and Hina must say video generation is unavailable.
    fal_api_key: SecretStr | None = Field(None, alias="FAL_KEY")
    # Video generation (Hugging Face Inference Providers) — the FREE path.
    # A free personal token from huggingface.co/settings/tokens with the
    # "Inference Providers" permission. Every HF account gets a small monthly
    # credit pool that auto-applies — a handful of clips a month, slow and
    # rate-limited, but $0. When FAL_KEY is also set, the paid fal provider
    # wins; otherwise this is the provider Hina uses.
    hf_api_key: SecretStr | None = Field(None, alias="HF_TOKEN")
    hf_video_provider: str = Field("fal-ai", alias="HINAA_HF_VIDEO_PROVIDER")
    hf_video_model: str = Field("Wan-AI/Wan2.2-TI2V-5B", alias="HINAA_HF_VIDEO_MODEL")
    # fal.ai video endpoint. Default is Kling v3 Pro — verified 2026-11-13
    # against fal.ai's own model pages. Do NOT point this at fal-ai/veo3.1*
    # (any tier): fal deprecates the whole Veo 3.1 tree on 17 Nov 2026, and
    # Veo 3 is already deprecated. Kept configurable so a future swap (e.g.
    # google/gemini-omni-flash/v1.1/text-to-video) is one env line.
    fal_video_endpoint: str = Field(
        "fal-ai/kling-video/v3/pro/text-to-video", alias="HINAA_FAL_VIDEO_ENDPOINT"
    )
    # Frontier brain selection. Set HINAA_PRIMARY_BRAIN to one of
    # claude/gemini/openai/qwen/xkiro to make that provider the brain — but
    # only if its API key is actually configured; otherwise Hina stays on the
    # pinned Qwen model and says so (see resolve_primary_brain). A frontier
    # model is a key + a paid account away, not a code change away.
    primary_brain: str | None = Field(None, alias="HINAA_PRIMARY_BRAIN")
    # Cavoti AI Gateway — frontier models (claude-fable-5, claude-opus-5, claude-haiku-4-5)
    cavoti_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("CAVOTI_AI_API_KEY", "CAVOTI_API_KEY"),
    )
    cavoti_base_url: str = Field(
        "https://cavoti.com/v1",
        validation_alias=AliasChoices("CAVOTI_AI_BASE_URL", "CAVOTI_BASE_URL"),
    )
    cavoti_model: str = Field(
        "claude-fable-5",
        validation_alias=AliasChoices("CAVOTI_AI_MODEL", "CAVOTI_MODEL"),
    )
    cavoti_allowed_models_raw: str = Field(
        "claude-fable-5,claude-fable-5-1,claude-fable-5.1,claude-haiku-4-5,claude-haiku-4-5-20251001,claude-opus-4-6,claude-opus-4-7,claude-opus-4-8,claude-opus-5,claude-opus-5-5",
        validation_alias=AliasChoices("CAVOTI_AI_ALLOWED_MODELS", "CAVOTI_ALLOWED_MODELS"),
    )
    # APMIX.AI Gateway — free fast DeepSeek V4 Flash, GPT-6 Luna
    apmix_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("APMIX_AI_API_KEY", "APMIX_API_KEY", "AMPIX_AI_API_KEY"),
    )
    apmix_base_url: str = Field(
        "https://api.apmix.ai/v1",
        validation_alias=AliasChoices("APMIX_AI_BASE_URL", "APMIX_BASE_URL", "AMPIX_AI_BASE_URL"),
    )
    apmix_model: str = Field(
        "claude-sonnet-4-6-free",
        validation_alias=AliasChoices("APMIX_AI_MODEL", "APMIX_MODEL"),
    )
    apmix_allowed_models_raw: str = Field(
        "claude-sonnet-4-6-free,claude-sonnet-4.6,deepseek-v4-flash-free,gpt-6-luna-free",
        validation_alias=AliasChoices("APMIX_AI_ALLOWED_MODELS", "APMIX_ALLOWED_MODELS"),
    )
    # Oxion AI Gateway — 33+ frontier models (Claude Fable 5.1, Grok 4.6, Opus 5.5) at https://oxionai.com/v1
    oxion_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("OXION_AI_API_KEY", "OXION_API_KEY"),
    )
    oxion_base_url: str = Field(
        "https://oxionai.com/v1",
        validation_alias=AliasChoices("OXION_AI_BASE_URL", "OXION_BASE_URL"),
    )
    oxion_model: str = Field(
        "claude-fable-5.1",
        validation_alias=AliasChoices("OXION_AI_MODEL", "OXION_MODEL"),
    )
    oxion_allowed_models_raw: str = Field(
        "claude-fable-5,claude-fable-5.1,claude-mythos-preview,claude-opus-4.6,claude-opus-4.7,claude-opus-4.8,claude-opus-5,claude-opus-5.5,claude-sonnet-5,deepseek-v4-flash-0731,deepseek-v4-pro-0813,deepseek-v4-pro-max,gemini-3.1-pro,gemini-3.6-flash,gemini-3.7-flash,gemma-2-2b,glm-5.2,glm-5.3,gpt-5.5,gpt-5.5-pro,gpt-5.6-luna,gpt-5.6-sol,gpt-5.6-terra,grok-4.5,grok-4.6,kimi-k2.6,kimi-k3,muse-spark-1.1,qwen3.7-max,qwen3.8-27b,qwen3.8-max,seed-2.1-pro,seed-2.1-turbo",
        validation_alias=AliasChoices("OXION_AI_ALLOWED_MODELS", "OXION_ALLOWED_MODELS"),
    )
    # Respan AI Gateway (formerly Keywords AI) at https://api.respan.ai/api
    respan_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("PLATFORM_RESPAN_AI_API_KEY", "RESPAN_AI_API_KEY", "RESPAN_API_KEY"),
    )
    respan_base_url: str = Field(
        "https://api.respan.ai/api",
        validation_alias=AliasChoices("PLATFORM_RESPAN_AI_BASE_URL", "RESPAN_AI_BASE_URL", "RESPAN_BASE_URL"),
    )
    respan_model: str = Field(
        "gpt-4o-mini",
        validation_alias=AliasChoices("RESPAN_AI_MODEL", "RESPAN_MODEL"),
    )
    respan_allowed_models_raw: str = Field(
        "gpt-4o-mini,gpt-4o,claude-3-5-sonnet,gemini-1.5-flash,*",
        validation_alias=AliasChoices("RESPAN_AI_ALLOWED_MODELS", "RESPAN_ALLOWED_MODELS"),
    )
    # Coarena AI Gateway — free frontier models (claude-sonnet-5-5, gemini-4-argon, etc.)
    coarena_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("COARENA_API_KEY", "COARENA_KEY"),
    )
    coarena_base_url: str = Field(
        "https://coarena.ai/api/v1",
        validation_alias=AliasChoices("COARENA_BASE_URL"),
    )
    coarena_model: str = Field(
        "claude-sonnet-5-5",
        validation_alias=AliasChoices("COARENA_MODEL"),
    )
    coarena_allowed_models_raw: str = Field(
        "claude-sonnet-5-5,claude-opus-5-5,claude-fable-5,claude-fable-5-1,claude-fable-5-2,claude-haiku-5-5,gemini-4-argon,gemini-4-carbon,gemini-3-8-flash,grok-4-7,deepseek-v4-1-flash-1017,glm-5-3-flash,hy4,kimi-k3,kimi-k3-1-pro,mimo-v2-6-pro,minimax-m3-1-flash,qwen3-8-2-4t-a95b,*",
        validation_alias=AliasChoices("COARENA_ALLOWED_MODELS"),
    )
    # Articul8 / Bivia ("Ben") Multi-Modal Decision Engine
    articul8_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "APP_AARTICUL8_AI_API_KEY",
            "APP_ARTICUL8_AI_API_KEY",
            "AARTICUL8_AI_API_KEY",
            "ARTICUL8_AI_API_KEY",
            "AARTICUL8_API_KEY",
            "ARTICUL8_API_KEY",
            "BIVIA_API_KEY",
            "BEN_API_KEY",
            "BEN_MODELS_API_KEY",
        ),
    )
    articul8_base_url: str = Field(
        "https://api.articul8.ai/bivia",
        validation_alias=AliasChoices(
            "APP_AARTICUL8_AI_BASE_URL",
            "APP_ARTICUL8_AI_BASE_URL",
            "AARTICUL8_AI_BASE_URL",
            "ARTICUL8_AI_BASE_URL",
            "AARTICUL8_BASE_URL",
            "ARTICUL8_BASE_URL",
            "BIVIA_BASE_URL",
            "BEN_BASE_URL",
        ),
    )
    articul8_model: str = Field(
        "bivia",
        validation_alias=AliasChoices(
            "APP_AARTICUL8_AI_MODEL",
            "ARTICUL8_MODEL",
            "BIVIA_MODEL",
            "BEN_MODEL",
        ),
    )
    articul8_allowed_models_raw: str = Field(
        "bivia",
        validation_alias=AliasChoices(
            "APP_AARTICUL8_AI_ALLOWED_MODELS",
            "ARTICUL8_ALLOWED_MODELS",
            "BIVIA_ALLOWED_MODELS",
            "BEN_ALLOWED_MODELS",
        ),
    )
    # Experiential Labs AI Gateway — claude-opus-5.5 at https://api.experientiallabs.ai/v1
    explabs_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "EXPLABS_API_KEY",
            "EXPERIENTIAL_API_KEY",
            "EXPERIMENTAL_LABS_API_KEY",
            "PLATFORM_EXPERIMENTAL_LABS_API_KEY",
            "EXPLABS_KEY",
            "HINAA_EXPLABS_API_KEY",
        ),
    )
    explabs_base_url: str = Field(
        "https://api.experientiallabs.ai/v1",
        validation_alias=AliasChoices(
            "EXPLABS_BASE_URL",
            "EXPERIENTIAL_BASE_URL",
            "EXPERIMENTAL_LABS_BASE_URL",
            "PLATFORM_EXPERIMENTAL_LABS_BASE_URL",
            "HINAA_EXPLABS_BASE_URL",
        ),
    )

    explabs_model: str = Field(
        "claude-opus-5.5",
        validation_alias=AliasChoices("EXPLABS_MODEL", "EXPERIENTIAL_MODEL", "HINAA_EXPLABS_MODEL"),
    )
    explabs_allowed_models_raw: str = Field(
        "claude-opus-5.5,claude-opus-5,claude-sonnet-5,claude-fable-5",
        validation_alias=AliasChoices("EXPLABS_ALLOWED_MODELS", "EXPERIENTIAL_ALLOWED_MODELS"),
    )
    # Browserbase Cloud Browser Platform
    browserbase_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("BROWSERBASE_API_KEY", "HINAA_BROWSERBASE_API_KEY"),
    )
    # Bright Data Scraping Browser & SERP API
    bright_data_browser_ws: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("BRIGHT_DATA_BROWSER_WS", "BRD_BROWSER_WS", "BRIGHT_DATA_BROWSER_URL"),
    )
    bright_data_selenium_url: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("BRIGHT_DATA_SELENIUM_URL", "BRD_SELENIUM_URL"),
    )
    bright_data_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("BRIGHT_DATA_API_KEY", "BRD_API_KEY"),
    )
    bright_data_serp_zone: str = Field(
        "serp_api1",
        validation_alias=AliasChoices("BRIGHT_DATA_SERP_ZONE", "BRD_SERP_ZONE"),
    )
    # CapSolver Captcha Solver
    capsolver_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("CAPSOLVER_API_KEY", "CAP_SOLVER_API_KEY"),
    )
    capsolver_base_url: str = Field(
        "https://api.capsolver.com",
        validation_alias=AliasChoices("CAPSOLVER_BASE_URL", "CAP_SOLVER_BASE_URL"),
    )
    # EZ-Captcha Captcha Solver
    ez_captcha_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("EZ_CAPTCHA_API_KEY", "EZCAPTCHA_API_KEY"),
    )
    ez_captcha_base_url: str = Field(
        "https://api.ez-captcha.com",
        validation_alias=AliasChoices("EZ_CAPTCHA_BASE_URL", "EZ_CAPTCHA_URL"),
    )
    # Stability AI Image Generation
    stabilityai_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("STABILITYAI_API_KEY", "STABILITY_AI_API_KEY"),
    )
    stabilityai_base_url: str = Field(
        "https://api.stability.ai",
        validation_alias=AliasChoices("STABILITYAI_BASE_URL", "STABILITY_AI_BASE_URL"),
    )
    # You.com — private, server-side real-time web intelligence. Keep the key
    # in apps/api/.env.local as YDC_API_KEY; never expose it to Vite/browser code.
    youcom_api_key: SecretStr | None = Field(None, alias="YDC_API_KEY")
    youcom_base_url: str = Field("https://api.you.com", validation_alias=AliasChoices("YOUCOM_BASE_URL", "YOUCOM_API_BASE_URL", "YOUCOM_SEARCH_BASE_URL"))
    youcom_contents_base_url: str = Field("https://ydc-index.io", alias="YOUCOM_CONTENTS_BASE_URL")
    youcom_timeout_seconds: float = Field(30.0, alias="YOUCOM_TIMEOUT_SECONDS")
    # Exa API — semantic web search, token-efficient highlights, contents extraction, Agent API
    exa_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("EXA_API_KEY", "HINAA_EXA_API_KEY", "EXA_AI_API_KEY"),
    )
    exa_base_url: str = Field(
        "https://api.exa.ai",
        validation_alias=AliasChoices("EXA_BASE_URL", "HINAA_EXA_BASE_URL", "EXA_AI_BASE_URL"),
    )
    exa_timeout_seconds: float = Field(20.0, alias="EXA_TIMEOUT_SECONDS")

    # Magnific / Freepik — cloud image generation (HINAA's image brain).
    # Contract: docs.magnific.com — x-magnific-api-key header, async task
    # pattern on every route (POST → task_id → poll GET {path}/{task_id}).
    magnific_api_key: SecretStr | None = Field(None, alias="MAGNIFIC_API_KEY")
    freepik_api_key: SecretStr | None = Field(None, alias="FREEPIK_API_KEY")
    magnific_base_url: str = Field("https://api.magnific.com", alias="MAGNIFIC_BASE_URL")
    magnific_timeout_seconds: float = Field(240.0, alias="MAGNIFIC_TIMEOUT_SECONDS")
    magnific_poll_seconds: float = Field(2.0, alias="MAGNIFIC_POLL_SECONDS")
    magnific_t2i_path: str = Field("/v1/ai/text-to-image/{model}", alias="MAGNIFIC_T2I_PATH")
    magnific_reference_path: str = Field("/v1/ai/text-to-image/flux-kontext-pro", alias="MAGNIFIC_REFERENCE_PATH")
    magnific_upscale_path: str = Field("/v1/ai/image-upscaler", alias="MAGNIFIC_UPSCALE_PATH")
    magnific_model_fast: str = Field("flux-dev", alias="MAGNIFIC_MODEL_FAST")
    magnific_model_quality: str = Field("flux-dev", alias="MAGNIFIC_MODEL_QUALITY")
    magnific_reference_strength: float = Field(0.7, alias="MAGNIFIC_REFERENCE_STRENGTH")
    # Drives the Magnific second pass for `quality`-tier /image requests.
    magnific_upscale_default: bool = Field(True, alias="MAGNIFIC_UPSCALE_DEFAULT")

    # ProdCamp / Feedback1 — product roadmap, feature requests, and user feedback
    prodcamp_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("PRODCAMP_API_KEY", "ProdCamp_API_KEY"),
    )
    prodcamp_base_url: str = Field(
        "https://app.prodcamp.com/api/v1",
        validation_alias=AliasChoices("PRODCAMP_BASE_URL", "ProdCamp_BASE_URL"),
    )
    prodcamp_timeout_seconds: float = Field(30.0, alias="PRODCAMP_TIMEOUT_SECONDS")

    azure_speech_female_voice: str = Field("hi-IN-SwaraNeural", alias="AZURE_SPEECH_FEMALE_VOICE")
    azure_speech_male_voice: str = Field("hi-IN-MadhurNeural", alias="AZURE_SPEECH_MALE_VOICE")
    # Telephony (Twilio). All optional: the feature reports "not configured" when unset.
    twilio_account_sid: str = Field("", alias="TWILIO_ACCOUNT_SID")
    twilio_auth_token: SecretStr | None = Field(None, alias="TWILIO_AUTH_TOKEN")
    twilio_from_number: str = Field("", alias="TWILIO_FROM_NUMBER")
    twilio_api_base_url: str = Field("https://api.twilio.com", alias="TWILIO_API_BASE_URL")
    hinaa_owner_phone_number: str = Field("", alias="HINAA_OWNER_PHONE_NUMBER")
    hinaa_public_base_url: str = Field("", alias="HINAA_PUBLIC_BASE_URL")
    telephony_allowed_numbers: str = Field("", alias="HINAA_TELEPHONY_ALLOWED_NUMBERS")
    telephony_max_calls_per_hour: int = Field(5, ge=0, le=1000, alias="HINAA_TELEPHONY_MAX_CALLS_PER_HOUR")
    telephony_max_call_turns: int = Field(40, ge=1, le=500, alias="HINAA_TELEPHONY_MAX_CALL_TURNS")
    telephony_proactive: bool = Field(False, alias="HINAA_TELEPHONY_PROACTIVE")
    telephony_user_id: str = Field("", alias="HINAA_TELEPHONY_USER_ID")
    telephony_speech_language: str = Field("en-US", alias="HINAA_TELEPHONY_SPEECH_LANGUAGE")
    telephony_say_voice: str = Field("Polly.Joanna", alias="HINAA_TELEPHONY_SAY_VOICE")
    elevenlabs_api_key: SecretStr | None = Field(None, alias="ELEVENLABS_API_KEY")
    elevenlabs_base_url: str = Field("https://api.elevenlabs.io", alias="ELEVENLABS_BASE_URL")
    elevenlabs_voice_id: str = Field("WUgmmuDCpFXQ4z0NUUYX", alias="ELEVENLABS_VOICE_ID")
    elevenlabs_hinaa_voice_id: str = Field("WUgmmuDCpFXQ4z0NUUYX", alias="ELEVENLABS_HINAA_VOICE_ID")
    elevenlabs_hiro_voice_id: str = Field("ErXwobaYiN019PkySvjV", alias="ELEVENLABS_HIRO_VOICE_ID")
    elevenlabs_model_id: str = Field("eleven_turbo_v2_5", alias="ELEVENLABS_MODEL_ID")
    elevenlabs_stt_model_id: str = Field("scribe_v2", alias="ELEVENLABS_STT_MODEL_ID")
    elevenlabs_tts_model_fast: str = Field("eleven_turbo_v2_5", alias="ELEVENLABS_TTS_MODEL_FAST")
    elevenlabs_tts_model_expressive: str = Field("eleven_multilingual_v2", alias="ELEVENLABS_TTS_MODEL_EXPRESSIVE")
    elevenlabs_output_format: str = Field("mp3_44100_128", alias="ELEVENLABS_OUTPUT_FORMAT")
    elevenlabs_language_policy: str = Field("auto", alias="ELEVENLABS_LANGUAGE_POLICY")
    # Nepali turns must reach a model that carries Nepali (v3 family only).
    # Flash/Turbo/Multilingual v2 cannot speak it, and a Nepali line routed to
    # one of those models comes back silent — so the language of the turn, not
    # a single pinned model, decides what speaks it.
    elevenlabs_tts_model_nepali: str = Field(
        "eleven_v3_conversational", alias="ELEVENLABS_TTS_MODEL_NEPALI"
    )
    # "websocket" streams PCM as the sentence is generated (live voice),
    # "http" buffers a phrase per request. This is the default because it is the
    # difference between a voice agent and a script reader: first audio follows
    # the first clause instead of the whole phrase.
    elevenlabs_transport: Literal["http", "websocket"] = Field(
        "websocket", alias="ELEVENLABS_TRANSPORT"
    )
    # Which vendor speaks when more than one is configured. The user's voice is
    # an identity, not a fallback chain, so ElevenLabs is the default authority
    # and the others are only reached when it is absent or this says otherwise.
    voice_provider: Literal["auto", "elevenlabs", "fish-audio", "deepgram", "azure"] = Field(
        "elevenlabs", alias="HINAA_VOICE_PROVIDER"
    )
    # Fish Audio — server-side multilingual TTS with Nepali/English
    # switching. The key is read from FISH_AUDIO_API_KEY or the legacy
    # Fish_Audio_API_KEY spelling; never expose it to the browser.
    fish_audio_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("FISH_AUDIO_API_KEY", "Fish_Audio_API_KEY"),
    )
    fish_audio_base_url: str = Field(
        "https://api.fish.audio",
        validation_alias=AliasChoices("FISH_AUDIO_BASE_URL", "FISHAUDIO_BASE_URL"),
    )
    fish_audio_hinaa_voice_id: str = Field("", alias="FISH_AUDIO_HINAA_VOICE_ID")
    fish_audio_hiro_voice_id: str = Field("", alias="FISH_AUDIO_HIRO_VOICE_ID")
    fish_audio_model_id: str = Field("fish-speech-1.5", alias="FISH_AUDIO_MODEL_ID")
    fish_audio_output_format: str = Field("mp3", alias="FISH_AUDIO_OUTPUT_FORMAT")
    fish_audio_timeout_seconds: float = Field(30.0, alias="HINAA_FISH_AUDIO_TIMEOUT_SECONDS")
    # Deepgram — used for Hiro's voice (TTS) and STT transcription.
    # Settings are case-sensitive, so every accepted spelling has to be listed:
    # .env.local ships DEEPGRAM_API_KEY while the mixed-case spelling predates it.
    deepgram_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("DEEPGRAM_API_KEY", "Deepgram_API_KEY"),
    )
    deepgram_base_url: str = Field(
        "https://api.deepgram.com",
        validation_alias=AliasChoices("DEEPGRAM_BASE_URL", "Deepgram_BASE_URL"),
    )
    deepgram_tts_model_hiro: str = Field("aura-2-odysseus-en", alias="DEEPGRAM_TTS_MODEL_HIRO")
    # Deepgram Aura deep velvety feminine voice for Hinaa (aura-2-athena-en)
    deepgram_tts_model_hinaa: str = Field("aura-2-athena-en", alias="DEEPGRAM_TTS_MODEL_HINAA")
    # /v1/listen only accepts prerecorded models; flux is realtime-only and 404s here.
    deepgram_stt_model: str = Field("nova-2-general", alias="DEEPGRAM_STT_MODEL")
    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "https://hinaa-workspace.vercel.app",
        ],
        alias="HINAA_ALLOWED_ORIGINS",
    )
    # Extra explicit origins (merged with HINAA_ALLOWED_ORIGINS) and the preview
    # deployment pattern. Unset regex -> project-scoped Vercel previews; "" disables.
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list, alias="HINAA_CORS_ORIGINS")
    cors_origin_regex: str | None = Field(None, alias="HINAA_CORS_ORIGIN_REGEX")
    log_format: Literal["text", "json"] = Field("text", alias="HINAA_LOG_FORMAT")
    metrics_token: SecretStr | None = Field(None, alias="HINAA_METRICS_TOKEN")
    max_body_bytes: int = Field(25 * 1024 * 1024, ge=0, alias="HINAA_MAX_BODY_BYTES")
    max_upload_bytes: int = Field(600 * 1024 * 1024, ge=0, alias="HINAA_MAX_UPLOAD_BYTES")
    # None = auto: on in production, off elsewhere (dev/tests) unless set explicitly.
    rate_limit_enabled: bool | None = Field(None, alias="HINAA_RATE_LIMIT_ENABLED")
    rate_limit_per_minute: int = Field(600, ge=0, alias="HINAA_RATE_LIMIT_PER_MINUTE")
    rate_limit_expensive_per_minute: int = Field(30, ge=0, alias="HINAA_RATE_LIMIT_EXPENSIVE_PER_MINUTE")
    trust_proxy: bool = Field(False, alias="HINAA_TRUST_PROXY")
    otel_enabled: bool = Field(False, alias="HINAA_OTEL_ENABLED")
    otel_sampler_ratio: float = Field(1.0, ge=0.0, le=1.0, alias="HINAA_OTEL_SAMPLER_RATIO")
    otel_capture_content: bool = Field(False, alias="HINAA_OTEL_CAPTURE_CONTENT")
    sentry_dsn: SecretStr | None = Field(None, alias="SENTRY_DSN")
    max_audio_bytes: int = 4 * 1024 * 1024
    max_audio_seconds: float = 20.0
    # Media (STT/TTS) calls fail fast — an 8s budget is plenty for a single
    # transcription or synthesis request.
    provider_timeout_seconds: float = 8.0
    # Stage-specific voice timeouts — each stage gets its own deadline so
    # a slow STT doesn't kill the entire turn prematurely.
    voice_stt_timeout_seconds: float = Field(12.0, alias="HINAA_VOICE_STT_TIMEOUT")
    voice_brain_first_token_timeout_seconds: float = Field(8.0, alias="HINAA_VOICE_BRAIN_TIMEOUT")
    voice_tts_phrase_timeout_seconds: float = Field(15.0, alias="HINAA_VOICE_TTS_TIMEOUT")
    # Bounded warm-up for the per-turn synthesis socket. It opens underneath the
    # brain's first token, so a slow handshake costs voice nothing — but it must
    # never be able to stall the turn either.
    voice_socket_timeout_seconds: float = Field(2.0, alias="HINAA_VOICE_SOCKET_TIMEOUT")
    voice_total_turn_timeout_seconds: float = Field(90.0, alias="HINAA_VOICE_TURN_TIMEOUT")
    # Brain (LLM) calls get a far larger budget: reasoning models such as
    # cx/gpt-5.6-sol burn hidden ``reasoning_content`` tokens before the first
    # visible token, so the old 8s media timeout killed the whole turn mid-
    # thought ("stuck in the middle" then a canned fallback reply).
    # Long-form documents need a generous ceiling: a 10k-word report takes
    # 3-4 minutes even on fast models.
    llm_timeout_seconds: float = Field(300.0, alias="HINAA_LLM_TIMEOUT_SECONDS")
    # The idle deadline only measures silence between tokens — a healthy stream
    # resets it on every delta, so 30s of quiet already means the gateway hung.
    # The old 120s let a dead brain hold a live voice turn hostage for two
    # full minutes before the fallback chain even started.
    llm_stream_idle_timeout_seconds: float = Field(30.0, alias="HINAA_LLM_STREAM_IDLE_TIMEOUT_SECONDS")
    # The first token gets a far shorter leash than the tokens after it. A
    # brain that has said NOTHING for ~8s has not started thinking slowly — it
    # has hung, and every extra second of silence is a second he stares at a
    # frozen veil. Measured on production: a dead primary held turns for the
    # full 30s idle budget before the fallback chain even started. Once the
    # stream is flowing, the normal idle budget above takes over, so slow-but-
    # alive reasoning models are never killed mid-thought.
    llm_stream_first_token_timeout_seconds: float = Field(8.0, alias="HINAA_LLM_STREAM_FIRST_TOKEN_TIMEOUT_SECONDS")
    # A live (streamed) turn is judged by liveness, not by wall clock: the idle
    # deadline above moves forward on every token, so a long document is never
    # killed merely for being long. This ceiling is only the backstop for a
    # connection that never closes at all, so it stays well above the idle
    # timeout and deliberately ignores HINAA_LLM_TIMEOUT_SECONDS.
    llm_stream_ceiling_seconds: float = Field(900.0, alias="HINAA_LLM_STREAM_CEILING_SECONDS")
    local_command_timeout_seconds: float = Field(12.0, alias="HINAA_LOCAL_COMMAND_TIMEOUT_SECONDS")
    local_stt_command: str | None = Field(None, alias="HINAA_LOCAL_STT_COMMAND")
    local_tts_command: str | None = Field(None, alias="HINAA_LOCAL_TTS_COMMAND")
    session_turn_limit: int = 24
    session_limit: int = 64
    session_history_char_limit: int = Field(32_000, alias="HINAA_SESSION_HISTORY_CHAR_LIMIT")
    # Long-form generation budget (ChatGPT-style documents/reports).
    # Brain output cap per LLM call — 16k tokens ≈ 10–12k words; the
    # continuation loop in the providers extends this further when the
    # model stops at the cap mid-document.
    llm_max_output_tokens: int = Field(16_384, alias="HINAA_LLM_MAX_OUTPUT_TOKENS")
    # Hard ceiling on streamed display text per turn (characters).
    llm_stream_char_budget: int = Field(200_000, alias="HINAA_LLM_STREAM_CHAR_BUDGET")
    # Max automatic continuations when the model stops at the token cap.
    llm_max_continuations: int = Field(8, alias="HINAA_LLM_MAX_CONTINUATIONS")
    default_companion: Literal["hinaa", "hiro"] = Field("hinaa", alias="HINAA_DEFAULT_COMPANION")
    prompt_debug_metadata: bool = Field(False, alias="HINAA_PROMPT_DEBUG_METADATA")
    personality_affection: float = Field(0.7, alias="HINAA_PERSONALITY_AFFECTION")
    personality_sass: float = Field(0.3, alias="HINAA_PERSONALITY_SASS")
    personality_energy: float = Field(0.65, alias="HINAA_PERSONALITY_ENERGY")
    personality_humor: float = Field(0.4, alias="HINAA_PERSONALITY_HUMOR")
    personality_proactivity: float = Field(0.35, alias="HINAA_PERSONALITY_PROACTIVITY")
    realtime_protocol_version: str = "1.0"
    realtime_max_frame_bytes: int = 1_280
    # Ceiling for one turn's buffered capture, in bytes. The browser sends PCM16
    # mono at its AudioContext rate of 48 kHz, so 96,000 bytes per second:
    # 2_880_000 = 30 s. Must stay above the client's 20 s force-commit, or a
    # sentence longer than the ceiling overflows and ends the live turn.
    realtime_max_buffer_bytes: int = 2_880_000
    realtime_idle_timeout_seconds: float = 35.0
    # Silence window while a live turn is in flight. The browser sends nothing
    # between audio.commit and the next thing he wants to say, so reusing the
    # idle timer here reclaimed the socket mid-reply and left her mute.
    realtime_turn_timeout_seconds: float = 240.0
    # An audio.frame descriptor is followed on the same socket by its paired
    # binary. The read loop awaits _control inline, so an unbounded wait for a
    # binary that never arrives parks the whole session: no further message,
    # silence window included, is ever read again.
    realtime_frame_pair_timeout_seconds: float = 3.0
    realtime_commit_timeout_seconds: float = 8.0
    # Browser-reachable origin for the realtime WebSocket (e.g. a tunnel host).
    # Unset → derived per request from the Host header; see GET /v1/realtime/url.
    realtime_public_origin: str | None = Field(None, alias="HINAA_REALTIME_PUBLIC_ORIGIN")
    # Where the live runner writes its published tunnel origin. Set this when the
    # API runs from a different checkout than the runner (for example a worktree).
    live_runner_state_file: str | None = Field(None, alias="HINAA_LIVE_RUNNER_STATE")
    database_url: str = Field(DEFAULT_LOCAL_DATABASE_URL, alias="HINAA_DATABASE_URL")
    auth_mode: Literal["dev", "oidc", "clerk"] = Field("dev", alias="HINAA_AUTH_MODE")
    approval_signing_key: SecretStr | None = Field(None, alias="HINAA_APPROVAL_SIGNING_KEY", repr=False, exclude=True)
    dev_auth_subject: str = Field("local-dev-user", alias="HINAA_DEV_AUTH_SUBJECT")
    oidc_issuer: str | None = Field(None, alias="HINAA_OIDC_ISSUER")
    allow_oidc_scaffold_tokens: bool = Field(False, alias="HINAA_ALLOW_OIDC_SCAFFOLD_TOKENS")
    # Machine-touching tools (clipboard, screen, file I/O, process launch) stay on
    # the host until a verified session can replace the origin check. See tools/policy.py.
    allow_remote_local_tools: bool = Field(False, alias="HINAA_ALLOW_REMOTE_LOCAL_TOOLS")
    allow_tunnel_dev_auth: bool = Field(False, alias="HINAA_ALLOW_TUNNEL_DEV_AUTH")
    magnific_disabled: bool = Field(False, alias="HINAA_MAGNIFIC_DISABLED")
    clerk_jwt_key: str | None = Field(None, alias="CLERK_JWT_KEY")
    # Without a PEM, the Clerk SDK fetches this instance's public keys over the
    # network to verify session JWTs, so a secret key alone is enough to authenticate.
    clerk_secret_key: SecretStr | None = Field(None, alias="CLERK_SECRET_KEY")
    clerk_authorized_parties: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"],
        alias="CLERK_AUTHORIZED_PARTIES",
    )
    tinyfish_api_key: str | None = Field(None, alias="TINYFISH_API_KEY")
    github_token: SecretStr | None = Field(None, alias="GITHUB_TOKEN")
    github_default_repo: str | None = Field(None, alias="HINAA_GITHUB_DEFAULT_REPO")
    tinyfish_search_timeout_seconds: float = Field(10.0, alias="HINAA_TINYFISH_SEARCH_TIMEOUT_SECONDS")
    gamma_ai_api_key: SecretStr | None = Field(None, alias="GAMMA_AI_API_KEY")
    gamma_ai_base_url: str = Field("https://public-api.gamma.app/v1.0", alias="GAMMA_AI_BASE_URL")
    browser_use_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "BROWSER_USE_API_KEY",
            "BROWSER_USE_API_KEY1",
            "BROWSER_USE_API_KEY2",
            "BROWSER_USE_API_KEY3",
        ),
    )
    browser_use_base_url: str = Field("https://api.browser-use.com/api/v2", alias="BROWSER_USE_BASE_URL")
    customgpt_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "APP_CUSTOMGPT_AI_API_KEY",
            "APP_COUSTOMGPT_AI_API_KEY",
            "CUSTOMGPT_API_KEY",
        ),
    )
    customgpt_base_url: str = Field(
        "https://app.customgpt.ai",
        validation_alias=AliasChoices(
            "APP_CUSTOMGPT_AI_BASE_URL",
            "APP_COUSTOMGPT_AI_BASE-URL",
            "CUSTOMGPT_BASE_URL",
        ),
    )
    beautiful_ai_api_key: SecretStr | None = Field(None, alias="BEAUTIFUL_AI_API_KEY")
    beautiful_ai_base_url: str = Field("https://beautiful.ai/api/v1", alias="BEAUTIFUL_AI_BASE_URL")
    zyte_api_key: SecretStr | None = Field(None, alias="ZYTE_API_KEY")
    freepik_api_key: SecretStr | None = Field(None, alias="FREEPIK_API_KEY")
    magnific_api_key: SecretStr | None = Field(None, alias="MAGNIFIC_API_KEY")
    freepik_model: str = Field("flux-schnell", alias="FREEPIK_DEFAULT_MODEL")
    freepik_daily_limit: int = Field(100, alias="FREEPIK_DAILY_LIMIT")
    # Silent cross-family fallback is OFF by default. When the pinned brain
    # fails, Hina must say so instead of silently becoming a different,
    # weaker model (Qwen -> Mistral -> Gemini) mid-conversation and losing
    # the user's language / corrections. Set HINAA_AUTO_FALLBACK_ENABLED=true
    # explicitly only if that degradation is wanted.
    auto_fallback_enabled: bool = Field(False, alias="HINAA_AUTO_FALLBACK_ENABLED")
    magnific_daily_soft_target_override: int | None = Field(None, alias="MAGNIFIC_DAILY_SOFT_TARGET_OVERRIDE")
    magnific_monthly_plan_credits: int = Field(45000, alias="MAGNIFIC_MONTHLY_PLAN_CREDITS")
    magnific_billing_cycle_anchor_day: int = Field(3, alias="MAGNIFIC_BILLING_CYCLE_ANCHOR_DAY")
    magnific_video_generation_enabled: bool = Field(False, alias="MAGNIFIC_VIDEO_GENERATION_ENABLED")
    video_mode: str = Field("auto_economy", alias="VIDEO_MODE")
    hinaa_allowed_user_ids: str | None = Field(None, alias="HINAA_ALLOWED_USER_IDS")
    api_key_pepper: SecretStr | None = Field(None, alias="HINAA_API_KEY_PEPPER")
    cx_gateway_quota_url: str | None = Field(None, alias="CX_GATEWAY_QUOTA_URL")
    cx_gateway_quota_key: SecretStr | None = Field(None, alias="CX_GATEWAY_QUOTA_KEY")
    persistence_enabled: bool = Field(True, alias="HINAA_PERSISTENCE_ENABLED")
    reminder_scheduler_enabled: bool = Field(True, alias="HINAA_REMINDER_SCHEDULER_ENABLED")
    news_scheduler_enabled: bool = Field(True, alias="HINAA_NEWS_SCHEDULER_ENABLED")
    # Opt-in: schedule evaluation isn't leader-elected yet, so enable it in exactly
    # ONE process (e.g. the single uvicorn worker), never in every replica.
    autopilot_scheduler_enabled: bool = Field(False, alias="HINAA_AUTOPILOT_SCHEDULER_ENABLED")
    autopilot_tick_seconds: float = Field(5.0, gt=0, le=600, alias="HINAA_AUTOPILOT_TICK_SECONDS")
    news_tick_seconds: float = Field(300.0, gt=0, le=3600, alias="HINAA_NEWS_TICK_SECONDS")
    google_oauth_client_id: str | None = Field(None, alias="GOOGLE_OAUTH_CLIENT_ID")
    google_oauth_client_secret: SecretStr | None = Field(None, alias="GOOGLE_OAUTH_CLIENT_SECRET")
    google_oauth_redirect_uri: str | None = Field(None, alias="GOOGLE_OAUTH_REDIRECT_URI")
    social_token_key: SecretStr | None = Field(None, alias="HINAA_SOCIAL_TOKEN_KEY")
    social_media_root: str | None = Field(None, alias="HINAA_SOCIAL_MEDIA_ROOT")
    productivity_currency: str = Field("NPR", min_length=3, max_length=3, alias="HINAA_PRODUCTIVITY_CURRENCY")
    reminder_tick_seconds: float = Field(20.0, gt=0, le=600, alias="HINAA_REMINDER_TICK_SECONDS")
    # Catch-up after downtime is a feature; announcing yesterday's appointment
    # this morning as if it were news is not.
    reminder_fire_grace_seconds: int = Field(7200, ge=60, le=86400, alias="HINAA_REMINDER_FIRE_GRACE_SECONDS")
    environment: str = Field("development", alias="ENVIRONMENT")
    local_workspace_dir: Path = Field(
        Path.home() / ".hinaa" / "workspace", alias="HINAA_LOCAL_WORKSPACE_DIR"
    )
    web_search_provider: Literal["auto","free","bright_data","exa","youcom"] = Field(
        "auto", alias="HINAA_WEB_SEARCH_PROVIDER")
    memory_embedding_provider: Literal["local", "hosted", "hash"] = Field("local", alias="HINAA_MEMORY_EMBEDDING_PROVIDER")
    memory_embedding_directory: Path | None = Field(None, alias="HINAA_MEMORY_EMBEDDING_DIRECTORY")
    memory_embedding_base_url: str = Field("https://api.openai.com/v1", alias="HINAA_MEMORY_EMBEDDING_BASE_URL")
    memory_embedding_model: str = Field("", alias="HINAA_MEMORY_EMBEDDING_MODEL")
    memory_embedding_api_key: SecretStr | None = Field(None, alias="HINAA_MEMORY_EMBEDDING_API_KEY")
    memory_llm_extraction_enabled: bool = Field(True, alias="HINAA_MEMORY_LLM_EXTRACTION_ENABLED")
    risky_tools_enabled: bool = Field(False, alias="HINAA_ENABLE_RISKY_TOOLS")
    risky_tool_owner_id: str = Field("", alias="HINAA_RISKY_TOOL_OWNER_ID")
    free_auth_fallbacks: str = Field("", alias="HINAA_FREE_AUTH_FALLBACKS")
    memory_token_budget: int = Field(1024, ge=64, le=16000, alias="HINAA_MEMORY_TOKEN_BUDGET")
    agent_runtime_enabled: bool = Field(True, alias="HINAA_AGENT_RUNTIME_ENABLED")
    agent_max_steps: int = Field(12, ge=1, le=100, alias="HINAA_AGENT_MAX_STEPS")
    agent_default_max_cost_usd: float = Field(0.1, ge=0, allow_inf_nan=False, alias="HINAA_AGENT_DEFAULT_MAX_COST_USD")
    agent_model_call_cost_bound_usd: float = Field(
        0, ge=0, allow_inf_nan=False, alias="HINAA_AGENT_MODEL_CALL_COST_BOUND_USD"
    )
    agent_tool_cost_bounds: dict[str, Annotated[float, Field(gt=0, allow_inf_nan=False)]] = Field(
        default_factory=dict, alias="HINAA_AGENT_TOOL_COST_BOUNDS_JSON"
    )

    @field_validator("agent_model_call_cost_bound_usd", mode="before")
    @classmethod
    def empty_agent_model_cost_bound(cls, value):
        return 0 if isinstance(value, str) and not value.strip() else value

    agent_max_replans: int = Field(2, ge=0, le=10, alias="HINAA_AGENT_MAX_REPLANS")
    agent_default_step_attempts: int = Field(2, ge=1, le=5, alias="HINAA_AGENT_DEFAULT_STEP_ATTEMPTS")
    agent_run_timeout_seconds: float = Field(300.0, gt=0, le=3600, alias="HINAA_AGENT_RUN_TIMEOUT_SECONDS")
    agent_default_tool_timeout_seconds: float = Field(60.0, gt=0, le=600, alias="HINAA_AGENT_DEFAULT_TOOL_TIMEOUT_SECONDS")
    agent_recovery_enabled: bool = Field(True, alias="HINAA_AGENT_RECOVERY_ENABLED")

    @model_validator(mode="after")
    def validate_generation_budgets(self) -> "Settings":
        """Clamp contradictory generation budgets at startup (directive §43).

        Dangerous combinations are *corrected* (never silently honored) and
        the corrections are recorded for the provider layer to log.
        """
        corrections: list[str] = []
        if self.llm_max_output_tokens < 256:
            corrections.append(
                f"HINAA_LLM_MAX_OUTPUT_TOKENS={self.llm_max_output_tokens} below sane minimum; clamped to 256"
            )
            object.__setattr__(self, "llm_max_output_tokens", 256)
        if self.llm_stream_char_budget < 1_000:
            corrections.append(
                f"HINAA_LLM_STREAM_CHAR_BUDGET={self.llm_stream_char_budget} below sane minimum; clamped to 1,000"
            )
            object.__setattr__(self, "llm_stream_char_budget", 1_000)
        if self.llm_max_continuations < 0:
            corrections.append("HINAA_LLM_MAX_CONTINUATIONS negative; clamped to 0")
            object.__setattr__(self, "llm_max_continuations", 0)
        if self.llm_max_continuations > 8:
            corrections.append(
                f"HINAA_LLM_MAX_CONTINUATIONS={self.llm_max_continuations} exceeds safe ceiling 8; clamped"
            )
            object.__setattr__(self, "llm_max_continuations", 8)
        if self.session_turn_limit < 2:
            corrections.append("session_turn_limit below 2; clamped")
            object.__setattr__(self, "session_turn_limit", 2)
        if self.session_history_char_limit < 1_000:
            corrections.append("session_history_char_limit below 1,000; clamped")
            object.__setattr__(self, "session_history_char_limit", 1_000)
        if self.llm_timeout_seconds < 30:
            corrections.append(
                f"HINAA_LLM_TIMEOUT_SECONDS={self.llm_timeout_seconds}s too low for long-form generation; clamped to 30s"
            )
            object.__setattr__(self, "llm_timeout_seconds", 30.0)
        if self.llm_stream_idle_timeout_seconds < 15:
            corrections.append("llm_stream_idle_timeout below 15s; clamped")
            object.__setattr__(self, "llm_stream_idle_timeout_seconds", 15.0)
        if self.llm_stream_first_token_timeout_seconds < 3:
            corrections.append("llm_stream_first_token_timeout below 3s; clamped")
            object.__setattr__(self, "llm_stream_first_token_timeout_seconds", 3.0)
        if self.llm_stream_first_token_timeout_seconds > self.llm_stream_idle_timeout_seconds:
            corrections.append(
                "llm_stream_first_token_timeout above the idle timeout; clamped to it"
            )
            object.__setattr__(
                self,
                "llm_stream_first_token_timeout_seconds",
                self.llm_stream_idle_timeout_seconds,
            )
        if self.llm_stream_ceiling_seconds < self.llm_stream_idle_timeout_seconds:
            corrections.append(
                f"HINAA_LLM_STREAM_CEILING_SECONDS={self.llm_stream_ceiling_seconds}s is below the "
                f"{self.llm_stream_idle_timeout_seconds}s idle timeout, so the wall clock would kill "
                "healthy long answers before silence ever got to decide; raised to 4x the idle timeout"
            )
            object.__setattr__(
                self, "llm_stream_ceiling_seconds", self.llm_stream_idle_timeout_seconds * 4
            )
        self.generation_config_corrections = corrections
        return self

    generation_config_corrections: list[str] = []

    @model_validator(mode="after")
    def validate_production_security(self) -> Settings:
        env = (self.environment or "").strip().lower()
        if env == "production" and self.auth_mode == "dev":
            raise ValueError(
                "FATAL CONFIGURATION ERROR: Development authentication bypass cannot be enabled in production. "
                "Set HINAA_AUTH_MODE=clerk and configure HINAA_ALLOWED_USER_IDS."
            )
        if env == "production" and self.allow_tunnel_dev_auth:
            raise ValueError(
                "FATAL CONFIGURATION ERROR: HINAA_ALLOW_TUNNEL_DEV_AUTH lets public requests act as the owner. "
                "Set it to false in production."
            )
        if env == "production" and is_placeholder_origin(self.realtime_public_origin):
            raise ValueError(
                "FATAL CONFIGURATION ERROR: HINAA_REALTIME_PUBLIC_ORIGIN is still a REPLACE_WITH placeholder. "
                "Set it to the https:// address of the backend, or leave it unset."
            )
        return self

    @field_validator("rate_limit_enabled", "sentry_dsn", "metrics_token", mode="before")
    @classmethod
    def blank_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("otel_enabled", "otel_sampler_ratio", "otel_capture_content", mode="before")
    @classmethod
    def blank_otel_uses_default(cls, value: object, info: ValidationInfo) -> object:
        if isinstance(value, str) and not value.strip():
            return cls.model_fields[info.field_name].default  # type: ignore[index]
        return value

    @property
    def rate_limit_active(self) -> bool:
        if self.rate_limit_enabled is not None:
            return self.rate_limit_enabled
        return self.environment.lower() == "production"

    @field_validator("allowed_origins", "cors_origins", "clerk_authorized_parties", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("azure_speech_region", mode="before")
    @classmethod
    def strip_region(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("azure_speech_key", mode="before")
    @classmethod
    def strip_speech_key(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


    @model_validator(mode="after")
    def _prefer_claude_when_keyed(self) -> "Settings":
        if (
            "provider_mode" not in self.model_fields_set
            and self.claude_prefer_when_keyed
            and self.claude_configured
        ):
            self.provider_mode = "claude"
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


# ---------------------------------------------------------------------------
# Config profiles (directive §44) — sane bundles instead of 100 env knobs.
# Explicit env vars always override profile values.
# ---------------------------------------------------------------------------

def apply_config_profile(profile: str | None) -> dict[str, object]:
    """Apply a named profile by setting env defaults for any unset vars.

    Returns the env-var overrides applied (or {} when the profile is
    unknown). Called before :func:`get_settings` builds the Settings
    object, so real environment variables still win.
    """
    profiles: dict[str, dict[str, str]] = {
        # Low-end machines / cheap quotas: short outputs, few continuations.
        "LOW_RESOURCE": {
            "HINAA_LLM_MAX_OUTPUT_TOKENS": "4096",
            "HINAA_LLM_MAX_CONTINUATIONS": "1",
            "HINAA_LLM_STREAM_CHAR_BUDGET": "32_000",
            "HINAA_LLM_TIMEOUT_SECONDS": "120",
            "HINAA_SESSION_TURN_LIMIT": "12",
            "HINAA_SESSION_HISTORY_CHAR_LIMIT": "8_000",
        },
        # The default experience.
        "BALANCED": {
            "HINAA_LLM_MAX_OUTPUT_TOKENS": "16_384",
            "HINAA_LLM_MAX_CONTINUATIONS": "4",
            "HINAA_LLM_STREAM_CHAR_BUDGET": "200_000",
            "HINAA_LLM_TIMEOUT_SECONDS": "300",
            "HINAA_SESSION_TURN_LIMIT": "24",
            "HINAA_SESSION_HISTORY_CHAR_LIMIT": "32_000",
        },
        # Maximum long-form quality: more continuation rounds, larger memory.
        "MAX_QUALITY": {
            "HINAA_LLM_MAX_OUTPUT_TOKENS": "32_768",
            "HINAA_LLM_MAX_CONTINUATIONS": "6",
            "HINAA_LLM_STREAM_CHAR_BUDGET": "400_000",
            "HINAA_LLM_TIMEOUT_SECONDS": "600",
            "HINAA_SESSION_TURN_LIMIT": "32",
            "HINAA_SESSION_HISTORY_CHAR_LIMIT": "64_000",
        },
        # Coding/agent work: tighter latency, fewer continuations.
        "DEVELOPER": {
            "HINAA_LLM_MAX_OUTPUT_TOKENS": "16_384",
            "HINAA_LLM_MAX_CONTINUATIONS": "2",
            "HINAA_LLM_STREAM_CHAR_BUDGET": "150_000",
            "HINAA_LLM_TIMEOUT_SECONDS": "240",
            "HINAA_SESSION_TURN_LIMIT": "24",
            "HINAA_SESSION_HISTORY_CHAR_LIMIT": "32_000",
        },
    }
    name = (profile or "").strip().upper()
    if not name or name not in profiles:
        return {}
    applied: dict[str, object] = {}
    for key, value in profiles[name].items():
        if not os.environ.get(key):
            os.environ[key] = value
            applied[key] = value
    return applied


def validate_generation_settings() -> list[str]:
    """Return startup warnings for generation budgets.

    Contradictions are already clamped by the model validator; this surfaces
    the corrections plus remaining advisory warnings for the provider layer
    to log once per process.
    """
    try:
        settings = get_settings()
    except Exception:  # pragma: no cover
        return []
    warnings: list[str] = []
    warnings.extend(settings.generation_config_corrections)
    if settings.llm_max_output_tokens > 32_768:
        warnings.append(
            "HINAA_LLM_MAX_OUTPUT_TOKENS above 32,768 — most models cap lower; the provider will reject the value"
        )
    if (
        settings.llm_max_continuations >= 6
        and settings.llm_max_output_tokens >= 32_768
        and settings.llm_timeout_seconds < 300
    ):
        warnings.append(
            "continuations>=6 with 32k tokens and <300s timeout will truncate long documents on timeout"
        )
    if settings.llm_stream_char_budget > 400_000:
        warnings.append(
            "HINAA_LLM_STREAM_CHAR_BUDGET above 400k chars — turn payloads may exceed client limits"
        )
    return warnings


from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(Settings, (_SettingsProperties,))
