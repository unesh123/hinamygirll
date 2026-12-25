from __future__ import annotations

import logging
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field
from .config import Settings

logger = logging.getLogger("hinaa.capabilities")


class ModelCapabilityRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    display_name: str
    provider: str
    kind: Literal["brain", "image", "voice", "research"]
    input_modalities: list[str] = Field(default_factory=list)
    output_modalities: list[str] = Field(default_factory=list)
    vision: bool = False
    document: bool = False
    image_generation: bool = False
    live: bool = False
    availability: Literal["healthy", "degraded", "unavailable"] = "healthy"
    description: str = ""
    availability_reason: str = ""


class CapabilitiesRegistry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    capabilities_version: str = "2026.1"
    models: list[ModelCapabilityRecord] = Field(default_factory=list)
    default_brain: str = "gemini-3.5-flash"
    default_image: str = "gemini-3.1-flash-image"
    default_voice: str = "gemini-live"
    # Why the default brain is what it is — an explicit HINAA_PRIMARY_BRAIN
    # that fell back to the pinned Qwen gateway must be visible, not silent.
    primary_brain_reason: str = ""


def video_provider_status(settings: Settings) -> str:
    """The one-line truth about video generation for the prompt layer.

    Video is made BY CODE by default: the model writes a timeline or
    HTML animation and ffmpeg (+ Playwright when needed) renders a real
    MP4 locally — no key, no credits. Generative providers (fal.ai /
    Hugging Face) are only for footage code cannot make, and are named
    only when configured.
    """
    import shutil

    code = (
        "code rendering via ffmpeg (timeline + Playwright HTML animation, no key or credits needed)"
        if shutil.which("ffmpeg")
        else None
    )
    if settings.fal_configured:
        return (
            f"configured (fal.ai, endpoint {settings.fal_video_endpoint}); "
            f"code-first: {code}"
            if code
            else "configured (fal.ai)"
        )
    if settings.hf_configured:
        return (
            f"configured (Hugging Face Inference Providers, free token, "
            f"model {settings.hf_video_model}); code-first: {code}"
            if code
            else "configured (Hugging Face Inference Providers, free token)"
        )
    if code:
        return f"configured ({code})"
    return (
        "not configured — video generation is unavailable "
        "(install ffmpeg for code rendering, or set HF_TOKEN / FAL_KEY for generative video)"
    )


def build_capability_registry(settings: Settings) -> CapabilitiesRegistry:
    has_gemini = bool(settings.gemini_api_key and settings.gemini_api_key.get_secret_value())
    has_claude = bool(settings.claude_api_key and settings.claude_api_key.get_secret_value())
    has_openai = bool(settings.openai_api_key and settings.openai_api_key.get_secret_value())
    has_qwen = bool(settings.qwen_api_key and settings.qwen_api_key.get_secret_value())
    has_cx = settings.cx_gateway_configured
    has_agent_router = settings.agent_router_configured
    has_codecraft = settings.codecraft_configured
    has_explabs = settings.explabs_configured
    has_toptools = settings.toptools_configured
    has_tokenrouter = settings.tokenrouter_configured

    models: list[ModelCapabilityRecord] = [
        ModelCapabilityRecord(
            id="Top-Tools-Ai-Pro",
            display_name="Top-Tools AI Pro (1M)",
            provider="toptools",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_toptools else "unavailable",
            description="Top-Tools AI unified Pro brain (1M context window, vision, and tool calling).",
        ),
        ModelCapabilityRecord(
            id="Top-Tools-Ai-Basic",
            display_name="Top-Tools AI Basic (512K)",
            provider="toptools",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_toptools else "unavailable",
            description="Top-Tools AI Basic tier (512K context window).",
        ),
        ModelCapabilityRecord(
            id="Top-Tools-Ai-Max",
            display_name="Top-Tools AI Max (1M)",
            provider="toptools",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_toptools else "unavailable",
            description="Top-Tools AI Max tier (requires Max plan entitlement).",
        ),
        ModelCapabilityRecord(
            id="deepseek/deepseek-chat",
            display_name="TokenRouter · DeepSeek Chat",
            provider="tokenrouter",
            kind="brain",
            input_modalities=["text", "document"],
            output_modalities=["text"],
            vision=False,
            document=True,
            availability="healthy" if has_tokenrouter else "unavailable",
            description="TokenRouter DeepSeek Chat unified endpoint (text and document workflows).",
        ),
        ModelCapabilityRecord(
            id="deepseek/deepseek-reasoner",
            display_name="TokenRouter · DeepSeek Reasoner",
            provider="tokenrouter",
            kind="brain",
            input_modalities=["text", "document"],
            output_modalities=["text"],
            vision=False,
            document=True,
            availability="healthy" if has_tokenrouter else "unavailable",
            description="TokenRouter DeepSeek Reasoner (R1) unified endpoint.",
        ),
        # Brain Models
        ModelCapabilityRecord(
            id="gemini-3.5-flash",
            display_name="Gemini 3.5 Flash",
            provider="gemini",
            kind="brain",
            input_modalities=["text", "image", "document", "audio", "video"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_gemini else "unavailable",
            description="Configured multimodal reasoning model; live reachability is checked when invoked.",
        ),
        ModelCapabilityRecord(
            id="gemini-3.8-flash",
            display_name="Gemini 3.8 Flash",
            provider="gemini",
            kind="brain",
            input_modalities=["text", "image", "document", "audio"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_gemini else "unavailable",
            description="Configured multimodal reasoning model with vision and document input.",
        ),
        ModelCapabilityRecord(
            id="gemini-2.5-flash",
            display_name="Gemini 2.5 Flash",
            provider="gemini",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_gemini else "unavailable",
            description="Multimodal fallback model for text, image, and document tasks.",
        ),
        ModelCapabilityRecord(
            id="claude-3-7-sonnet-20250219",
            display_name="Claude 3.7 Sonnet",
            provider="claude",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_claude else "unavailable",
            description="Claude reasoning model with visual and document comprehension.",
        ),
        ModelCapabilityRecord(
            id="claude-3-5-haiku-20241022",
            display_name="Claude 3.5 Haiku",
            provider="claude",
            kind="brain",
            input_modalities=["text", "image"],
            output_modalities=["text"],
            vision=True,
            availability="healthy" if has_claude else "unavailable",
            description="Compact Claude model for responsive conversational turns.",
        ),
        ModelCapabilityRecord(
            id="claude-opus-5.5",
            display_name="Claude Opus 5.5 (Experiential)",
            provider="experiential",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_explabs else "unavailable",
            description="Claude Opus 5.5 frontier model routed via Experiential Labs AI Gateway.",
        ),
        ModelCapabilityRecord(
            id="qwen-max",
            display_name="Qwen Max",

            provider="qwen",
            kind="brain",
            input_modalities=["text"],
            output_modalities=["text"],
            availability="healthy" if has_qwen else "unavailable",
            description="Multilingual text synthesis model.",
        ),
        ModelCapabilityRecord(
            id=settings.cx_gateway_model,
            display_name="CX Gateway Brain",
            provider="cx-gateway",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_cx else "unavailable",
            description="OpenAI-compatible gateway model with server-side routing.",
        ),
        ModelCapabilityRecord(
            id=settings.active_agent_router_model,
            display_name="Agent Router Brain",
            provider="agent-router",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_agent_router else "unavailable",
            description="Fallback router for multi-provider conversations.",
        ),
        ModelCapabilityRecord(
            id="claude-fable-5",
            display_name="Claude Fable 5 (CodeCraft)",
            provider="codecraft",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_codecraft else "unavailable",
            description="Frontier Claude Fable 5 model via CodeCraft with massive token budget.",
        ),
        ModelCapabilityRecord(
            id="claude-3-7-sonnet",
            display_name="Claude 3.7 Sonnet (CodeCraft)",
            provider="codecraft",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_codecraft else "unavailable",
            description="Flagship hybrid reasoning model via CodeCraft.",
        ),
        ModelCapabilityRecord(
            id=settings.active_codecraft_model,
            display_name=f"CodeCraft Brain ({settings.active_codecraft_model})",
            provider="codecraft",
            kind="brain",
            input_modalities=["text", "image", "document"],
            output_modalities=["text"],
            vision=True,
            document=True,
            availability="healthy" if has_codecraft else "unavailable",
            description="CodeCraft API endpoint with multi-million token high-level reasoning.",
        ),
        ModelCapabilityRecord(
            id="gpt-4o",
            display_name="OpenAI GPT-4o",
            provider="openai",
            kind="brain",
            input_modalities=["text", "image"],
            output_modalities=["text"],
            vision=True,
            availability="healthy" if has_openai else "unavailable",
            description="OpenAI model for structured text and vision tasks.",
        ),
        ModelCapabilityRecord(
            id="mock",
            display_name="Mock Studio Brain",
            provider="mock",
            kind="brain",
            input_modalities=["text", "image"],
            output_modalities=["text"],
            vision=True,
            availability="healthy",
            description="Deterministic local sandbox for rapid testing.",
        ),

        # Image Generation Engines
        ModelCapabilityRecord(
            id="gemini-3.1-flash-image",
            display_name="Gemini 3.1 Flash Image",
            provider="gemini",
            kind="image",
            input_modalities=["text", "image"],
            output_modalities=["image"],
            image_generation=True,
            availability="healthy" if has_gemini else "unavailable",
            description="Gemini image generation endpoint; live availability is checked when invoked.",
        ),
        ModelCapabilityRecord(
            id="gemini-3-pro-image",
            display_name="Gemini 3 Pro Image",
            provider="gemini",
            kind="image",
            input_modalities=["text", "image"],
            output_modalities=["image"],
            image_generation=True,
            availability="healthy" if has_gemini else "unavailable",
            description="Gemini image generation endpoint with reference-image input.",
        ),
        ModelCapabilityRecord(
            id="comfyui",
            display_name="Local ComfyUI SDXL",
            provider="comfyui",
            kind="image",
            input_modalities=["text", "image"],
            output_modalities=["image"],
            image_generation=True,
            availability="degraded",
            description="Local node-based diffusion pipeline; the local service must be running.",
        ),
        ModelCapabilityRecord(
            id="magnific",
            display_name="Magnific Upscale & Relight",
            provider="magnific",
            kind="image",
            input_modalities=["image"],
            output_modalities=["image"],
            image_generation=True,
            availability="healthy" if bool(settings.magnific_api_key and settings.magnific_api_key.get_secret_value()) else "unavailable",
            description="Magnific upscaling and relighting endpoint.",
        ),
        ModelCapabilityRecord(
            id=getattr(settings, "openai_image_model", None) or "openai/gpt-image-2.5",
            display_name="XKiro GPT Image 2.5 (25/day)",
            provider="xkiro",
            kind="image",
            input_modalities=["text"],
            output_modalities=["image"],
            image_generation=True,
            availability="healthy"
            if (
                getattr(settings, "xkiro_configured", False)
                or bool(getattr(settings, "openai_image_api_key", None) and settings.openai_image_api_key.get_secret_value())
            )
            else "unavailable",
            description="XKiro unified /images/generations endpoint (openai/gpt-image-2.5, 25 images/day limit).",
        ),

        # Voice & Speech Engines
        ModelCapabilityRecord(
            id="gemini-live",
            display_name="Gemini Live Voice",
            provider="gemini",
            kind="voice",
            input_modalities=["audio"],
            output_modalities=["audio"],
            live=True,
            availability="healthy" if has_gemini else "unavailable",
            description="Bidirectional Gemini voice streaming; microphone permission and provider reachability apply.",
        ),
        ModelCapabilityRecord(
            id="azure-speech",
            display_name="Azure Neural Speech",
            provider="azure",
            kind="voice",
            input_modalities=["audio"],
            output_modalities=["audio"],
            live=False,
            availability="healthy" if bool(settings.azure_speech_key and settings.azure_speech_key.get_secret_value()) else "unavailable",
            description="Azure multilingual neural TTS and STT.",
        ),
        ModelCapabilityRecord(
            id="browser-native",
            display_name="Browser Native Speech",
            provider="browser",
            kind="voice",
            input_modalities=["audio"],
            output_modalities=["audio"],
            live=False,
            availability="healthy",
            description="Browser SpeechSynthesis and Web Speech fallback; browser support and permissions apply.",
        ),
    ]

    # Keep the selector truthful when operators choose a model through
    # environment configuration. The curated records above describe common
    # models; these additions make every configured/allowed model discoverable
    # without inventing a successful live probe.
    from .routing_policy import PRIMARY_SOL_MODEL, is_denylisted_model, is_denylisted_provider

    models = [
        m
        for m in models
        if m.kind != "brain"
        or (
            not is_denylisted_provider(m.provider)
            and not is_denylisted_model(m.id)
            and (settings.is_provider_enabled(m.provider) if hasattr(settings, "is_provider_enabled") else True)
        )
    ]
    known_ids = {model.id for model in models}

    def add_brain(model_id: str, provider: str, configured: bool, *, vision: bool = False) -> None:
        model_id = model_id.strip()
        if not model_id or model_id in known_ids:
            return
        if is_denylisted_provider(provider) or is_denylisted_model(model_id):
            return
        enabled = settings.is_provider_enabled(provider) if hasattr(settings, "is_provider_enabled") else True
        if not enabled:
            return
        models.append(
            ModelCapabilityRecord(
                id=model_id,
                display_name=model_id,
                provider=provider,
                kind="brain",
                input_modalities=["text", "image", "document"] if vision else ["text"],
                output_modalities=["text"],
                vision=vision,
                document=vision,
                availability="healthy" if configured else "unavailable",
                description="Configured model entry; live provider health is checked when invoked.",
                availability_reason=("Credentials configured" if configured else "Credentials not configured"),
            )
        )
        known_ids.add(model_id)

    for model_id in settings.gemini_allowed_models:
        add_brain(model_id, "gemini", has_gemini, vision=True)
    for model_id in settings.claude_allowed_models:
        add_brain(model_id, "claude", has_claude, vision=True)
    for model_id in settings.qwen_allowed_models:
        add_brain(model_id, "qwen", has_qwen)
    for model_id in settings.openai_allowed_models:
        add_brain(model_id, "openai", has_openai, vision=True)
    for model_id in settings.custom_allowed_models:
        add_brain(model_id, "custom", settings.custom_configured, vision=True)
    for model_id in settings.agent_router_allowed_models:
        add_brain(model_id, "agent-router", has_agent_router, vision=True)
    for model_id in settings.cx_allowed_models:
        add_brain(model_id, "cx-gateway", has_cx, vision=True)
    add_brain(settings.groq_model, "groq", settings.groq_configured)
    has_xkiro = bool(settings.xkiro_configured)
    if settings.is_provider_enabled("xkiro"):
        _xkiro_maintenance_or_quota = frozenset({
            "deepseek/deepseek-v4.1-flash",
            "deepseek/deepseek-v4-flash-0731",
            "moonshotai/kimi-k3-agent",
            "moonshotai/kimi-k2.8-preview-agent",
            "stealth/big-pickle",
        })
        for model_id in getattr(settings, "xkiro_allowed_models", []):
            if model_id != "*":
                if is_denylisted_model(model_id):
                    continue
                if model_id in _xkiro_maintenance_or_quota and model_id not in known_ids:
                    models.append(
                        ModelCapabilityRecord(
                            id=model_id,
                            display_name=f"Xkiro · {model_id}",
                            provider="xkiro",
                            kind="brain",
                            input_modalities=["text", "document"],
                            output_modalities=["text"],
                            document=True,
                            availability="degraded",
                            description="Upstream XKiro maintenance/free-quota exhausted (HTTP 503).",
                        )
                    )
                    known_ids.add(model_id)
                else:
                    add_brain(model_id, "xkiro", has_xkiro)
    has_cantrust = bool(getattr(settings, "cantrust_configured", False))
    for model_id in getattr(settings, "cantrust_allowed_models", []):
        if model_id != "*":
            add_brain(model_id, "cantrustai", has_cantrust, vision=False)
    has_coarena = bool(settings.coarena_configured)
    if settings.is_provider_enabled("coarena"):
        _coarena_free = frozenset({"deepseek-v4-1-flash-1017", "gemini-3-8-flash"})
        for model_id in getattr(settings, "coarena_allowed_models", []):
            if model_id != "*":
                if is_denylisted_model(model_id):
                    continue
                if has_coarena and model_id not in _coarena_free and model_id not in known_ids:
                    models.append(
                        ModelCapabilityRecord(
                            id=model_id,
                            display_name=f"Coarena · {model_id}",
                            provider="coarena",
                            kind="brain",
                            input_modalities=["text", "image", "document"],
                            output_modalities=["text"],
                            vision=True,
                            document=True,
                            availability="degraded",
                            description="Paid Coarena tier required; locked primary is openai-responses gpt-6.2-sol.",
                        )
                    )
                    known_ids.add(model_id)
                else:
                    add_brain(model_id, "coarena", has_coarena, vision=("gemini" in model_id or "gpt-6" in model_id or "claude" in model_id))
    has_apmix = bool(settings.active_apmix_key and settings.active_apmix_key.get_secret_value())
    if settings.is_provider_enabled("apmix"):
        for model_id in getattr(settings, "apmix_allowed_models", []):
            if model_id != "*":
                if is_denylisted_model(model_id):
                    continue
                if has_apmix:
                    add_brain(model_id, "apmix", has_apmix, vision=False)
                elif model_id not in known_ids:
                    models.append(
                        ModelCapabilityRecord(
                            id=model_id,
                            display_name=f"Apmix · {model_id}",
                            provider="apmix",
                            kind="brain",
                            input_modalities=["text", "image", "document"],
                            output_modalities=["text"],
                            vision=True,
                            document=True,
                            availability="degraded" if has_apmix else "unavailable",
                            description="Upstream APMIX catalog is currently empty (/v1/models returned 0 models).",
                        )
                    )
                    known_ids.add(model_id)
    has_oxion = bool(settings.active_oxion_key and settings.active_oxion_key.get_secret_value())
    for model_id in getattr(settings, "oxion_allowed_models", []):
        if model_id != "*":
            add_brain(model_id, "oxion", has_oxion, vision=True)
    if has_openai and settings.is_provider_enabled("openai-responses"):
        add_brain(settings.active_openai_model, "openai-responses", True, vision=True)

    default_brain = "mock"
    primary_brain_reason = ""
    primary_mode, primary_brain_reason = settings.resolve_primary_brain()
    raw_mode = (primary_mode or settings.provider_mode or "").strip().lower()
    effective_mode = (
        raw_mode
        if (raw_mode in {"local", "mock"} or settings.is_provider_enabled(raw_mode))
        else "openai-responses"
    )
    if effective_mode == "cx-gateway":
        default_brain = settings.cx_gateway_model
    elif effective_mode == "agent-router":
        default_brain = settings.active_agent_router_model
    elif effective_mode == "qwen":
        default_brain = settings.qwen_model
    elif effective_mode in {"openai", "openai-responses"}:
        default_brain = settings.primary_model or settings.active_openai_model
    elif effective_mode == "claude":
        default_brain = settings.active_claude_model
    elif effective_mode == "xkiro":
        default_brain = settings.active_xkiro_model
    elif effective_mode == "cantrustai":
        default_brain = settings.active_cantrust_model
    elif effective_mode == "coarena":
        default_brain = settings.active_coarena_model
    elif effective_mode == "toptools":
        default_brain = settings.active_toptools_model
    elif effective_mode == "tokenrouter":
        default_brain = settings.active_tokenrouter_model
    elif effective_mode == "apmix":
        default_brain = settings.active_apmix_model
    elif effective_mode == "oxion":
        default_brain = settings.active_oxion_model
    elif effective_mode in {"real", "gemini-live"} and settings.is_provider_enabled("gemini"):
        default_brain = settings.gemini_model
    elif effective_mode in {"local", "mock"}:
        default_brain = "mock"
    elif has_openai and settings.is_provider_enabled("openai-responses"):
        default_brain = settings.primary_model or settings.active_openai_model

    if is_denylisted_model(default_brain) and effective_mode not in {"local", "mock"}:
        default_brain = PRIMARY_SOL_MODEL

    if settings.is_provider_enabled("gmi") and not is_denylisted_model(settings.gmi_model):
        models.append(
            ModelCapabilityRecord(
                id=settings.gmi_model,
                display_name="GMI Cloud · " + settings.gmi_model,
                provider="gmi",
                kind="brain",
                input_modalities=["text"],
                output_modalities=["text"],
                availability="degraded" if settings.gmi_api_key else "unavailable",
                description="OpenAI-compatible GMI inference. Configuration alone does not verify generation.",
            )
        )
    return CapabilitiesRegistry(
        models=models,
        default_brain=default_brain,
        default_image="gpt-image-2.5" if has_openai else "comfyui",
        default_voice="gemini-live" if (has_gemini and settings.is_provider_enabled("gemini")) else "browser-native",
        primary_brain_reason=primary_brain_reason,
    )


# Adapters that put image bytes into the outbound request. ``groq``, ``local``
# and ``mock`` are absent on purpose: ``providers/groq.py::_messages`` builds a
# ``list[dict[str, str]]`` and never reads ``prompt.attachments``, so sending an
# image turn there is a text turn with a claim attached that nothing backs.
_IMAGE_CAPABLE_ADAPTERS = frozenset(
    {
        "real",
        "gemini",
        "claude",
        "openai",
        "openai-responses",
        "custom",
        "qwen",
        "cx-gateway",
        "codecraft",
        "agent-router",
        "agent-router-anthropic",
        "omniroute",
        "experiential",
        "pgsgrove",
        "seekai",
        "tokentable",
        "xkiro",
        "cavoti",
        "apmix",
        "oxion",
        "toptools",
        "ollama",
    }
)

# Model-id markers naming a multimodal family.
_VISION_MODEL_MARKERS = (
    "gemini",
    "claude",
    "gpt-4o",
    "gpt-5",
    "gpt-6",
    "vision",
    "-vl",
    "qvq",
    "top-tools-ai-pro",
    "top-tools-ai-basic",
    "top-tools-ai-max",
)


def brain_accepts_images(mode: str | None, model: str | None = None) -> bool:
    """Whether this brain can be handed a picture and will actually look at it.

    Deny-by-default, and the model name matters as much as the adapter: an
    OpenAI-compatible adapter will serialise an ``image_url`` part to *any*
    endpoint it is pointed at, so a text-only model like ``agnes-2.5-flash``
    receives the bytes, drops them, and answers from the caption line in the
    prompt. That is what makes a blind turn read as confident invention instead
    of as a failure, so the check has to reject the model rather than trust the
    transport.
    """
    if not mode or mode not in _IMAGE_CAPABLE_ADAPTERS:
        return False
    lowered = (model or "").lower()
    if not lowered:
        # No model named means the provider default, which cannot be verified
        # from here, so an image turn does not get to bet on it.
        return False
    return any(marker in lowered for marker in _VISION_MODEL_MARKERS)
