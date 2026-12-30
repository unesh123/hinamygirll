from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import (
    AliasChoices,
    Field,
    SecretStr,
    ValidationInfo,
    field_validator,
    model_validator,
)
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
    "claude-sonnet-4-6,claude-opus-4-6,claude-haiku-4-5-20251001,"
    "claude-opus-5,claude-sonnet-5,claude-opus-4-8,claude-opus-4-7"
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


class Settings(BaseSettings):
    gmi_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "GMI_API_KEY", "GMICLOUD_API_KEY", "console_gmicloud_ai_api_key"
        ),
    )
    gmi_base_url: str = Field(
        "https://api.gmi-serving.com/v1",
        validation_alias=AliasChoices("GMI_BASE_URL", "console_gmicloud_ai_api_key_base_url"),
    )
    gmi_model: str = Field("deepseek-ai/deepseek-v4.1-flash-1017", alias="GMI_MODEL")

    @property
    def gmi_configured(self) -> bool:
        return bool(self.gmi_api_key and self.gmi_api_key.get_secret_value().strip())

    @property
    def active_gmi_model(self) -> str:
        return self.gmi_model

    @property
    def active_gmi_base_url(self) -> str:
        from urllib.parse import urlparse

        value = self.gmi_base_url.strip().rstrip("/")
        if urlparse(value).hostname == "console.gmicloud.ai":
            return "https://api.gmi-serving.com/v1"
        return value

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
        populate_by_name=True,
    )

    provider_mode: Literal[
        "auto",
        "gmi",
        "mock",
        "local",
        "groq",
        "openai",
        "openai-responses",
        "refuseless",
        "custom",
        "real",
        "claude",
        "anthropic",
        "cantrustai",
        "cantrust",
        "qwen",
        "agent-router",
        "cx-gateway",
        "gemini-live",
        "codecraft",
        "experiential",
        "ollama",
        "pgsgrove",
        "seekai",
        "tokentable",
        "xkiro",
        "cavoti",
        "apmix",
        "oxion",
        "articul8",
        "respan",
        "coarena",
        "toptools",
        "tokenrouter",
        "adaptionlabs",
        "databricks",
    ] = Field("openai-responses", alias="HINAA_PROVIDER_MODE")
    # Single canonical model routing source (Phase 0.1 / Week 1 M0 + Stage 1A Lockdown).
    primary_model: str | None = Field(
        None,
        validation_alias=AliasChoices("PRIMARY_MODEL", "HINAA_PRIMARY_MODEL"),
    )
    primary_provider: str | None = Field(
        None,
        validation_alias=AliasChoices("PRIMARY_PROVIDER", "HINAA_PRIMARY_PROVIDER"),
    )
    approved_fallback_models_raw: str = Field(
        "",
        validation_alias=AliasChoices("HINAA_APPROVED_FALLBACK_MODELS", "APPROVED_FALLBACK_MODELS"),
    )
    enabled_providers_raw: str = Field(
        "openai-responses",
        validation_alias=AliasChoices("HINAA_ENABLED_PROVIDERS", "ENABLED_PROVIDERS"),
    )
    startup_primary_self_check: bool = Field(
        False,
        validation_alias=AliasChoices("HINAA_STARTUP_SELF_CHECK", "STARTUP_SELF_CHECK"),
    )
    # Deprecated Refuseless fields kept only so boot validation can fail loudly if set in env.
    refuseless_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("REFUSELESS_API_KEY", "HINAA_REFUSELESS_API_KEY"),
    )
    refuseless_base_url: str = Field(
        "",
        validation_alias=AliasChoices("REFUSELESS_BASE_URL", "HINAA_REFUSELESS_BASE_URL"),
    )
    refuseless_model: str = Field(
        "",
        validation_alias=AliasChoices("REFUSELESS_MODEL", "HINAA_REFUSELESS_MODEL"),
    )
    refuseless_allowed_models_raw: str = Field(
        "",
        validation_alias=AliasChoices(
            "REFUSELESS_ALLOWED_MODELS", "HINAA_REFUSELESS_ALLOWED_MODELS"
        ),
    )
    azure_speech_key: SecretStr | None = Field(None, alias="AZURE_SPEECH_KEY")
    azure_speech_region: str | None = Field(None, alias="AZURE_SPEECH_REGION")
    gemini_api_key: SecretStr | None = Field(None, alias="GEMINI_API_KEY")
    gemini_model: str = Field("gemini-3.5-flash", alias="GEMINI_MODEL")
    gemini_planner_model: str = Field("gemini-3.5-flash", alias="GEMINI_PLANNER_MODEL")
    gemini_allowed_models_raw: str = Field(
        (
            "gemini-3.5-flash,gemini-3.5-flash-lite,gemini-2.5-flash-lite,gemini-3.8-flash,"
                "gemini-3-flash-preview,gemini-flash-latest,gemini-pro-latest"
        ),
        alias="GEMINI_ALLOWED_MODELS",
    )
    # Claude is an explicit HINAA provider. It accepts a standard Anthropic key
    # via ANTHROPIC_API_KEY for convenience, but never reuses ANTHROPIC_AUTH_TOKEN
    # because that token may belong to a separate Claude Code gateway/account.
    # Optional first-party Anthropic API provider
    # (disabled until ANTHROPIC_API_KEY + HINAA_ANTHROPIC_ENABLED=true)
    anthropic_direct_api_key: SecretStr | None = Field(None, alias="ANTHROPIC_API_KEY")
    anthropic_direct_base_url: str = Field(
        "https://api.anthropic.com", alias="HINAA_ANTHROPIC_BASE_URL"
    )
    anthropic_direct_enabled: bool = Field(False, alias="HINAA_ANTHROPIC_ENABLED")
    anthropic_direct_model: str = Field(CLAUDE_DEFAULT_MODEL, alias="HINAA_ANTHROPIC_MODEL")
    claude_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("HINAA_CLAUDE_API_KEY", "ANTHROPIC_API_KEY"),
    )
    claude_base_url: str = Field("https://api.anthropic.com", alias="HINAA_CLAUDE_BASE_URL")
    # auto uses the evidenced Claude-compatible Bearer route for mwapi.dev;
    # choose anthropic or openai-compatible explicitly to override.
    claude_protocol: Literal["auto", "anthropic", "openai-compatible"] = Field(
        "auto", alias="HINAA_CLAUDE_PROTOCOL"
    )
    # HINAA_CLAUDE_MODEL stays the backward-compatible override of the default tier.
    claude_model: str | None = Field(None, alias="HINAA_CLAUDE_MODEL")
    claude_model_default: str = Field(CLAUDE_DEFAULT_MODEL, alias="HINAA_CLAUDE_MODEL_DEFAULT")
    claude_model_deep: str = Field(CLAUDE_DEEP_MODEL, alias="HINAA_CLAUDE_MODEL_DEEP")
    claude_model_fast: str = Field(CLAUDE_FAST_MODEL, alias="HINAA_CLAUDE_MODEL_FAST")
    claude_thinking_effort: Literal["low", "medium", "high", "xhigh", "max"] = Field(
        "high", alias="HINAA_CLAUDE_THINKING_EFFORT"
    )
    # Only used for pre-adaptive models that still take manual extended thinking.
    claude_thinking_budget_tokens: int = Field(
        8000, ge=1024, alias="HINAA_CLAUDE_THINKING_BUDGET_TOKENS"
    )
    thinking_budget: int = Field(2048, ge=0, le=128000, alias="HINAA_THINKING_BUDGET")
    max_thinking_budget: int = Field(64000, ge=1024, le=128000, alias="HINAA_MAX_THINKING_BUDGET")
    reasoning_effort_default: Literal["low", "medium", "high"] = Field(
        "medium",
        validation_alias=AliasChoices("REASONING_EFFORT", "HINAA_REASONING_EFFORT"),
    )
    workspace_root: str = Field(".", alias="HINAA_WORKSPACE_ROOT")
    claude_tool_max_steps: int = Field(8, ge=1, le=32, alias="HINAA_CLAUDE_TOOL_MAX_STEPS")
    claude_api_version: str = Field("2026-10-21", alias="HINAA_CLAUDE_API_VERSION")
    claude_prompt_cache_ttl: Literal["5m", "1h"] = Field(
        "5m", alias="HINAA_CLAUDE_PROMPT_CACHE_TTL"
    )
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
    comfyui_max_concurrent_jobs: int = Field(
        1, ge=1, le=4, alias="HINAA_COMFYUI_MAX_CONCURRENT_JOBS"
    )
    groq_api_key: SecretStr | None = Field(None, alias="GROQ_API_KEY")
    groq_model: str = Field("llama-3.1-8b-instant", alias="GROQ_MODEL")
    openai_api_key: SecretStr | None = Field(None, alias="OPENAI_API_KEY")
    openai_model: str = Field("gpt-6.2-sol", alias="OPENAI_MODEL")
    openai_image_api_key: SecretStr | None = Field(
        None, validation_alias=AliasChoices("OPENAI_IMAGE_API_KEY", "IMAGE_PROXY_API_KEY")
    )
    openai_image_base_url: str | None = Field(
        None, validation_alias=AliasChoices("OPENAI_IMAGE_BASE_URL", "IMAGE_PROXY_BASE_URL")
    )
    openai_image_model: str | None = Field(
        None, validation_alias=AliasChoices("OPENAI_IMAGE_MODEL", "IMAGE_MODEL")
    )
    # Fast brain for casual chat: reasoning models (cx/gpt-5.6-sol, agent
    # router) burn hidden tokens before the first visible one, which makes
    # small talk feel slow. Short social turns route to this non-reasoning
    # model when an OpenAI key is present; deep work keeps the reasoning brain.
    openai_fast_model: str = Field("gpt-6.2-sol", alias="HINAA_OPENAI_FAST_MODEL")
    openai_codex_api_key: SecretStr | None = Field(None, alias="OPENAI_CODEX_API_KEY")
    openai_codex_model: str = Field("gpt-6.2-sol", alias="OPENAI_CODEX_MODEL")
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
        "gpt-6.2-sol",
        alias="HINAA_OPENAI_ALLOWED_MODELS",
    )
    openai_responses_base_url: str = Field(
        "https://api.openai.com/v1/responses",
        alias="HINAA_OPENAI_RESPONSES_BASE_URL",
    )
    codex_review_workspaces_raw: str = Field(
        "",
        alias="HINAA_CODEX_REVIEW_WORKSPACES",
    )
    codex_isolated_home: str = Field(
        "",
        alias="HINAA_CODEX_HOME",
    )
    codex_max_concurrent_reviews: int = Field(
        2, ge=1, le=8, alias="HINAA_CODEX_MAX_CONCURRENT_REVIEWS"
    )
    librechat_enabled: bool = Field(False, alias="HINAA_LIBRECHAT_ENABLED")
    librechat_url: str = Field("", alias="HINAA_LIBRECHAT_URL")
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
            "agnes-2.5-flash,nemotron-3.5-lightning-free,laguna-s-2.1,ling-3.0-flash-fin-free,"
                "stepfun-3.7-flash,"
            "deepseek-v4-flash,deepseek-v4-pro,deepseek-v4.1-flash,deepseek-v4-flash-alibaba,"
                "deepseek-v4-pro-alibaba,deepseek-v4-flash-vision-exp,"
            "claude-sonnet-5,claude-opus-4.7,claude-opus-4.7-promo,claude-opus-4.8,claude-opus-5,"
                "claude-opus-5-promo,claude-fable-5,claude-fable-5.1,"
            "gpt-5.5,gpt-5.6-luna,gpt-5.6-sol,gpt-5.6-terra,gpt-6-astra,grok-4.6,kimi-k2.7-code,"
                "kimi-k3,minimax-m3,"
            "qwen3.7-flash,qwen3.8-flash,qwen3.8-max,qwen3.8-27b,qwen3.8-2.4t,qwen3.8-max-alibaba,"
            "glm-5.2,glm-5.3,glm-5.3-flash,gemini-3.8-flash-high,mimo-v2.5,mimo-v2.5-pro,"
                "muse-spark-1.2,muse-spark-1.3,tencent-hy4-preview"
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
        validation_alias=AliasChoices(
            "TREG_TOKEN", "HINAA_TREG_TOKEN", "TRIG_TOKEN", "TREG_TO_API_KEY"
        ),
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
        validation_alias=AliasChoices(
            "HINAA_OMNIROUTE_TIMEOUT_SECONDS", "OMNIROUTE_TIMEOUT_SECONDS"
        ),
    )
    # PGSGrove AI Gateway — high-speed frontier & open-weight models
    # (glm-5.3-flash, deepseek-v4.1-flash)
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
        "glm-5.3-flash,deepseek-v4.1-flash,deepseek-v4.1-flash-turbo,deepseek-v4-flash-0731,"
        "deepseek-v4-flash-0731-turbo",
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
        "claude-sonnet,claude-sonnet-4-6,doubao-seed-2.0-code,claude-sonnet-4-20250514,"
        "deepseek-v4.1-flash,glm-5.3-flash,deepseek-ai/DeepSeek-V4-Flash-0731,hy4-preview-f,"
        "MiniMax-M2.7-highspeed,Qwen3.8-27B,hy3",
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
    # XKiro Multi-Model AI Gateway — fallback only, disabled by default unless opted in
    xkiro_enabled: bool = Field(
        False,
        validation_alias=AliasChoices("HINAA_XKIRO_ENABLED", "XKIRO_ENABLED"),
    )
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
        "openai/gpt-6.2-sol",
        validation_alias=AliasChoices("XKIRO_MODEL", "XK_IRO_MODEL"),
    )
    xkiro_allowed_models_raw: str = Field(
        "openai/gpt-6.2-sol,openai/gpt-6.1-terra,openai/gpt-6-sol,openai/gpt-5.6-sol,openai/gpt-5.6-terra,x-ai/grok-4.7,x-ai/grok-4.6,x-ai/grok-4.5,z-ai/glm-5.4,z-ai/glm-5.3-flash,z-ai/glm-5.2,z-ai/glm-5.1,z-ai/glm-5-turbo,nvidia/nemotron-3.5-super-vl,nvidia/nemotron-3-ultra,nvidia/nemotron-3-nano-omni,cohere/command-a-plus,cohere/north-mini-code,cohere/command-a-reasoning,cohere/command-a-vision,cohere/command-a,sensenova/sensenova-6.8-flash-lite,*",
        validation_alias=AliasChoices("XKIRO_ALLOWED_MODELS", "XK_IRO_ALLOWED_MODELS"),
    )
    xkiro_daily_image_limit: int = Field(
        25,
        validation_alias=AliasChoices("XKIRO_DAILY_IMAGE_LIMIT", "HINAA_XKIRO_DAILY_IMAGE_LIMIT"),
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
    visible_providers_raw: str = Field("", alias="HINAA_VISIBLE_PROVIDERS")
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
        "claude-sonnet-4-6-free,claude-sonnet-4.6,deepseek-v4-flash-free",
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
        validation_alias=AliasChoices(
            "PLATFORM_RESPAN_AI_API_KEY", "RESPAN_AI_API_KEY", "RESPAN_API_KEY"
        ),
    )
    respan_base_url: str = Field(
        "https://api.respan.ai/api",
        validation_alias=AliasChoices(
            "PLATFORM_RESPAN_AI_BASE_URL", "RESPAN_AI_BASE_URL", "RESPAN_BASE_URL"
        ),
    )
    respan_model: str = Field(
        "gpt-4o-mini",
        validation_alias=AliasChoices("RESPAN_AI_MODEL", "RESPAN_MODEL"),
    )
    respan_allowed_models_raw: str = Field(
        "gpt-4o-mini,gpt-4o,claude-3-5-sonnet,gemini-1.5-flash,*",
        validation_alias=AliasChoices("RESPAN_AI_ALLOWED_MODELS", "RESPAN_ALLOWED_MODELS"),
    )
    # Coarena AI Gateway — free frontier models (deepseek-v4-1-flash-1017, gemini-3-8-flash)
    coarena_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("COARENA_API_KEY", "COARENA_KEY"),
    )
    coarena_base_url: str = Field(
        "https://coarena.ai/api/v1",
        validation_alias=AliasChoices("COARENA_BASE_URL"),
    )
    coarena_model: str = Field(
        "deepseek-v4-1-flash-1017",
        validation_alias=AliasChoices("COARENA_MODEL"),
    )
    coarena_allowed_models_raw: str = Field(
        "deepseek-v4-1-flash-1017,gemini-3-8-flash,claude-sonnet-5-5,claude-opus-5-5,claude-fable-5,claude-fable-5-1,claude-fable-5-2,claude-haiku-5-5,gemini-4-argon,gemini-4-carbon,grok-4-7,glm-5-3-flash,hy4,kimi-k3,kimi-k3-1-pro,mimo-v2-6-pro,minimax-m3-1-flash,qwen3-8-2-4t-a95b,*",
        validation_alias=AliasChoices("COARENA_ALLOWED_MODELS"),
    )
    # Top-Tools AI Gateway — OpenAI-compatible Pro gateway
    # (Top-Tools-Ai-Pro 1M context, vision, tool calls)
    toptools_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("TOPTOOLS_API_KEY", "TOPTOOLS_AI_API_KEY", "TOPTOOLS_KEY"),
    )
    toptools_base_url: str = Field(
        "https://top-tools-ai.com/api/v1",
        validation_alias=AliasChoices("TOPTOOLS_BASE_URL", "TOPTOOLS_AI_BASE_URL"),
    )
    toptools_model: str = Field(
        "Top-Tools-Ai-Pro",
        validation_alias=AliasChoices("TOPTOOLS_MODEL", "TOPTOOLS_AI_MODEL"),
    )
    toptools_allowed_models_raw: str = Field(
        "Top-Tools-Ai-Pro,Top-Tools-Ai-Basic,Top-Tools-Ai-Max,*",
        validation_alias=AliasChoices("TOPTOOLS_ALLOWED_MODELS", "TOPTOOLS_AI_ALLOWED_MODELS"),
    )
    # TokenRouter Gateway — OpenAI-compatible multi-provider router (DeepSeek & frontier models)
    tokenrouter_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "TOKENROUTER_API_KEY", "TOKEN_ROUTER_API_KEY", "TOKENROUTER_KEY"
        ),
    )
    tokenrouter_base_url: str = Field(
        "https://api.tokenrouter.com/v1",
        validation_alias=AliasChoices("TOKENROUTER_BASE_URL", "TOKEN_ROUTER_BASE_URL"),
    )
    tokenrouter_model: str = Field(
        "deepseek/deepseek-chat",
        validation_alias=AliasChoices("TOKENROUTER_MODEL", "TOKEN_ROUTER_MODEL"),
    )
    tokenrouter_allowed_models_raw: str = Field(
        "deepseek/deepseek-chat,deepseek/deepseek-reasoner,deepseek-chat,deepseek-reasoner,*",
        validation_alias=AliasChoices("TOKENROUTER_ALLOWED_MODELS", "TOKEN_ROUTER_ALLOWED_MODELS"),
    )
    # Adaption Labs AI Gateway — OpenAI-compatible multi-model endpoint (deepseek-v4.1-flash-1017, SEA-LION, Qwen, GLM, Gemma)
    adaptionlabs_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "ADAPTIONLABS_API_KEY", "ADAPTION_LABS_API_KEY", "HINAA_ADAPTIONLABS_API_KEY"
        ),
    )
    adaptionlabs_base_url: str = Field(
        "https://api.prod.adaptionlabs.ai/api/v1",
        validation_alias=AliasChoices(
            "ADAPTIONLABS_BASE_URL", "ADAPTION_LABS_BASE_URL", "HINAA_ADAPTIONLABS_BASE_URL"
        ),
    )
    adaptionlabs_model: str = Field(
        "deepseek-v4.1-flash-1017",
        validation_alias=AliasChoices(
            "ADAPTIONLABS_MODEL", "ADAPTION_LABS_MODEL", "HINAA_ADAPTIONLABS_MODEL"
        ),
    )
    adaptionlabs_allowed_models_raw: str = Field(
        "deepseek-v4.1-flash-1017,qwen-SEA-LION-v5-397b-a17b-plus,qwen3.5-397b,qwen4-35b-a3b,nemotron-SEA-LION-v4.8-120b-a12b,glm-5.3-flash,glm-5.2,gemma-4-31b-it,gemma-4-26b-a4b-it,*",
        validation_alias=AliasChoices(
            "ADAPTIONLABS_ALLOWED_MODELS", "ADAPTION_LABS_ALLOWED_MODELS"
        ),
    )
    # Databricks Foundation Model API / AI Gateway (OpenAI-compatible /serving-endpoints)
    databricks_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "DATABRICKS_API_KEY", "DATABRICKS_TOKEN", "HINAA_DATABRICKS_TOKEN"
        ),
    )
    databricks_base_url: str = Field(
        "",
        validation_alias=AliasChoices(
            "DATABRICKS_BASE_URL", "DATABRICKS_HOST", "HINAA_DATABRICKS_BASE_URL"
        ),
    )
    databricks_model: str = Field(
        "databricks-gpt-oss-120b",
        validation_alias=AliasChoices(
            "DATABRICKS_MODEL", "HINAA_DATABRICKS_MODEL"
        ),
    )
    databricks_allowed_models_raw: str = Field(
        "databricks-gpt-oss-120b,databricks-gpt-oss-20b,databricks-qwen3-next-80b-a3b-instruct,databricks-llama-4-maverick,databricks-meta-llama-3-3-70b-instruct,databricks-gemma-3-12b,databricks-qwen3-5-122b,*",
        validation_alias=AliasChoices(
            "DATABRICKS_ALLOWED_MODELS", "HINAA_DATABRICKS_ALLOWED_MODELS"
        ),
    )
    # Explicit manual-only opt-in OpenAI-compatible provider for user-approved open-weight / uncensored models.
    # NEVER default primary, NEVER auto-fallback, and NEVER bypasses HINA tool approvals / sandbox / intent gates.
    allow_manual_uncensored_models: bool = Field(
        False,
        validation_alias=AliasChoices(
            "HINAA_ALLOW_MANUAL_UNCENSORED_MODELS", "ALLOW_MANUAL_UNCENSORED_MODELS"
        ),
    )
    bypassed_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "BYPASSED_API_KEY", "HINAA_BYPASSED_API_KEY", "CUSTOM_UNCENSORED_API_KEY"
        ),
    )
    bypassed_base_url: str = Field(
        "https://api.bypassed.sh/v1",
        validation_alias=AliasChoices(
            "BYPASSED_BASE_URL", "HINAA_BYPASSED_BASE_URL", "CUSTOM_UNCENSORED_BASE_URL"
        ),
    )
    bypassed_model: str = Field(
        "deepseek-v4.1-flash-unlocked-free",
        validation_alias=AliasChoices(
            "BYPASSED_MODEL", "HINAA_BYPASSED_MODEL", "CUSTOM_UNCENSORED_MODEL"
        ),
    )
    bypassed_allowed_models_raw: str = Field(
        "deepseek-v4.1-flash-unlocked-free",
        validation_alias=AliasChoices(
            "BYPASSED_ALLOWED_MODELS", "HINAA_BYPASSED_ALLOWED_MODELS"
        ),
    )
    # CanTrustAI Gateway — high-speed DeepSeek and Claude models
    cantrust_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices(
            "CANTRUST_API_KEY", "CANTRUSTAI_API_KEY", "CANTRUST_AI_API_KEY"
        ),
    )
    cantrust_base_url: str = Field(
        "https://api.cantrustai.xyz/v1",
        validation_alias=AliasChoices(
            "CANTRUST_BASE_URL", "CANTRUSTAI_BASE_URL", "CANTRUST_AI_BASE_URL"
        ),
    )
    cantrust_model: str = Field(
        "deepseek/deepseek-v4.1-flash",
        validation_alias=AliasChoices("CANTRUST_MODEL", "CANTRUSTAI_MODEL"),
    )
    cantrust_allowed_models_raw: str = Field(
        "deepseek/deepseek-v4.1-flash",
        validation_alias=AliasChoices("CANTRUST_ALLOWED_MODELS", "CANTRUSTAI_ALLOWED_MODELS"),
    )
    # ML AI Code (https://code.ml.ai) — cloud coding automations / routines API
    mlai_code_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("MLAI_CODE_API_KEY", "MLAI_API_KEY"),
    )
    mlai_code_base_url: str = Field(
        "https://code.ml.ai",
        validation_alias=AliasChoices("MLAI_CODE_BASE_URL", "MLAI_BASE_URL"),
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
        validation_alias=AliasChoices(
            "BRIGHT_DATA_BROWSER_WS", "BRD_BROWSER_WS", "BRIGHT_DATA_BROWSER_URL"
        ),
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
    youcom_base_url: str = Field(
        "https://api.you.com",
        validation_alias=AliasChoices(
            "YOUCOM_BASE_URL", "YOUCOM_API_BASE_URL", "YOUCOM_SEARCH_BASE_URL"
        ),
    )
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
    magnific_reference_path: str = Field(
        "/v1/ai/text-to-image/flux-kontext-pro", alias="MAGNIFIC_REFERENCE_PATH"
    )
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
    telephony_max_calls_per_hour: int = Field(
        5, ge=0, le=1000, alias="HINAA_TELEPHONY_MAX_CALLS_PER_HOUR"
    )
    telephony_max_call_turns: int = Field(40, ge=1, le=500, alias="HINAA_TELEPHONY_MAX_CALL_TURNS")
    telephony_proactive: bool = Field(False, alias="HINAA_TELEPHONY_PROACTIVE")
    telephony_user_id: str = Field("", alias="HINAA_TELEPHONY_USER_ID")
    telephony_speech_language: str = Field("en-US", alias="HINAA_TELEPHONY_SPEECH_LANGUAGE")
    telephony_say_voice: str = Field("Polly.Joanna", alias="HINAA_TELEPHONY_SAY_VOICE")
    elevenlabs_api_key: SecretStr | None = Field(None, alias="ELEVENLABS_API_KEY")
    elevenlabs_base_url: str = Field("https://api.elevenlabs.io", alias="ELEVENLABS_BASE_URL")
    elevenlabs_voice_id: str = Field("WUgmmuDCpFXQ4z0NUUYX", alias="ELEVENLABS_VOICE_ID")
    elevenlabs_hinaa_voice_id: str = Field(
        "WUgmmuDCpFXQ4z0NUUYX", alias="ELEVENLABS_HINAA_VOICE_ID"
    )
    elevenlabs_hiro_voice_id: str = Field("ErXwobaYiN019PkySvjV", alias="ELEVENLABS_HIRO_VOICE_ID")
    elevenlabs_model_id: str = Field("eleven_turbo_v2_5", alias="ELEVENLABS_MODEL_ID")
    elevenlabs_stt_model_id: str = Field("scribe_v2", alias="ELEVENLABS_STT_MODEL_ID")
    elevenlabs_tts_model_fast: str = Field("eleven_turbo_v2_5", alias="ELEVENLABS_TTS_MODEL_FAST")
    elevenlabs_tts_model_expressive: str = Field(
        "eleven_multilingual_v2", alias="ELEVENLABS_TTS_MODEL_EXPRESSIVE"
    )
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
    deepgram_tts_model_cute: str = Field("aura-2-thalia-en", alias="DEEPGRAM_TTS_MODEL_CUTE")
    edge_tts_voice_hinaa: str = Field("en-US-AnaNeural", alias="EDGE_TTS_VOICE_HINAA")
    heygen_api_key: SecretStr | None = Field(
        None,
        validation_alias=AliasChoices("HEYGEN_API_KEY", "Heygen_API_KEY"),
    )
    heygen_base_url: str = Field(
        "https://api.heygen.com",
        validation_alias=AliasChoices("HEYGEN_BASE_URL", "Heygen_BASE_URL"),
    )
    # /v1/listen only accepts prerecorded models; flux is realtime-only and 404s here.
    deepgram_stt_model: str = Field("nova-2-general", alias="DEEPGRAM_STT_MODEL")
    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:5174",
            "http://localhost:5174",
            "http://127.0.0.1:5175",
            "http://localhost:5175",
            "https://hinaa-workspace.vercel.app",
        ],
        alias="HINAA_ALLOWED_ORIGINS",
    )
    # Extra explicit origins (merged with HINAA_ALLOWED_ORIGINS) and the preview
    # deployment pattern. Unset regex -> project-scoped Vercel previews; "" disables.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=list, alias="HINAA_CORS_ORIGINS"
    )
    cors_origin_regex: str | None = Field(None, alias="HINAA_CORS_ORIGIN_REGEX")
    log_format: Literal["text", "json"] = Field("text", alias="HINAA_LOG_FORMAT")
    metrics_token: SecretStr | None = Field(None, alias="HINAA_METRICS_TOKEN")
    max_body_bytes: int = Field(25 * 1024 * 1024, ge=0, alias="HINAA_MAX_BODY_BYTES")
    max_upload_bytes: int = Field(600 * 1024 * 1024, ge=0, alias="HINAA_MAX_UPLOAD_BYTES")
    # None = auto: on in production, off elsewhere (dev/tests) unless set explicitly.
    rate_limit_enabled: bool | None = Field(None, alias="HINAA_RATE_LIMIT_ENABLED")
    rate_limit_per_minute: int = Field(600, ge=0, alias="HINAA_RATE_LIMIT_PER_MINUTE")
    rate_limit_expensive_per_minute: int = Field(
        30, ge=0, alias="HINAA_RATE_LIMIT_EXPENSIVE_PER_MINUTE"
    )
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
    llm_stream_idle_timeout_seconds: float = Field(
        30.0, alias="HINAA_LLM_STREAM_IDLE_TIMEOUT_SECONDS"
    )
    # The first token gets a far shorter leash than the tokens after it. A
    # brain that has said NOTHING for ~8s has not started thinking slowly — it
    # has hung, and every extra second of silence is a second he stares at a
    # frozen veil. Measured on production: a dead primary held turns for the
    # full 30s idle budget before the fallback chain even started. Once the
    # stream is flowing, the normal idle budget above takes over, so slow-but-
    # alive reasoning models are never killed mid-thought.
    llm_stream_first_token_timeout_seconds: float = Field(
        8.0, alias="HINAA_LLM_STREAM_FIRST_TOKEN_TIMEOUT_SECONDS"
    )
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
    dev_auth_subject: str = Field("local-dev-user", alias="HINAA_DEV_AUTH_SUBJECT")
    oidc_issuer: str | None = Field(None, alias="HINAA_OIDC_ISSUER")
    allow_oidc_scaffold_tokens: bool = Field(False, alias="HINAA_ALLOW_OIDC_SCAFFOLD_TOKENS")
    # Machine-touching tools (clipboard, screen, file I/O, process launch) stay on
    # the host until a verified session can replace the origin check. See tools/policy.py.
    allow_remote_local_tools: bool = Field(False, alias="HINAA_ALLOW_REMOTE_LOCAL_TOOLS")
    allow_tunnel_dev_auth: bool = Field(False, alias="HINAA_ALLOW_TUNNEL_DEV_AUTH")
    full_autonomy: bool = Field(False, alias="HINAA_FULL_AUTONOMY")
    auto_approve: bool = Field(False, alias="HINAA_AUTO_APPROVE")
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
    tinyfish_search_timeout_seconds: float = Field(
        10.0, alias="HINAA_TINYFISH_SEARCH_TIMEOUT_SECONDS"
    )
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
    browser_use_base_url: str = Field(
        "https://api.browser-use.com/api/v2", alias="BROWSER_USE_BASE_URL"
    )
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
    magnific_daily_soft_target_override: int | None = Field(
        None, alias="MAGNIFIC_DAILY_SOFT_TARGET_OVERRIDE"
    )
    magnific_monthly_plan_credits: int = Field(45000, alias="MAGNIFIC_MONTHLY_PLAN_CREDITS")
    magnific_billing_cycle_anchor_day: int = Field(3, alias="MAGNIFIC_BILLING_CYCLE_ANCHOR_DAY")
    magnific_video_generation_enabled: bool = Field(
        False, alias="MAGNIFIC_VIDEO_GENERATION_ENABLED"
    )
    video_mode: str = Field("auto_economy", alias="VIDEO_MODE")
    hinaa_allowed_user_ids: str | None = Field(None, alias="HINAA_ALLOWED_USER_IDS")
    api_key_pepper: SecretStr | None = Field(None, alias="HINAA_API_KEY_PEPPER")
    cx_gateway_quota_url: str | None = Field(None, alias="CX_GATEWAY_QUOTA_URL")
    cx_gateway_quota_key: SecretStr | None = Field(None, alias="CX_GATEWAY_QUOTA_KEY")
    persistence_enabled: bool = Field(True, alias="HINAA_PERSISTENCE_ENABLED")
    reminder_scheduler_enabled: bool = Field(True, alias="HINAA_REMINDER_SCHEDULER_ENABLED")
    news_scheduler_enabled: bool = Field(True, alias="HINAA_NEWS_SCHEDULER_ENABLED")
    news_tick_seconds: float = Field(300.0, gt=0, le=3600, alias="HINAA_NEWS_TICK_SECONDS")
    google_oauth_client_id: str | None = Field(None, alias="GOOGLE_OAUTH_CLIENT_ID")
    google_oauth_client_secret: SecretStr | None = Field(None, alias="GOOGLE_OAUTH_CLIENT_SECRET")
    google_oauth_redirect_uri: str | None = Field(None, alias="GOOGLE_OAUTH_REDIRECT_URI")
    social_token_key: SecretStr | None = Field(None, alias="HINAA_SOCIAL_TOKEN_KEY")
    social_media_root: str | None = Field(None, alias="HINAA_SOCIAL_MEDIA_ROOT")
    productivity_currency: str = Field(
        "NPR", min_length=3, max_length=3, alias="HINAA_PRODUCTIVITY_CURRENCY"
    )
    reminder_tick_seconds: float = Field(20.0, gt=0, le=600, alias="HINAA_REMINDER_TICK_SECONDS")
    # Catch-up after downtime is a feature; announcing yesterday's appointment
    # this morning as if it were news is not.
    reminder_fire_grace_seconds: int = Field(
        7200, ge=60, le=86400, alias="HINAA_REMINDER_FIRE_GRACE_SECONDS"
    )
    environment: str = Field("development", alias="ENVIRONMENT")
    local_workspace_dir: Path = Field(
        Path.home() / ".hinaa" / "workspace", alias="HINAA_LOCAL_WORKSPACE_DIR"
    )
    agent_runtime_enabled: bool = Field(True, alias="HINAA_AGENT_RUNTIME_ENABLED")
    agent_max_steps: int = Field(12, ge=1, le=100, alias="HINAA_AGENT_MAX_STEPS")
    agent_max_replans: int = Field(2, ge=0, le=10, alias="HINAA_AGENT_MAX_REPLANS")
    agent_default_step_attempts: int = Field(
        2, ge=1, le=5, alias="HINAA_AGENT_DEFAULT_STEP_ATTEMPTS"
    )
    agent_run_timeout_seconds: float = Field(
        300.0, gt=0, le=3600, alias="HINAA_AGENT_RUN_TIMEOUT_SECONDS"
    )
    agent_default_tool_timeout_seconds: float = Field(
        60.0, gt=0, le=600, alias="HINAA_AGENT_DEFAULT_TOOL_TIMEOUT_SECONDS"
    )
    agent_recovery_enabled: bool = Field(True, alias="HINAA_AGENT_RECOVERY_ENABLED")

    @model_validator(mode="after")
    def validate_generation_budgets(self) -> Settings:
        """Clamp contradictory generation budgets at startup (directive §43).

        Dangerous combinations are *corrected* (never silently honored) and
        the corrections are recorded for the provider layer to log.
        """
        corrections: list[str] = []
        if self.llm_max_output_tokens < 256:
            corrections.append(
                f"HINAA_LLM_MAX_OUTPUT_TOKENS={self.llm_max_output_tokens} below sane minimum; "
                    f"clamped to 256"
            )
            object.__setattr__(self, "llm_max_output_tokens", 256)
        if self.llm_stream_char_budget < 1_000:
            corrections.append(
                f"HINAA_LLM_STREAM_CHAR_BUDGET={self.llm_stream_char_budget} below sane minimum; "
                    f"clamped to 1,000"
            )
            object.__setattr__(self, "llm_stream_char_budget", 1_000)
        if self.llm_max_continuations < 0:
            corrections.append("HINAA_LLM_MAX_CONTINUATIONS negative; clamped to 0")
            object.__setattr__(self, "llm_max_continuations", 0)
        if self.llm_max_continuations > 8:
            corrections.append(
                f"HINAA_LLM_MAX_CONTINUATIONS={self.llm_max_continuations} exceeds safe ceiling 8; "
                    f"clamped"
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
                f"HINAA_LLM_TIMEOUT_SECONDS={self.llm_timeout_seconds}s too low for long-form "
                    f"generation; clamped to 30s"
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
                f"{self.llm_stream_idle_timeout_seconds}s idle timeout, so the wall clock would "
                    f"kill "
                "healthy long answers before silence ever got to decide; raised to 4x the idle "
                    "timeout"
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
                "FATAL CONFIGURATION ERROR: Development authentication bypass cannot be enabled in "
                    "production. "
                "Set HINAA_AUTH_MODE=clerk and configure HINAA_ALLOWED_USER_IDS."
            )
        if env == "production" and self.allow_tunnel_dev_auth:
            raise ValueError(
                "FATAL CONFIGURATION ERROR: HINAA_ALLOW_TUNNEL_DEV_AUTH lets public requests act "
                    "as the owner. "
                "Set it to false in production."
            )
        if env == "production" and is_placeholder_origin(self.realtime_public_origin):
            raise ValueError(
                "FATAL CONFIGURATION ERROR: HINAA_REALTIME_PUBLIC_ORIGIN is still a REPLACE_WITH "
                    "placeholder. "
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

    @property
    def azure_configured(self) -> bool:
        return bool(
            self.azure_speech_key
            and self.azure_speech_key.get_secret_value()
            and self.azure_speech_region
        )

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.get_secret_value())

    @property
    def gemini_allowed_models(self) -> list[str]:
        configured = [
            model.strip() for model in self.gemini_allowed_models_raw.split(",") if model.strip()
        ]
        models = list(configured)
        if self.gemini_model:
            if self.gemini_model in models:
                models.remove(self.gemini_model)
            models.insert(0, self.gemini_model)
        return models or [self.gemini_model]

    def resolve_gemini_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.gemini_model
        if model not in self.gemini_allowed_models:
            return self.gemini_model
        return model

    @property
    def claude_configured(self) -> bool:
        return bool(
            self.claude_api_key
            and self.claude_api_key.get_secret_value()
            and self.active_claude_base_url
        )

    @property
    def active_claude_key(self) -> SecretStr | None:
        if self.claude_api_key and self.claude_api_key.get_secret_value():
            return self.claude_api_key
        return None

    @property
    def active_claude_base_url(self) -> str | None:
        value = self.claude_base_url.strip().rstrip("/")
        return value or None

    @property
    def is_mwapi_claude_gateway(self) -> bool:
        return urlparse(self.active_claude_base_url or "").hostname == "api.mwapi.dev"

    @property
    def active_claude_protocol(self) -> Literal["anthropic", "openai-compatible"]:
        if self.claude_protocol != "auto":
            return self.claude_protocol
        # The provider's successful HINAA verification uses its Claude-compatible
        # Messages route with Bearer authorization; keep OpenAI mode opt-in.
        return "anthropic"

    def _normalize_claude_model(self, model: str) -> str:
        if self.is_mwapi_claude_gateway:
            return MWAPI_CLAUDE_MODEL_ALIASES.get(model, model)
        return model

    @property
    def active_claude_model(self) -> str:
        return self._normalize_claude_model(self.claude_model or self.claude_model_default)

    def claude_tier_model(self, tier: Literal["fast", "default", "deep"]) -> str:
        if tier == "fast":
            return self._normalize_claude_model(self.claude_model_fast)
        if tier == "deep":
            return self._normalize_claude_model(self.claude_model_deep)
        return self.active_claude_model

    @model_validator(mode="after")
    def _prefer_claude_when_keyed(self) -> Settings:
        if (
            "provider_mode" not in self.model_fields_set
            and self.claude_prefer_when_keyed
            and self.claude_configured
        ):
            self.provider_mode = "claude"
        return self

    @property
    def claude_allowed_models(self) -> list[str]:
        configured = [
            model.strip() for model in self.claude_allowed_models_raw.split(",") if model.strip()
        ]
        if self.is_mwapi_claude_gateway and (
            not configured
            or self.claude_allowed_models_raw == OFFICIAL_CLAUDE_DEFAULT_MODELS
            or all(model in MWAPI_CLAUDE_MODEL_ALIASES for model in configured)
        ):
            # A legacy browser/backend list containing only official IDs is not
            # an intentional gateway restriction; replace it with the documented
            # gateway catalog so the model selector immediately recovers.
            configured = MWAPI_CLAUDE_DEFAULT_MODELS.split(",")
        models = [self._normalize_claude_model(model) for model in configured]
        active_model = self.active_claude_model
        if active_model and active_model not in models:
            models.insert(0, active_model)
        return list(dict.fromkeys(models))

    def resolve_claude_model(self, requested: str | None = None) -> str:
        model = self._normalize_claude_model((requested or "").strip() or self.active_claude_model)
        if model not in self.claude_allowed_models:
            allowed = ", ".join(self.claude_allowed_models)
            raise ValueError(f"Claude model is not in HINAA_CLAUDE_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def qwen_configured(self) -> bool:
        return bool(
            self.qwen_api_key and self.qwen_api_key.get_secret_value() and self.active_qwen_base_url
        )

    @property
    def active_qwen_key(self) -> SecretStr | None:
        if self.qwen_api_key and self.qwen_api_key.get_secret_value():
            return self.qwen_api_key
        return None

    @property
    def active_qwen_base_url(self) -> str | None:
        value = self.qwen_base_url.strip().rstrip("/")
        return value or None

    @property
    def qwen_allowed_models(self) -> list[str]:
        configured = [
            model.strip() for model in self.qwen_allowed_models_raw.split(",") if model.strip()
        ]
        models = configured or [self.qwen_model]
        if self.qwen_model and self.qwen_model not in models:
            models.insert(0, self.qwen_model)
        return list(dict.fromkeys(models))

    def resolve_qwen_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.qwen_model
        if model not in self.qwen_allowed_models:
            allowed = ", ".join(self.qwen_allowed_models)
            raise ValueError(f"Qwen model is not in HINAA_QWEN_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def groq_configured(self) -> bool:
        return bool(self.groq_api_key and self.groq_api_key.get_secret_value())

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_key.get_secret_value())

    @property
    def custom_configured(self) -> bool:
        return bool(
            (
                self.openai_codex_api_key
                and self.openai_codex_api_key.get_secret_value()
                and self.openai_codex_base_url
            )
            or (
                self.codecraft_api_key
                and self.codecraft_api_key.get_secret_value()
                and self.active_codecraft_base_url
            )
        )

    @property
    def agent_router_configured(self) -> bool:
        return bool(
            self.agent_router_api_key
            and self.agent_router_api_key.get_secret_value()
            and self.active_agent_router_base_url
        )

    @property
    def codecraft_configured(self) -> bool:
        return bool(
            self.codecraft_api_key
            and self.codecraft_api_key.get_secret_value()
            and self.active_codecraft_base_url
        )

    @property
    def youcom_configured(self) -> bool:
        return bool(self.youcom_api_key and self.youcom_api_key.get_secret_value())

    @property
    def exa_configured(self) -> bool:
        return bool(self.exa_api_key and self.exa_api_key.get_secret_value().strip())

    @property
    def active_exa_base_url(self) -> str:
        url = (self.exa_base_url or "https://api.exa.ai").rstrip("/")
        if "dashboard.exa.ai" in url:
            return "https://api.exa.ai"
        return url

    @property
    def magnific_configured(self) -> bool:
        if self.magnific_disabled:
            return False
        primary = self.magnific_api_key and self.magnific_api_key.get_secret_value().strip()
        fallback = self.freepik_api_key and self.freepik_api_key.get_secret_value().strip()
        return bool(primary or fallback)

    @property
    def cx_gateway_configured(self) -> bool:
        return bool(
            self.cx_gateway_api_key
            and self.cx_gateway_api_key.get_secret_value()
            and self.cx_gateway_base_url
        )

    @property
    def active_cx_key(self) -> SecretStr | None:
        if self.cx_gateway_api_key and self.cx_gateway_api_key.get_secret_value():
            return self.cx_gateway_api_key
        return None

    @property
    def cx_allowed_models(self) -> list[str]:
        models = [m.strip() for m in self.cx_gateway_allowed_models_raw.split(",") if m.strip()]
        return models or [self.cx_gateway_model]

    @property
    def active_cx_base_url(self) -> str | None:
        value = (self.cx_gateway_base_url or "").strip().rstrip("/")
        if not value:
            return None
        return value if value.endswith("/v1") else f"{value}/v1"

    def resolve_cx_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.cx_gateway_model
        if model in self.cx_allowed_models:
            return model
        if model.startswith("cx/") and model[3:] in self.cx_allowed_models:
            return model
        if f"cx/{model}" in self.cx_allowed_models:
            return model
        # Default gracefully to cx_gateway_model if requested is not listed
        return self.cx_gateway_model

    @property
    def active_freepik_key(self) -> SecretStr | None:
        return self.freepik_api_key or self.magnific_api_key

    @property
    def freepik_configured(self) -> bool:
        key = self.active_freepik_key
        return bool(key and key.get_secret_value().strip())

    @property
    def magnific_daily_credit_budget(self) -> int:
        return self.magnific_daily_soft_target_override or 1600

    @property
    def fish_audio_configured(self) -> bool:
        return bool(self.fish_audio_api_key and self.fish_audio_api_key.get_secret_value())

    @property
    def fish_audio_voice_ids(self) -> tuple[str, str]:
        return self.fish_audio_hinaa_voice_id, self.fish_audio_hiro_voice_id

    @property
    def elevenlabs_configured(self) -> bool:
        return bool(
            self.elevenlabs_api_key
            and self.elevenlabs_api_key.get_secret_value()
            and self.elevenlabs_voice_id
        )

    @property
    def deepgram_configured(self) -> bool:
        return bool(self.deepgram_api_key and self.deepgram_api_key.get_secret_value())

    @property
    def heygen_configured(self) -> bool:
        return bool(self.heygen_api_key and self.heygen_api_key.get_secret_value())

    @property
    def active_openai_key(self) -> SecretStr | None:
        if self.openai_api_key and self.openai_api_key.get_secret_value():
            return self.openai_api_key
        return None

    @property
    def active_openai_model(self) -> str:
        return self.openai_model

    @property
    def active_custom_key(self) -> SecretStr | None:
        if self.openai_codex_api_key and self.openai_codex_api_key.get_secret_value():
            return self.openai_codex_api_key
        if self.codecraft_api_key and self.codecraft_api_key.get_secret_value():
            return self.codecraft_api_key
        return None

    @property
    def active_custom_model(self) -> str:
        if self.openai_codex_api_key and self.openai_codex_api_key.get_secret_value():
            return self.openai_codex_model
        if self.codecraft_api_key and self.codecraft_api_key.get_secret_value():
            return self.codecraft_model
        return self.openai_codex_model

    @property
    def custom_allowed_models(self) -> list[str]:
        configured = [
            model.strip()
            for model in self.openai_codex_allowed_models_raw.split(",")
            if model.strip()
        ]
        if self.codecraft_configured:
            configured.extend(self.codecraft_allowed_models)
        models = list(dict.fromkeys(configured)) or [self.active_custom_model]
        if self.active_custom_model and self.active_custom_model not in models:
            models.insert(0, self.active_custom_model)
        return models

    def resolve_custom_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_custom_model
        if "*" not in self.custom_allowed_models and model not in self.custom_allowed_models:
            allowed = ", ".join(self.custom_allowed_models)
            raise ValueError(
                f"Custom gateway model is not in OPENAI_CODEX_ALLOWED_MODELS: {allowed}"
            )
        return model

    @property
    def active_custom_base_url(self) -> str | None:
        value = (self.openai_codex_base_url or "").strip().rstrip("/")
        if not value and self.codecraft_configured:
            return self.active_codecraft_base_url
        if not value:
            return None
        return value if value.endswith("/v1") else f"{value}/v1"

    @property
    def openai_allowed_models(self) -> list[str]:
        configured = [
            model.strip() for model in self.openai_allowed_models_raw.split(",") if model.strip()
        ]
        models = configured or ["gpt-5-mini"]
        if self.openai_model and self.openai_model not in models:
            models.append(self.openai_model)
        return models

    def resolve_openai_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_openai_model
        if model not in self.openai_allowed_models:
            allowed = ", ".join(self.openai_allowed_models)
            raise ValueError(f"OpenAI model is not in HINAA_OPENAI_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def active_agent_router_key(self) -> SecretStr | None:
        if self.agent_router_api_key and self.agent_router_api_key.get_secret_value():
            return self.agent_router_api_key
        return None

    @property
    def active_agent_router_model(self) -> str:
        return self.agent_router_model

    @property
    def active_agent_router_base_url(self) -> str | None:
        value = (self.agent_router_base_url or "").strip().rstrip("/")
        if not value:
            return None
        if value.endswith("/dashboard"):
            value = value[:-10].rstrip("/")
        return value if value.endswith("/v1") else f"{value}/v1"

    @property
    def agent_router_allowed_models(self) -> list[str]:
        configured = [
            model.strip()
            for model in self.agent_router_allowed_models_raw.split(",")
            if model.strip()
        ]
        models = configured or [self.agent_router_model]
        if self.agent_router_model and self.agent_router_model not in models:
            models.insert(0, self.agent_router_model)
        return models

    def resolve_agent_router_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_agent_router_model
        if (
            "*" not in self.agent_router_allowed_models
            and model not in self.agent_router_allowed_models
        ):
            allowed = ", ".join(self.agent_router_allowed_models)
            raise ValueError(f"Agent router model is not in AGENT_ROUTER_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def active_codecraft_key(self) -> SecretStr | None:
        if self.codecraft_api_key and self.codecraft_api_key.get_secret_value():
            return self.codecraft_api_key
        return None

    @property
    def active_codecraft_model(self) -> str:
        return self.codecraft_model

    @property
    def active_codecraft_base_url(self) -> str | None:
        value = (self.codecraft_base_url or "").strip().rstrip("/")
        if not value:
            return None
        if value.endswith("/dashboard"):
            value = value[:-10].rstrip("/")
        return value if value.endswith("/v1") else f"{value}/v1"

    @property
    def codecraft_allowed_models(self) -> list[str]:
        configured = [
            model.strip() for model in self.codecraft_allowed_models_raw.split(",") if model.strip()
        ]
        models = configured or [self.codecraft_model]
        if self.codecraft_model and self.codecraft_model not in models:
            models.insert(0, self.codecraft_model)
        return list(dict.fromkeys(models))

    def resolve_codecraft_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_codecraft_model
        if "*" not in self.codecraft_allowed_models and model not in self.codecraft_allowed_models:
            allowed = ", ".join(self.codecraft_allowed_models)
            raise ValueError(f"CodeCraft model is not in CODE_CRAFT_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def ollama_configured(self) -> bool:
        return bool(self.ollama_base_url and self.ollama_base_url.strip())

    @property
    def active_ollama_base_url(self) -> str:
        value = (self.ollama_base_url or "http://localhost:11434").strip().rstrip("/")
        if not value.endswith("/v1"):
            value = f"{value}/v1"
        return value

    @property
    def active_ollama_model(self) -> str:
        return self.ollama_model or "dolphin-mistral:7b"

    @property
    def ollama_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.ollama_allowed_models_raw.split(",") if m.strip()]
        return configured or ["*"]

    def resolve_ollama_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_ollama_model
        if "*" not in self.ollama_allowed_models and model not in self.ollama_allowed_models:
            allowed = ", ".join(self.ollama_allowed_models)
            raise ValueError(f"Ollama model is not in OLLAMA_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def active_omniroute_base_url(self) -> str:
        value = (self.omniroute_base_url or "").strip().rstrip("/")
        if not value:
            return ""
        if "://" not in value:
            value = f"http://{value}"
        if not value.endswith("/v1"):
            value = f"{value}/v1"
        return value

    @property
    def omniroute_is_local(self) -> bool:
        """Only a loopback gateway counts as this deployment's fallback.

        The brief for OmniRoute is a local gateway that keeps her talking when
        the paid brains are down. A remote URL would route the owner's prompts
        through somebody else's server, so it is refused here rather than warned
        about.
        """
        host = (urlparse(self.active_omniroute_base_url).hostname or "").lower()
        return host in {"127.0.0.1", "localhost", "::1", "0.0.0.0"}

    @property
    def omniroute_configured(self) -> bool:
        """Declared, not proven. Whether the gateway answers is measured live."""
        return bool(self.omniroute_enabled and self.omniroute_is_local)

    @property
    def pgsgrove_configured(self) -> bool:
        return bool(
            self.pgsgrove_api_key
            and self.pgsgrove_api_key.get_secret_value()
            and self.active_pgsgrove_base_url
        )

    @property
    def active_pgsgrove_key(self) -> SecretStr | None:
        if self.pgsgrove_api_key and self.pgsgrove_api_key.get_secret_value():
            return self.pgsgrove_api_key
        return None

    @property
    def active_pgsgrove_base_url(self) -> str | None:
        value = (self.pgsgrove_base_url or "").strip().rstrip("/")
        return value or None

    @property
    def active_pgsgrove_model(self) -> str:
        return self.pgsgrove_model or "glm-5.3-flash"

    @property
    def pgsgrove_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.pgsgrove_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_pgsgrove_model]
        if self.active_pgsgrove_model and self.active_pgsgrove_model not in models:
            models.insert(0, self.active_pgsgrove_model)
        return list(dict.fromkeys(models))

    def resolve_pgsgrove_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_pgsgrove_model
        if "*" not in self.pgsgrove_allowed_models and model not in self.pgsgrove_allowed_models:
            allowed = ", ".join(self.pgsgrove_allowed_models)
            raise ValueError(f"PGSGrove model is not in PGSGROVE_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def seekai_configured(self) -> bool:
        return bool(
            self.seekai_api_key
            and self.seekai_api_key.get_secret_value()
            and self.active_seekai_base_url
        )

    @property
    def active_seekai_key(self) -> SecretStr | None:
        if self.seekai_api_key and self.seekai_api_key.get_secret_value():
            return self.seekai_api_key
        return None

    @property
    def active_seekai_base_url(self) -> str | None:
        value = (self.seekai_base_url or "").strip().rstrip("/")
        return value or None

    @property
    def active_seekai_model(self) -> str:
        return self.seekai_model or "glm-5.3-flash"

    @property
    def seekai_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.seekai_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_seekai_model]
        if self.active_seekai_model and self.active_seekai_model not in models:
            models.insert(0, self.active_seekai_model)
        return list(dict.fromkeys(models))

    def resolve_seekai_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_seekai_model
        if "*" not in self.seekai_allowed_models and model not in self.seekai_allowed_models:
            allowed = ", ".join(self.seekai_allowed_models)
            raise ValueError(f"SeekAI model is not in SEEKAI_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def tokentable_configured(self) -> bool:
        return bool(
            self.tokentable_api_key
            and self.tokentable_api_key.get_secret_value()
            and self.active_tokentable_base_url
        )

    @property
    def active_tokentable_key(self) -> SecretStr | None:
        if self.tokentable_api_key and self.tokentable_api_key.get_secret_value():
            return self.tokentable_api_key
        return None

    @property
    def active_tokentable_base_url(self) -> str | None:
        value = (self.tokentable_base_url or "").strip().rstrip("/")
        return value or None

    @property
    def active_tokentable_model(self) -> str:
        return self.tokentable_model or "auto"

    @property
    def tokentable_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.tokentable_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_tokentable_model]
        if self.active_tokentable_model and self.active_tokentable_model not in models:
            models.insert(0, self.active_tokentable_model)
        return list(dict.fromkeys(models))

    def resolve_tokentable_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_tokentable_model
        if (
            "*" not in self.tokentable_allowed_models
            and model not in self.tokentable_allowed_models
        ):
            allowed = ", ".join(self.tokentable_allowed_models)
            raise ValueError(f"TokenTable model is not in TOKENTABLE_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def xkiro_has_credentials(self) -> bool:
        return bool(
            (
                (self.xkiro_api_key and self.xkiro_api_key.get_secret_value())
                or (self.xkiro_api_key1 and self.xkiro_api_key1.get_secret_value())
            )
            and self.active_xkiro_base_url
        )

    @property
    def xkiro_configured(self) -> bool:
        return bool(self.xkiro_enabled and self.xkiro_has_credentials)

    @property
    def active_xkiro_key(self) -> SecretStr | None:
        if self.xkiro_api_key and self.xkiro_api_key.get_secret_value():
            return self.xkiro_api_key
        if self.xkiro_api_key1 and self.xkiro_api_key1.get_secret_value():
            return self.xkiro_api_key1
        return None

    @property
    def active_xkiro_keys(self) -> list[str]:
        keys: list[str] = []
        if self.xkiro_api_key and self.xkiro_api_key.get_secret_value():
            keys.append(self.xkiro_api_key.get_secret_value())
        if self.xkiro_api_key1 and self.xkiro_api_key1.get_secret_value():
            keys.append(self.xkiro_api_key1.get_secret_value())
        return keys

    @property
    def active_xkiro_base_url(self) -> str | None:
        value = (self.xkiro_base_url or "").strip().rstrip("/")
        return value or None

    @property
    def visible_providers(self) -> list[str]:
        return [p.strip() for p in self.visible_providers_raw.split(",") if p.strip()]

    @property
    def active_xkiro_model(self) -> str:
        retired = {
            "mistralai/mistral-large-4-0",
            "mistralai/mistral-medium-3.5",
            "openai/gpt-6-luna",
            "openai/gpt-5.6-luna",
            "gpt-6-luna",
        }
        raw = (self.xkiro_model or "").strip()
        if not raw or raw in retired:
            return "openai/gpt-6.2-sol"
        return raw

    @property
    def xkiro_allowed_models(self) -> list[str]:
        retired = {
            "mistralai/mistral-large-4-0",
            "mistralai/mistral-medium-3.5",
            "openai/gpt-6-luna",
            "openai/gpt-5.6-luna",
            "gpt-6-luna",
        }
        verified_defaults = (
            "openai/gpt-6.2-sol",
            "openai/gpt-6.1-terra",
            "openai/gpt-6-sol",
            "openai/gpt-5.6-sol",
            "openai/gpt-5.6-terra",
            "x-ai/grok-4.7",
            "x-ai/grok-4.6",
            "z-ai/glm-5.4",
            "z-ai/glm-5.3-flash",
            "nvidia/nemotron-3.5-super-vl",
            "nvidia/nemotron-3-ultra",
            "cohere/command-a-plus",
            "cohere/north-mini-code",
            "cohere/command-a-reasoning",
            "cohere/command-a",
        )
        configured = [
            m.strip()
            for m in self.xkiro_allowed_models_raw.split(",")
            if m.strip() and m.strip() not in retired
        ]
        models = list(configured)
        for verified in verified_defaults:
            if verified not in models:
                models.append(verified)
        if self.active_xkiro_model and self.active_xkiro_model not in models:
            models.insert(0, self.active_xkiro_model)
        if "*" not in models:
            models.append("*")
        return list(dict.fromkeys(models))

    @property
    def active_browser_use_base_url(self) -> str:
        raw = (self.browser_use_base_url or "").strip().rstrip("/")
        lowered = raw.lower()
        if not raw or "browserbase.com" in lowered or "cloud.browser-use.com" in lowered:
            return "https://api.browser-use.com/api/v4"
        if lowered.endswith("/api/v2"):
            return f"{raw[:-7]}/api/v4"
        if "api.browser-use.com" in lowered and not lowered.endswith("/api/v4"):
            return "https://api.browser-use.com/api/v4"
        return raw

    def resolve_xkiro_model(self, requested: str | None = None) -> str:
        from .routing_policy import is_denylisted_model, is_xkiro_blocked_model

        req = (requested or "").strip()
        if not req:
            req = self.active_xkiro_model
        if is_xkiro_blocked_model(req):
            raise ValueError(
                f"XKiro model '{req}' is blocked: anthropic/* models are prohibited on xKiro."
            )
        if is_denylisted_model(req):
            raise ValueError(f"XKiro model '{req}' matches backend denylist.")
        if "*" not in self.xkiro_allowed_models and req not in self.xkiro_allowed_models:
            allowed = ", ".join(self.xkiro_allowed_models)
            raise ValueError(f"XKiro model '{req}' is not in XKIRO_ALLOWED_MODELS: {allowed}")
        return req

    @property
    def anthropic_direct_configured(self) -> bool:
        return bool(
            self.anthropic_direct_enabled
            and self.anthropic_direct_api_key
            and self.anthropic_direct_api_key.get_secret_value()
        )

    @property
    def fal_configured(self) -> bool:
        """True only when a fal.ai key is present — the video provider's gate."""
        return bool(self.fal_api_key and self.fal_api_key.get_secret_value())

    @property
    def hf_configured(self) -> bool:
        """True only when a free HF token is present — the $0 video gate."""
        return bool(self.hf_api_key and self.hf_api_key.get_secret_value())

    @property
    def enabled_providers(self) -> list[str]:
        raw = (self.enabled_providers_raw or "openai-responses").strip()
        items = [p.strip().lower() for p in raw.split(",") if p.strip()]
        return items or ["openai-responses"]

    def is_provider_enabled(self, provider_id: str | None) -> bool:
        pid = (provider_id or "").strip().lower()
        if not pid:
            return False
        if pid in {"local", "mock"}:
            return True
        if pid == "refuseless" or "refuseless" in pid:
            return False
        # "real" is the router's mode name for the Gemini brain (see
        # HINAA_PROVIDER_MODE), while the provider/badge row is "gemini".
        # Enabling one must enable the other or the same brain is reported as
        # both active and disabled depending on which name the caller used.
        if pid == "real":
            pid = "gemini"
        enabled = set(self.enabled_providers)
        return "*" in enabled or pid in enabled

    @property
    def approved_fallback_models(self) -> list[str]:
        return [
            m.strip() for m in (self.approved_fallback_models_raw or "").split(",") if m.strip()
        ]

    @model_validator(mode="after")
    def validate_model_and_provider_lockdown(self) -> Settings:
        from .routing_policy import validate_boot_routing_policy

        validate_boot_routing_policy(self)
        return self

    @property
    def refuseless_configured(self) -> bool:
        # Stage 1A Lockdown: refuseless is permanently disabled and excluded from routing.
        return False

    @property
    def active_refuseless_key(self) -> SecretStr | None:
        return None

    @property
    def active_refuseless_base_url(self) -> str | None:
        return None

    @property
    def active_refuseless_model(self) -> str:
        return ""

    @property
    def refuseless_allowed_models(self) -> list[str]:
        return []

    def resolve_refuseless_model(self, requested: str | None = None) -> str:
        raise ValueError(
            "Refuseless provider and abliterated/free models are blocked by routing policy."
        )

    def resolve_primary_brain(self) -> tuple[str | None, str]:
        """Which brain Hina should actually run on, and why.

        Returns (provider_mode, reason). Under Stage 1A lockdown, primary is
        locked to direct ``openai-responses`` (``gpt-6.2-sol``) with no
        unapproved fallback.
        """
        from .routing_policy import PRIMARY_SOL_MODEL, PRIMARY_SOL_PROVIDER

        requested = (self.primary_provider or self.primary_brain or "").strip().lower()
        if not requested:
            return None, ""
        keyed = {
            "claude": self.claude_configured and self.is_provider_enabled("claude"),
            "gemini": self.gemini_configured and self.is_provider_enabled("gemini"),
            "openai": self.openai_configured,
            "openai-responses": self.openai_configured,
            "qwen": self.qwen_configured and self.is_provider_enabled("qwen"),
            "coarena": self.coarena_configured and self.is_provider_enabled("coarena"),
            "toptools": self.toptools_configured and self.is_provider_enabled("toptools"),
            "tokenrouter": self.tokenrouter_configured and self.is_provider_enabled("tokenrouter"),
            "adaptionlabs": self.adaptionlabs_configured and self.is_provider_enabled("adaptionlabs"),
            "databricks": self.databricks_configured and self.is_provider_enabled("databricks"),
            "cavoti": self.cavoti_configured and self.is_provider_enabled("cavoti"),
            "explabs": self.explabs_configured and self.is_provider_enabled("experiential"),
            "xkiro": bool(self.xkiro_configured) and self.is_provider_enabled("xkiro"),
        }
        if requested == "refuseless" or "refuseless" in requested:
            return PRIMARY_SOL_PROVIDER, (
                f"Refuseless is blocked; locked to {PRIMARY_SOL_PROVIDER} ({PRIMARY_SOL_MODEL})."
            )
        if requested not in keyed:
            return None, (
                f"HINAA_PRIMARY_BRAIN={requested!r} is disabled/unapproved; "
                f"locked to {PRIMARY_SOL_PROVIDER} ({PRIMARY_SOL_MODEL})."
            )
        if keyed[requested]:
            return requested, f"Primary brain {requested} selected; key configured and enabled."
        return None, (
            f"Primary brain {requested} was requested but is disabled or lacks a key; "
            "no unapproved fallback is permitted."
        )

    @property
    def cavoti_configured(self) -> bool:
        return bool(
            self.cavoti_api_key
            and self.cavoti_api_key.get_secret_value()
            and self.active_cavoti_base_url
        )

    @property
    def active_cavoti_key(self) -> SecretStr | None:
        if self.cavoti_api_key and self.cavoti_api_key.get_secret_value():
            return self.cavoti_api_key
        return None

    @property
    def active_cavoti_base_url(self) -> str | None:
        value = (self.cavoti_base_url or "").strip().rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or None

    @property
    def active_cavoti_model(self) -> str:
        return self.cavoti_model or "claude-fable-5"

    @property
    def cavoti_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.cavoti_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_cavoti_model]
        if self.active_cavoti_model and self.active_cavoti_model not in models:
            models.insert(0, self.active_cavoti_model)
        return list(dict.fromkeys(models))

    def resolve_cavoti_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_cavoti_model
        if "*" not in self.cavoti_allowed_models and model not in self.cavoti_allowed_models:
            allowed = ", ".join(self.cavoti_allowed_models)
            raise ValueError(f"Cavoti model is not in CAVOTI_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def apmix_configured(self) -> bool:
        return bool(
            self.apmix_api_key
            and self.apmix_api_key.get_secret_value()
            and self.active_apmix_base_url
        )

    @property
    def active_apmix_key(self) -> SecretStr | None:
        if self.apmix_api_key and self.apmix_api_key.get_secret_value():
            return self.apmix_api_key
        return None

    @property
    def active_apmix_base_url(self) -> str | None:
        value = (self.apmix_base_url or "").strip().rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or None

    @property
    def active_apmix_model(self) -> str:
        return self.apmix_model or "claude-sonnet-4-6-free"

    @property
    def apmix_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.apmix_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_apmix_model]
        if self.active_apmix_model and self.active_apmix_model not in models:
            models.insert(0, self.active_apmix_model)
        return list(dict.fromkeys(models))

    def resolve_apmix_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_apmix_model
        if "*" not in self.apmix_allowed_models and model not in self.apmix_allowed_models:
            allowed = ", ".join(self.apmix_allowed_models)
            raise ValueError(f"APMIX model is not in APMIX_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def oxion_configured(self) -> bool:
        return bool(
            self.oxion_api_key
            and self.oxion_api_key.get_secret_value()
            and self.active_oxion_base_url
        )

    @property
    def active_oxion_key(self) -> SecretStr | None:
        if self.oxion_api_key and self.oxion_api_key.get_secret_value():
            return self.oxion_api_key
        return None

    @property
    def active_oxion_base_url(self) -> str | None:
        value = (self.oxion_base_url or "").strip().rstrip("/")
        if value.endswith("/dashboard"):
            value = value[: -len("/dashboard")].rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or None

    @property
    def active_oxion_model(self) -> str:
        return self.oxion_model or "claude-fable-5.1"

    @property
    def oxion_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.oxion_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_oxion_model]
        if self.active_oxion_model and self.active_oxion_model not in models:
            models.insert(0, self.active_oxion_model)
        return list(dict.fromkeys(models))

    def resolve_oxion_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_oxion_model
        if "*" not in self.oxion_allowed_models and model not in self.oxion_allowed_models:
            allowed = ", ".join(self.oxion_allowed_models)
            raise ValueError(f"Oxion model is not in OXION_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def respan_configured(self) -> bool:
        return bool(
            self.respan_api_key
            and self.respan_api_key.get_secret_value()
            and self.active_respan_base_url
        )

    @property
    def active_respan_key(self) -> SecretStr | None:
        if self.respan_api_key and self.respan_api_key.get_secret_value():
            return self.respan_api_key
        return None

    @property
    def active_respan_base_url(self) -> str | None:
        value = (self.respan_base_url or "").strip().rstrip("/")
        if value.endswith("/dashboard"):
            value = value[: -len("/dashboard")].rstrip("/")
        if value and not value.endswith("/api") and not value.endswith("/v1"):
            value = f"{value}/api"
        return value or None

    @property
    def active_respan_model(self) -> str:
        return self.respan_model or "gpt-4o-mini"

    @property
    def respan_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.respan_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_respan_model]
        if self.active_respan_model and self.active_respan_model not in models:
            models.insert(0, self.active_respan_model)
        return list(dict.fromkeys(models))

    def resolve_respan_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_respan_model
        if "*" not in self.respan_allowed_models and model not in self.respan_allowed_models:
            allowed = ", ".join(self.respan_allowed_models)
            raise ValueError(f"Respan model is not in RESPAN_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def coarena_configured(self) -> bool:
        return bool(
            self.coarena_api_key
            and self.coarena_api_key.get_secret_value()
            and self.active_coarena_base_url
        )

    @property
    def active_coarena_key(self) -> SecretStr | None:
        if self.coarena_api_key and self.coarena_api_key.get_secret_value():
            return self.coarena_api_key
        return None

    @property
    def active_coarena_base_url(self) -> str | None:
        value = (self.coarena_base_url or "").strip().rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or "https://coarena.ai/api/v1"

    @property
    def active_coarena_model(self) -> str:
        return self.coarena_model or "deepseek-v4-1-flash-1017"

    @property
    def coarena_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.coarena_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_coarena_model]
        if self.active_coarena_model and self.active_coarena_model not in models:
            models.insert(0, self.active_coarena_model)
        return list(dict.fromkeys(models))

    def resolve_coarena_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_coarena_model
        if "*" not in self.coarena_allowed_models and model not in self.coarena_allowed_models:
            allowed = ", ".join(self.coarena_allowed_models)
            raise ValueError(f"Coarena model is not in COARENA_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def toptools_configured(self) -> bool:
        return bool(
            self.toptools_api_key
            and self.toptools_api_key.get_secret_value()
            and self.active_toptools_base_url
        )

    @property
    def active_toptools_key(self) -> SecretStr | None:
        if self.toptools_api_key and self.toptools_api_key.get_secret_value():
            return self.toptools_api_key
        return None

    @property
    def active_toptools_base_url(self) -> str | None:
        value = (self.toptools_base_url or "").strip().rstrip("/")
        return value or "https://top-tools-ai.com/api/v1"

    @property
    def active_toptools_model(self) -> str:
        return self.toptools_model or "Top-Tools-Ai-Pro"

    @property
    def toptools_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.toptools_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_toptools_model]
        if self.active_toptools_model and self.active_toptools_model not in models:
            models.insert(0, self.active_toptools_model)
        return models

    def resolve_toptools_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_toptools_model
        if "*" not in self.toptools_allowed_models and model not in self.toptools_allowed_models:
            allowed = ", ".join(self.toptools_allowed_models)
            raise ValueError(f"Top-Tools AI model is not in TOPTOOLS_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def tokenrouter_configured(self) -> bool:
        return bool(
            self.tokenrouter_api_key
            and self.tokenrouter_api_key.get_secret_value()
            and self.active_tokenrouter_base_url
        )

    @property
    def active_tokenrouter_key(self) -> SecretStr | None:
        if self.tokenrouter_api_key and self.tokenrouter_api_key.get_secret_value():
            return self.tokenrouter_api_key
        return None

    @property
    def active_tokenrouter_base_url(self) -> str | None:
        value = (self.tokenrouter_base_url or "").strip().rstrip("/")
        return value or "https://api.tokenrouter.com/v1"

    @property
    def active_tokenrouter_model(self) -> str:
        return self.tokenrouter_model or "deepseek/deepseek-chat"

    @property
    def tokenrouter_allowed_models(self) -> list[str]:
        configured = [
            m.strip() for m in self.tokenrouter_allowed_models_raw.split(",") if m.strip()
        ]
        models = configured or [self.active_tokenrouter_model]
        if self.active_tokenrouter_model and self.active_tokenrouter_model not in models:
            models.insert(0, self.active_tokenrouter_model)
        return list(dict.fromkeys(models))

    def resolve_tokenrouter_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_tokenrouter_model
        if (
            "*" not in self.tokenrouter_allowed_models
            and model not in self.tokenrouter_allowed_models
        ):
            allowed = ", ".join(self.tokenrouter_allowed_models)
            raise ValueError(f"TokenRouter model is not in TOKENROUTER_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def adaptionlabs_configured(self) -> bool:
        return bool(
            self.adaptionlabs_api_key
            and self.adaptionlabs_api_key.get_secret_value()
            and self.active_adaptionlabs_base_url
        )

    @property
    def active_adaptionlabs_key(self) -> SecretStr | None:
        if self.adaptionlabs_api_key and self.adaptionlabs_api_key.get_secret_value():
            return self.adaptionlabs_api_key
        return None

    @property
    def active_adaptionlabs_base_url(self) -> str | None:
        value = (self.adaptionlabs_base_url or "").strip().rstrip("/")
        return value or "https://api.prod.adaptionlabs.ai/api/v1"

    @property
    def active_adaptionlabs_model(self) -> str:
        return self.adaptionlabs_model or "deepseek-v4.1-flash-1017"

    @property
    def adaptionlabs_allowed_models(self) -> list[str]:
        configured = [
            m.strip() for m in self.adaptionlabs_allowed_models_raw.split(",") if m.strip()
        ]
        models = configured or [self.active_adaptionlabs_model]
        if self.active_adaptionlabs_model and self.active_adaptionlabs_model not in models:
            models.insert(0, self.active_adaptionlabs_model)
        return list(dict.fromkeys(models))

    def resolve_adaptionlabs_model(self, requested: str | None = None) -> str:
        raw = (requested or "").strip()
        if raw.lower().startswith("adaptionlabs/"):
            raw = raw.split("/", 1)[1].strip()
        model = raw or self.active_adaptionlabs_model
        if (
            "*" not in self.adaptionlabs_allowed_models
            and model not in self.adaptionlabs_allowed_models
        ):
            allowed = ", ".join(self.adaptionlabs_allowed_models)
            raise ValueError(f"Adaption Labs model is not in ADAPTIONLABS_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def databricks_configured(self) -> bool:
        return bool(
            self.databricks_api_key
            and self.databricks_api_key.get_secret_value()
            and self.active_databricks_base_url
        )

    @property
    def databricks_token_present(self) -> bool:
        return bool(
            self.databricks_api_key
            and self.databricks_api_key.get_secret_value()
        )

    @property
    def active_databricks_key(self) -> SecretStr | None:
        if self.databricks_api_key and self.databricks_api_key.get_secret_value():
            return self.databricks_api_key
        return None

    @property
    def active_databricks_base_url(self) -> str | None:
        raw = (self.databricks_base_url or "").strip().rstrip("/")
        if not raw:
            return None
        if raw.endswith("/serving-endpoints") or "/ai-gateway" in raw or raw.endswith("/v1"):
            return raw
        return f"{raw}/serving-endpoints"

    @property
    def active_databricks_model(self) -> str:
        return self.databricks_model or "databricks-gpt-oss-120b"

    @property
    def databricks_allowed_models(self) -> list[str]:
        configured = [
            m.strip() for m in self.databricks_allowed_models_raw.split(",") if m.strip()
        ]
        models = configured or [self.active_databricks_model]
        if self.active_databricks_model and self.active_databricks_model not in models:
            models.insert(0, self.active_databricks_model)
        return list(dict.fromkeys(models))

    def resolve_databricks_model(self, requested: str | None = None) -> str:
        raw = (requested or "").strip()
        if raw.lower().startswith("databricks/"):
            raw = raw.split("/", 1)[1].strip()
        model = raw or self.active_databricks_model
        if (
            "*" not in self.databricks_allowed_models
            and model not in self.databricks_allowed_models
        ):
            allowed = ", ".join(self.databricks_allowed_models)
            raise ValueError(f"Databricks model is not in DATABRICKS_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def bypassed_configured(self) -> bool:
        return bool(
            self.allow_manual_uncensored_models
            and self.bypassed_api_key
            and self.bypassed_api_key.get_secret_value()
            and (self.bypassed_base_url or "").strip()
        )

    @property
    def active_bypassed_base_url(self) -> str:
        return (self.bypassed_base_url or "https://api.bypassed.sh/v1").strip().rstrip("/")

    @property
    def bypassed_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.bypassed_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.bypassed_model]
        if self.bypassed_model and self.bypassed_model not in models:
            models.insert(0, self.bypassed_model)
        return list(dict.fromkeys(models))

    def resolve_bypassed_model(self, requested: str | None = None) -> str:
        if not self.allow_manual_uncensored_models:
            raise ValueError("Manual uncensored provider slot is disabled (set HINAA_ALLOW_MANUAL_UNCENSORED_MODELS=true).")
        raw = (requested or "").strip()
        if raw.lower().startswith("bypassed/"):
            raw = raw.split("/", 1)[1].strip()
        model = raw or self.bypassed_model
        if "*" not in self.bypassed_allowed_models and model not in self.bypassed_allowed_models:
            allowed = ", ".join(self.bypassed_allowed_models)
            raise ValueError(f"Model '{model}' is not in BYPASSED_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def cantrust_configured(self) -> bool:
        return bool(
            self.cantrust_api_key
            and self.cantrust_api_key.get_secret_value()
            and self.active_cantrust_base_url
        )

    @property
    def active_cantrust_key(self) -> SecretStr | None:
        if self.cantrust_api_key and self.cantrust_api_key.get_secret_value():
            return self.cantrust_api_key
        return None

    @property
    def active_cantrust_base_url(self) -> str | None:
        value = (self.cantrust_base_url or "").strip().rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or "https://api.cantrustai.xyz/v1"

    @property
    def active_cantrust_model(self) -> str:
        return self.cantrust_model or "deepseek/deepseek-v4.1-flash"

    @property
    def cantrust_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.cantrust_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_cantrust_model]
        if self.active_cantrust_model and self.active_cantrust_model not in models:
            models.insert(0, self.active_cantrust_model)
        return list(dict.fromkeys(models))

    def resolve_cantrust_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_cantrust_model
        if "*" not in self.cantrust_allowed_models and model not in self.cantrust_allowed_models:
            allowed = ", ".join(self.cantrust_allowed_models)
            raise ValueError(f"CanTrustAI model is not in CANTRUST_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def active_mlai_code_key(self) -> SecretStr | None:
        if self.mlai_code_api_key and self.mlai_code_api_key.get_secret_value().strip():
            return self.mlai_code_api_key
        return None

    @property
    def active_mlai_code_base_url(self) -> str:
        return (self.mlai_code_base_url or "https://code.ml.ai").strip().rstrip(
            "/"
        ) or "https://code.ml.ai"

    @property
    def mlai_code_configured(self) -> bool:
        return self.active_mlai_code_key is not None and bool(self.active_mlai_code_base_url)

    @property
    def articul8_configured(self) -> bool:
        return bool(
            self.articul8_api_key
            and self.articul8_api_key.get_secret_value()
            and self.active_articul8_base_url
        )

    @property
    def active_articul8_key(self) -> SecretStr | None:
        if self.articul8_api_key and self.articul8_api_key.get_secret_value():
            return self.articul8_api_key
        return None

    @property
    def active_articul8_base_url(self) -> str | None:
        value = (self.articul8_base_url or "").strip().rstrip("/")
        # The account dashboard is not an OpenAI-compatible inference API.
        if not value or urlparse(value).hostname in {
            "app.articul8.ai",
            "api.articul8.ai",
            "articul8.ai",
            "www.articul8.ai",
        }:
            return "https://api.articul8.ai/bivia"
        return value

    @property
    def active_articul8_model(self) -> str:
        return self.articul8_model or "bivia-1.0"

    @property
    def articul8_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.articul8_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_articul8_model]
        if self.active_articul8_model and self.active_articul8_model not in models:
            models.insert(0, self.active_articul8_model)
        return list(dict.fromkeys(models))

    def resolve_articul8_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_articul8_model
        if "*" not in self.articul8_allowed_models and model not in self.articul8_allowed_models:
            allowed = ", ".join(self.articul8_allowed_models)
            raise ValueError(f"Articul8 model is not in ARTICUL8_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def explabs_configured(self) -> bool:
        return bool(
            self.explabs_api_key
            and self.explabs_api_key.get_secret_value().strip()
            and self.active_explabs_base_url
        )

    @property
    def active_explabs_key(self) -> SecretStr | None:
        if self.explabs_api_key and self.explabs_api_key.get_secret_value().strip():
            return self.explabs_api_key
        return None

    @property
    def active_explabs_base_url(self) -> str:
        value = (self.explabs_base_url or "").strip().rstrip("/")
        if value and not value.endswith("/v1"):
            value = f"{value}/v1"
        return value or "https://api.experientiallabs.ai/v1"

    @property
    def active_explabs_model(self) -> str:
        return self.explabs_model or "claude-opus-5.5"

    @property
    def explabs_allowed_models(self) -> list[str]:
        configured = [m.strip() for m in self.explabs_allowed_models_raw.split(",") if m.strip()]
        models = configured or [self.active_explabs_model]
        if self.active_explabs_model and self.active_explabs_model not in models:
            models.insert(0, self.active_explabs_model)
        return list(dict.fromkeys(models))

    def resolve_explabs_model(self, requested: str | None = None) -> str:
        model = (requested or "").strip() or self.active_explabs_model
        if "*" not in self.explabs_allowed_models and model not in self.explabs_allowed_models:
            allowed = ", ".join(self.explabs_allowed_models)
            raise ValueError(f"Experiential model is not in EXPLABS_ALLOWED_MODELS: {allowed}")
        return model

    @property
    def browserbase_configured(self) -> bool:
        return bool(
            self.browserbase_api_key and self.browserbase_api_key.get_secret_value().strip()
        )

    @property
    def bright_data_configured(self) -> bool:
        ws = self.bright_data_browser_ws and self.bright_data_browser_ws.get_secret_value().strip()
        api = self.bright_data_api_key and self.bright_data_api_key.get_secret_value().strip()
        return bool(ws or api)

    @property
    def capsolver_configured(self) -> bool:
        return bool(self.capsolver_api_key and self.capsolver_api_key.get_secret_value().strip())

    @property
    def ez_captcha_configured(self) -> bool:
        return bool(self.ez_captcha_api_key and self.ez_captcha_api_key.get_secret_value().strip())

    @property
    def stabilityai_configured(self) -> bool:
        return bool(
            self.stabilityai_api_key and self.stabilityai_api_key.get_secret_value().strip()
        )

    @property
    def browser_use_configured(self) -> bool:
        return bool(
            self.browser_use_api_key and self.browser_use_api_key.get_secret_value().strip()
        )

    @property
    def customgpt_configured(self) -> bool:
        return bool(self.customgpt_api_key and self.customgpt_api_key.get_secret_value().strip())

    @property
    def beautiful_ai_configured(self) -> bool:
        return bool(
            self.beautiful_ai_api_key and self.beautiful_ai_api_key.get_secret_value().strip()
        )

    @property
    def active_omniroute_key(self) -> str:
        if self.omniroute_api_key and self.omniroute_api_key.get_secret_value().strip():
            return self.omniroute_api_key.get_secret_value().strip()
        return ""

    @property
    def active_openai_key_label(self) -> Literal["primary", "codex", "none"]:
        if self.active_openai_key is None:
            return "none"
        return "primary"

    @property
    def local_stt_configured(self) -> bool:
        return bool(self.local_stt_command and self.local_stt_command.strip())

    @property
    def local_tts_configured(self) -> bool:
        return bool(self.local_tts_command and self.local_tts_command.strip())

    @property
    def has_voice_provider(self) -> bool:
        return (
            self.deepgram_configured
            or self.elevenlabs_configured
            or (
                bool(self.azure_speech_key and self.azure_speech_key.get_secret_value())
                and bool(self.azure_speech_region)
            )
        )

    def missing_real_configuration(self) -> list[str]:
        missing: list[str] = []
        if not self.has_voice_provider:
            missing.append("ELEVENLABS_API_KEY (or AZURE_SPEECH_KEY + AZURE_SPEECH_REGION)")
        if not self.gemini_api_key or not self.gemini_api_key.get_secret_value():
            missing.append("GEMINI_API_KEY")
        return missing

    def missing_openai_voice_configuration(self) -> list[str]:
        missing: list[str] = []
        if not self.has_voice_provider:
            missing.append("ELEVENLABS_API_KEY (or AZURE_SPEECH_KEY + AZURE_SPEECH_REGION)")
        if self.active_openai_key is None:
            missing.append("OPENAI_API_KEY")
        return missing

    def missing_custom_voice_configuration(self) -> list[str]:
        missing: list[str] = []
        if not self.has_voice_provider:
            missing.append("ELEVENLABS_API_KEY (or AZURE_SPEECH_KEY + AZURE_SPEECH_REGION)")
        if not self.openai_codex_api_key or not self.openai_codex_api_key.get_secret_value():
            missing.append("OPENAI_CODEX_API_KEY")
        if not self.active_custom_base_url:
            missing.append("OPENAI_CODEX_BASE_URL")
        return missing

    def missing_agent_router_voice_configuration(self) -> list[str]:
        missing: list[str] = []
        if not self.has_voice_provider:
            missing.append("ELEVENLABS_API_KEY (or AZURE_SPEECH_KEY + AZURE_SPEECH_REGION)")
        if not self.agent_router_api_key or not self.agent_router_api_key.get_secret_value():
            missing.append("AGENT_ROUTER_API_KEY")
        return missing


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
            "HINAA_LLM_MAX_OUTPUT_TOKENS above 32,768 — most models cap lower; the provider will "
                "reject the value"
        )
    if (
        settings.llm_max_continuations >= 6
        and settings.llm_max_output_tokens >= 32_768
        and settings.llm_timeout_seconds < 300
    ):
        warnings.append(
            "continuations>=6 with 32k tokens and <300s timeout will truncate long documents on "
                "timeout"
        )
    if settings.llm_stream_char_budget > 400_000:
        warnings.append(
            "HINAA_LLM_STREAM_CHAR_BUDGET above 400k chars — turn payloads may exceed client limits"
        )
    return warnings
