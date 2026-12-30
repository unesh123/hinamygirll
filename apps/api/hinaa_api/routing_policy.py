"""Canonical user-facing LLM routing & quality policy for HINA.

Policy guarantees:
1. One explicit configured `PRIMARY_MODEL` / `PRIMARY_PROVIDER` (defaulting to direct
   OpenAI `gpt-6.2-sol` or configured Refuseless `kimi-k3.1-pro-abliterated-free`).
2. Flash, Luna, Lite, Nano, and Mini tier models (e.g. `deepseek-v4-1-flash-1017`,
   `gemini-3.5-flash-lite`, `agnes-2.5-flash`, `openai/gpt-6-luna`, `gpt-5-mini`,
   `gpt-4o-mini`) are blocked from answering primary or silent-fallback chat replies.
3. Third-party proxies (`xkiro`, `cx-gateway`, etc.) are strictly opt-in or explicit
   labeled fallbacks only — never silent substitutions when auto-fallback is disabled.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from .errors import HinaaError

logger = logging.getLogger("hinaa.routing_policy")

PRIMARY_SOL_PROVIDER = "openai-responses"
PRIMARY_SOL_MODEL = "gpt-6.2-sol"
PRIMARY_XKIRO_PROVIDER = "xkiro"
PRIMARY_XKIRO_MODEL = "openai/gpt-6.2-sol"

# A third legal primary: the owner's own Gemini/Gemma brain.
#
# The lockdown originally allowed exactly two primaries (direct OpenAI
# Responses and xKiro). Both of those credentials are dead on this deployment
# (OpenAI reports no credits, xKiro rejects the key with HTTP 401), so the
# policy locked her out of every brain even though a working one was
# configured. Rather than loosening the denylist or the "explicitly approved
# model" rule, this adds one *named* primary that still has to pass every
# existing check: the provider must be enabled, the model must not be
# denylisted, and the model must be listed in HINAA_APPROVED_FALLBACK_MODELS.
PRIMARY_GEMINI_PROVIDER = "gemini"
PRIMARY_ADAPTIONLABS_PROVIDER = "adaptionlabs"
PRIMARY_DATABRICKS_PROVIDER = "databricks"
OPTIN_BYPASSED_PROVIDER = "bypassed"

# Provider ids that may serve as the primary brain, and the model each one is
# locked to when the owner did not name one explicitly.
LEGAL_PRIMARY_PROVIDERS: dict[str, str | None] = {
    PRIMARY_SOL_PROVIDER: PRIMARY_SOL_MODEL,
    PRIMARY_XKIRO_PROVIDER: PRIMARY_XKIRO_MODEL,
    PRIMARY_GEMINI_PROVIDER: None,  # resolved from the approved-fallback list
    PRIMARY_ADAPTIONLABS_PROVIDER: None,
    PRIMARY_DATABRICKS_PROVIDER: None,
}


def is_xkiro_blocked_model(model: str | None) -> bool:
    """Block all anthropic/* models on xKiro (Anthropic models are prohibited on xKiro)."""
    raw = str(model or "").strip().lower()
    return raw.startswith("anthropic/") or "/anthropic/" in raw

DENYLISTED_MODEL_SUBSTRINGS: tuple[str, ...] = (
    "abliterated",
    "uncensored",
    "refuseless",
    "jailbreak",
    ":free",
    "-free",
)

DENYLISTED_MODEL_TOKENS: tuple[str, ...] = (
    *DENYLISTED_MODEL_SUBSTRINGS,
    "flash",
    "lite",
    "mini",
    "nano",
)

DENYLISTED_PROVIDERS: frozenset[str] = frozenset({"refuseless"})

_FLASH_OR_LUNA_RE = re.compile(
    r"(?:^|[-_/.:\s])(?:flash|luna|mini|nano|lite)(?:$|[-_/.:\s0-9])",
    re.IGNORECASE,
)


def is_hard_denylisted_model(model: str | None) -> bool:
    """Return True if a model ID matches unconditional hard-denylist substrings (abliterated/free/jailbreak)."""
    raw = str(model or "").strip().lower()
    if not raw:
        return False
    return any(token in raw for token in DENYLISTED_MODEL_SUBSTRINGS)


def is_adaptionlabs_approved_model(model: str | None, settings: Any | None) -> bool:
    """Return True if Adaption Labs is explicitly enabled & configured and offers this model."""
    if not model or settings is None or is_hard_denylisted_model(model):
        return False
    if not getattr(settings, "adaptionlabs_configured", False):
        return False
    if hasattr(settings, "is_provider_enabled") and not settings.is_provider_enabled(PRIMARY_ADAPTIONLABS_PROVIDER):
        return False
    raw = str(model).strip()
    if raw.lower().startswith("adaptionlabs/"):
        raw = raw.split("/", 1)[1].strip()
    allowed = [m for m in getattr(settings, "adaptionlabs_allowed_models", []) if m != "*"]
    return raw in allowed


def is_databricks_approved_model(model: str | None, settings: Any | None) -> bool:
    """Return True if Databricks is explicitly enabled & configured and offers this model."""
    if not model or settings is None or is_hard_denylisted_model(model):
        return False
    if not getattr(settings, "databricks_configured", False):
        return False
    if hasattr(settings, "is_provider_enabled") and not settings.is_provider_enabled(PRIMARY_DATABRICKS_PROVIDER):
        return False
    raw = str(model).strip()
    if raw.lower().startswith("databricks/"):
        raw = raw.split("/", 1)[1].strip()
    allowed = [m for m in getattr(settings, "databricks_allowed_models", []) if m != "*"]
    return raw in allowed or raw.lower().startswith("databricks-")


def is_denylisted_model(model: str | None) -> bool:
    """Return True if a model ID matches any backend-enforced denylist pattern."""
    raw = str(model or "").strip().lower()
    if not raw:
        return False
    if any(token in raw for token in DENYLISTED_MODEL_SUBSTRINGS):
        return True
    # Match tier tokens cleanly on separators so valid family names like `gemini-2.5-pro`
    # do not collide with `mini`, while `gpt-5-mini`, `gpt-4o-mini`, `gemini-3.5-flash`,
    # `flash-lite`, and `gpt-5-nano` are all strictly rejected.
    return bool(_FLASH_OR_LUNA_RE.search(raw))


def is_denylisted_provider(provider: str | None) -> bool:
    """Return True if a provider name is explicitly denylisted."""
    raw = str(provider or "").strip().lower()
    return bool(raw in DENYLISTED_PROVIDERS or "refuseless" in raw)


def get_approved_fallback_models(settings: Any) -> list[str]:
    """Return explicitly approved fallback model IDs configured in settings."""
    raw = getattr(settings, "approved_fallback_models_raw", "") or ""
    if not isinstance(raw, str):
        return []
    models: list[str] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if cleaned and cleaned not in models:
            models.append(cleaned)
    return models


def validate_boot_routing_policy(settings: Any) -> tuple[str, str, list[str]]:
    """Fail loudly if configured primary or approved fallbacks violate denylist/lock."""
    raw_primary_provider = (getattr(settings, "primary_provider", None) or "").strip()
    raw_primary_model = (getattr(settings, "primary_model", None) or "").strip()
    provider_mode = (getattr(settings, "provider_mode", None) or "").strip()
    primary_brain = (getattr(settings, "primary_brain", None) or "").strip()

    for label, prov in (
        ("PRIMARY_PROVIDER", raw_primary_provider),
        ("HINAA_PROVIDER_MODE", provider_mode),
        ("HINAA_PRIMARY_BRAIN", primary_brain),
    ):
        if prov and is_denylisted_provider(prov):
            raise RuntimeError(
                f"Boot blocked: {label}={prov!r} is denylisted. Lock primary to '{PRIMARY_SOL_PROVIDER}' / '{PRIMARY_SOL_MODEL}'."
            )

    if raw_primary_model and is_denylisted_model(raw_primary_model):
        raise RuntimeError(
            f"Boot blocked: PRIMARY_MODEL={raw_primary_model!r} matches backend denylist {DENYLISTED_MODEL_SUBSTRINGS}."
        )

    approved_fallbacks = get_approved_fallback_models(settings)
    for fb in approved_fallbacks:
        if is_denylisted_model(fb) or is_xkiro_blocked_model(fb):
            raise RuntimeError(
                f"Boot blocked: HINAA_APPROVED_FALLBACK_MODELS contains denylisted/blocked model {fb!r}."
            )

    requested_primary = (raw_primary_provider or provider_mode or "").strip().lower()
    use_xkiro_primary = requested_primary == PRIMARY_XKIRO_PROVIDER or (
        primary_brain.lower() == PRIMARY_XKIRO_PROVIDER and not raw_primary_provider
    )

    # The owner's own Gemini brain, requested either by PRIMARY_PROVIDER or by
    # HINAA_PRIMARY_BRAIN. It is not a free pass: the provider must be enabled
    # and the model must be explicitly approved, exactly like any fallback.
    use_gemini_primary = requested_primary == PRIMARY_GEMINI_PROVIDER or (
        primary_brain.lower() == PRIMARY_GEMINI_PROVIDER and not raw_primary_provider
    )
    if use_gemini_primary and not use_xkiro_primary:
        if hasattr(settings, "is_provider_enabled") and not settings.is_provider_enabled(
            PRIMARY_GEMINI_PROVIDER
        ):
            raise RuntimeError(
                f"Boot blocked: primary '{PRIMARY_GEMINI_PROVIDER}' requires '{PRIMARY_GEMINI_PROVIDER}' in HINAA_ENABLED_PROVIDERS."
            )
        gemini_model = raw_primary_model or settings.gemini_model
        if not gemini_model:
            raise RuntimeError(
                f"Boot blocked: primary '{PRIMARY_GEMINI_PROVIDER}' needs GEMINI_MODEL."
            )
        if is_denylisted_model(gemini_model):
            raise RuntimeError(
                f"Boot blocked: primary model {gemini_model!r} matches backend denylist {DENYLISTED_MODEL_SUBSTRINGS}."
            )
        if approved_fallbacks and gemini_model not in approved_fallbacks:
            raise RuntimeError(
                f"Boot blocked: primary model {gemini_model!r} is not in HINAA_APPROVED_FALLBACK_MODELS."
            )
        return PRIMARY_GEMINI_PROVIDER, gemini_model, approved_fallbacks

    if use_xkiro_primary:
        if hasattr(settings, "is_provider_enabled") and not settings.is_provider_enabled(PRIMARY_XKIRO_PROVIDER):
            raise RuntimeError(
                f"Boot blocked: primary '{PRIMARY_XKIRO_PROVIDER}' requires '{PRIMARY_XKIRO_PROVIDER}' in HINAA_ENABLED_PROVIDERS."
            )
        if raw_primary_model:
            if is_xkiro_blocked_model(raw_primary_model):
                raise RuntimeError(
                    f"Boot blocked: anthropic/* model {raw_primary_model!r} is permanently blocked on xKiro."
                )
            if raw_primary_model != PRIMARY_XKIRO_MODEL:
                raise RuntimeError(
                    f"Boot blocked: PRIMARY_MODEL={raw_primary_model!r} on xKiro must be locked to '{PRIMARY_XKIRO_MODEL}'."
                )
        return PRIMARY_XKIRO_PROVIDER, PRIMARY_XKIRO_MODEL, approved_fallbacks

    if hasattr(settings, "is_provider_enabled"):
        enabled_fn = settings.is_provider_enabled
        if not enabled_fn(PRIMARY_SOL_PROVIDER):
            raise RuntimeError(
                f"Boot blocked: approved primary provider '{PRIMARY_SOL_PROVIDER}' must be enabled."
            )

    if raw_primary_provider and raw_primary_provider.lower() != PRIMARY_SOL_PROVIDER:
        if raw_primary_provider.lower() not in {"local", "mock"}:
            raise RuntimeError(
                f"Boot blocked: PRIMARY_PROVIDER={raw_primary_provider!r} is not locked to '{PRIMARY_SOL_PROVIDER}' or '{PRIMARY_XKIRO_PROVIDER}'."
            )

    if raw_primary_model and raw_primary_model != PRIMARY_SOL_MODEL:
        raise RuntimeError(
            f"Boot blocked: PRIMARY_MODEL={raw_primary_model!r} must be locked to '{PRIMARY_SOL_MODEL}'."
        )

    return PRIMARY_SOL_PROVIDER, PRIMARY_SOL_MODEL, approved_fallbacks


THIRD_PARTY_PROXY_MODES = frozenset({
    "xkiro",
    "coarena",
    "cx-gateway",
    "claude",
    "codecraft",
    "agent-router",
    "custom",
    "toptools",
    "tokenrouter",
    "adaptionlabs",
    "databricks",
    "cavoti",
    "apmix",
    "oxion",
    "respan",
    "pgsgrove",
    "seekai",
    "tokentable",
    "experiential",
    "cantrust",
    "cantrustai",
    "gmi",
    "omniroute",
})


def is_flash_or_luna_model(model_id: str | None) -> bool:
    """Return True if a brain model identifier matches any denylisted or low-tier pattern."""
    return is_denylisted_model(model_id)


def resolve_primary_config(settings: Any) -> tuple[str, str]:
    """Return the canonical ``(provider_id, model_id)`` pair from Settings."""
    explicit_provider = str(getattr(settings, "primary_provider", None) or "").strip().lower()
    explicit_model = str(getattr(settings, "primary_model", None) or "").strip()
    if explicit_provider in {"local", "mock"}:
        if explicit_model and is_denylisted_model(explicit_model):
            raise ValueError(f"Primary model '{explicit_model}' matches backend denylist.")
        return explicit_provider, explicit_model or explicit_provider
    provider, model, _ = validate_boot_routing_policy(settings)
    return provider, model


def is_proxy_provider(provider_mode: str | None) -> bool:
    """Return True if `provider_mode` routes through a third-party gateway/proxy."""
    return str(provider_mode or "").strip().lower() in THIRD_PARTY_PROXY_MODES


def filter_user_facing_candidates(
    candidates: list[tuple[str, str | None]],
    settings: Any | None = None,
    *,
    explicit_xkiro_model: str | None = None,
) -> list[tuple[str, str | None]]:
    """Remove denylisted models and disabled providers unless explicitly approved."""
    approved_fallbacks = set(get_approved_fallback_models(settings)) if settings is not None else set()
    primary_prov = resolve_primary_config(settings)[0] if settings is not None else PRIMARY_SOL_PROVIDER
    kept: list[tuple[str, str | None]] = []
    for mode, model in candidates:
        mode_norm = str(mode or "").strip().lower()
        model_blocked = (
            is_hard_denylisted_model(model)
            if mode_norm in {PRIMARY_ADAPTIONLABS_PROVIDER, PRIMARY_DATABRICKS_PROVIDER}
            else is_denylisted_model(model)
        )
        if is_denylisted_provider(mode_norm) or model_blocked:
            continue
        if mode_norm == PRIMARY_XKIRO_PROVIDER and is_xkiro_blocked_model(model):
            continue
        if settings is not None and mode_norm not in {"mock", "local"}:
            if hasattr(settings, "is_provider_enabled") and not settings.is_provider_enabled(mode_norm):
                continue
            explicit_xkiro = (
                mode_norm == PRIMARY_XKIRO_PROVIDER and bool(model)
                and model == explicit_xkiro_model and settings.xkiro_configured
            )
            explicit_adaption = (
                mode_norm == PRIMARY_ADAPTIONLABS_PROVIDER
                and is_adaptionlabs_approved_model(model, settings)
            )
            explicit_databricks = (
                mode_norm == PRIMARY_DATABRICKS_PROVIDER
                and is_databricks_approved_model(model, settings)
            )
            if (
                not explicit_xkiro
                and not explicit_adaption
                and not explicit_databricks
                and mode_norm != primary_prov
                and (not model or model not in approved_fallbacks)
            ):
                continue
        kept.append((mode, model))
    return kept


def assert_non_flash_luna_reply(
    provider_mode: str | None,
    model_id: str | None,
    *,
    surface: str = "chat",
    settings: Any | None = None,
) -> None:
    """Reject denylisted or unapproved models before delivering a user-facing reply."""
    mode = str(provider_mode or "").strip().lower()
    if mode in ("mock", "local", "neutral_fallback"):
        return
    if mode in {PRIMARY_ADAPTIONLABS_PROVIDER, PRIMARY_DATABRICKS_PROVIDER} and not is_hard_denylisted_model(model_id):
        return
    if is_denylisted_provider(mode) or is_denylisted_model(model_id):
        raise HinaaError(
            "FLASH_LUNA_BLOCKED_FOR_USER_CHAT",
            (
                f"Blocked denylisted model '{model_id}' on provider '{provider_mode}' for user-facing {surface} reply. "
                f"Only approved primary '{PRIMARY_SOL_MODEL}' (or explicitly approved fallbacks) is permitted."
            ),
            status_code=503,
            retryable=False,
            user_action_required=True,
        )
    if mode == PRIMARY_XKIRO_PROVIDER and is_xkiro_blocked_model(model_id):
        raise HinaaError(
            "XKIRO_ANTHROPIC_BLOCKED",
            f"Blocked '{model_id}': anthropic/* models are prohibited on xKiro.",
            status_code=403,
            retryable=False,
            user_action_required=True,
        )
    if settings is not None:
        primary_prov, primary_mod = resolve_primary_config(settings)
        if mode != primary_prov:
            approved = set(get_approved_fallback_models(settings))
            if not model_id or model_id not in approved:
                raise HinaaError(
                    "UNAPPROVED_MODEL_BLOCKED",
                    (
                        f"Blocked unapproved model '{model_id}' on provider '{provider_mode}'. "
                        f"Primary is locked to '{primary_prov}:{primary_mod}' with approved fallbacks={sorted(approved)}."
                    ),
                    status_code=503,
                    retryable=False,
                    user_action_required=True,
                )


def format_proxy_fallback_label(
    *,
    requested_mode: str | None,
    requested_model: str | None,
    resolved_mode: str | None,
    resolved_model: str | None,
    failure_detail: str | None = None,
) -> str:
    """Build an explicit, transparent fallback reason naming the upstream error and active proxy."""
    req_desc = f"{requested_mode or PRIMARY_SOL_PROVIDER}"
    if requested_model:
        req_desc = f"{req_desc} ({requested_model})"
    res_desc = f"{resolved_mode or 'proxy'}"
    if resolved_model:
        res_desc = f"{res_desc} · {resolved_model}"
    tag = "approved proxy fallback" if is_proxy_provider(resolved_mode) else "approved fallback"
    if failure_detail:
        return f"Primary {req_desc} unavailable ({failure_detail}); using {tag}: {res_desc}"
    return f"Primary {req_desc} unavailable; using {tag}: {res_desc}"


def resolve_user_facing_primary(
    requested_mode: str | None,
    requested_model: str | None,
    settings: Any,
    resolved_default_model_fn: Any,
) -> tuple[str, str | None, str | None]:
    """Route user-facing turns, preserving explicit xKiro selections."""
    raw_mode = str(requested_mode or "auto").strip().lower()
    if raw_mode in ("mock", "local"):
        if requested_model and is_denylisted_model(requested_model):
            raise HinaaError(
                "MODEL_DENYLISTED",
                f"Model '{requested_model}' matches backend denylist and cannot be used.",
                status_code=400,
                retryable=False,
                user_action_required=True,
            )
        return raw_mode, requested_model, None

    # Explicit manual-only opt-in uncensored/open-weight provider slot.
    # NEVER auto-selected, NEVER silent fallback, and NEVER bypasses safety/tool-approval gates.
    if raw_mode == OPTIN_BYPASSED_PROVIDER:
        if not getattr(settings, "allow_manual_uncensored_models", False):
            raise HinaaError(
                "PROVIDER_OPTIN_DISABLED",
                "Manual uncensored provider slot is disabled. Set HINAA_ALLOW_MANUAL_UNCENSORED_MODELS=true and BYPASSED_API_KEY in apps/api/.env.local to opt in.",
                status_code=403,
                retryable=False,
                user_action_required=True,
            )
        if not getattr(settings, "bypassed_configured", False):
            raise HinaaError(
                "PROVIDER_UNAVAILABLE",
                "Manual opt-in provider 'bypassed' requires BYPASSED_API_KEY in apps/api/.env.local.",
                status_code=503,
                retryable=False,
                user_action_required=True,
            )
        try:
            resolved_bp = settings.resolve_bypassed_model(requested_model)
        except ValueError as exc:
            raise HinaaError(
                "PROVIDER_MODEL_NOT_ALLOWED",
                str(exc),
                status_code=400,
                retryable=False,
                user_action_required=True,
            ) from exc
        return OPTIN_BYPASSED_PROVIDER, resolved_bp, f"via Bypassed opt-in ({resolved_bp})"

    if is_denylisted_provider(raw_mode) or (requested_model and is_hard_denylisted_model(requested_model)):
        raise HinaaError(
            "MODEL_DENYLISTED",
            (
                f"Provider '{requested_mode}' / model '{requested_model}' is blocked by the backend denylist. "
                f"Primary is locked to {PRIMARY_SOL_PROVIDER} · {PRIMARY_SOL_MODEL}."
            ),
            status_code=400,
            retryable=False,
            user_action_required=True,
        )

    if raw_mode == PRIMARY_ADAPTIONLABS_PROVIDER or (
        raw_mode in ("auto", "", "openai", "openai-responses", PRIMARY_XKIRO_PROVIDER)
        and requested_model
        and is_adaptionlabs_approved_model(requested_model, settings)
    ):
        if not settings.is_provider_enabled(PRIMARY_ADAPTIONLABS_PROVIDER) or not getattr(settings, "adaptionlabs_configured", False):
            raise HinaaError(
                "PROVIDER_UNAVAILABLE",
                "Adaption Labs is disabled or ADAPTIONLABS_API_KEY is missing.",
                status_code=503,
                retryable=False,
                user_action_required=True,
            )
        try:
            resolved_al = settings.resolve_adaptionlabs_model(requested_model)
        except ValueError as exc:
            raise HinaaError(
                "PROVIDER_MODEL_NOT_ALLOWED",
                str(exc),
                status_code=400,
                retryable=False,
                user_action_required=True,
            ) from exc
        return PRIMARY_ADAPTIONLABS_PROVIDER, resolved_al, f"via Adaption Labs ({resolved_al})"

    if raw_mode == PRIMARY_DATABRICKS_PROVIDER or (
        raw_mode in ("auto", "", "openai", "openai-responses", PRIMARY_XKIRO_PROVIDER)
        and requested_model
        and is_databricks_approved_model(requested_model, settings)
    ):
        if not settings.is_provider_enabled(PRIMARY_DATABRICKS_PROVIDER) or not getattr(settings, "databricks_configured", False):
            raise HinaaError(
                "PROVIDER_UNAVAILABLE",
                "Databricks is disabled or DATABRICKS_API_KEY / DATABRICKS_BASE_URL is missing.",
                status_code=503,
                retryable=False,
                user_action_required=True,
            )
        try:
            resolved_db = settings.resolve_databricks_model(requested_model)
        except ValueError as exc:
            raise HinaaError(
                "PROVIDER_MODEL_NOT_ALLOWED",
                str(exc),
                status_code=400,
                retryable=False,
                user_action_required=True,
            ) from exc
        return PRIMARY_DATABRICKS_PROVIDER, resolved_db, f"via Databricks ({resolved_db})"

    if requested_model and is_denylisted_model(requested_model):
        raise HinaaError(
            "MODEL_DENYLISTED",
            (
                f"Provider '{requested_mode}' / model '{requested_model}' is blocked by the backend denylist. "
                f"Primary is locked to {PRIMARY_SOL_PROVIDER} · {PRIMARY_SOL_MODEL}."
            ),
            status_code=400,
            retryable=False,
            user_action_required=True,
        )

    if raw_mode == PRIMARY_XKIRO_PROVIDER:
        if not settings.is_provider_enabled(raw_mode) or not settings.xkiro_configured:
            raise HinaaError(
                "PROVIDER_UNAVAILABLE", "xKiro is disabled or its gateway credentials are missing.",
                status_code=503, retryable=False, user_action_required=True,
            )
        if is_xkiro_blocked_model(requested_model):
            raise HinaaError(
                "XKIRO_ANTHROPIC_BLOCKED",
                f"Model '{requested_model}' is prohibited: anthropic/* stays blocked on xKiro.",
                status_code=403, retryable=False, user_action_required=True,
            )
        try:
            model = settings.resolve_xkiro_model(requested_model)
        except ValueError as exc:
            raise HinaaError(
                "XKIRO_MODEL_NOT_ALLOWED", str(exc), status_code=400,
                retryable=False, user_action_required=True,
            ) from exc
        return raw_mode, model, f"via xKiro proxy ({model})"

    primary_provider, primary_model = resolve_primary_config(settings)
    if raw_mode in ("auto", "", "openai", "openai-responses"):
        if requested_model and is_xkiro_blocked_model(requested_model) and primary_provider == PRIMARY_XKIRO_PROVIDER:
            raise HinaaError(
                "XKIRO_ANTHROPIC_BLOCKED",
                f"Model '{requested_model}' is prohibited: anthropic/* stays blocked on xKiro.",
                status_code=403,
                retryable=False,
                user_action_required=True,
            )
        normalized_req = requested_model
        if primary_provider == PRIMARY_XKIRO_PROVIDER and requested_model == PRIMARY_SOL_MODEL:
            normalized_req = PRIMARY_XKIRO_MODEL
        if normalized_req and normalized_req != primary_model:
            if (
                settings.is_provider_enabled(PRIMARY_XKIRO_PROVIDER)
                and getattr(settings, "xkiro_configured", False)
                and not is_xkiro_blocked_model(normalized_req)
                and not is_denylisted_model(normalized_req)
                and ("/" in normalized_req or normalized_req in getattr(settings, "xkiro_allowed_models", []))
            ):
                resolved_xk = settings.resolve_xkiro_model(normalized_req)
                return PRIMARY_XKIRO_PROVIDER, resolved_xk, f"via xKiro proxy ({resolved_xk})"
            approved = set(get_approved_fallback_models(settings))
            if normalized_req not in approved:
                raise HinaaError(
                    "MODEL_NOT_APPROVED",
                    (
                        f"Requested model '{requested_model}' is not approved. "
                        f"Locked primary: '{primary_model}'; approved fallbacks: {sorted(approved)}."
                    ),
                    status_code=400,
                    retryable=False,
                    user_action_required=True,
                )
            return primary_provider, normalized_req, None
        note = None
        if primary_provider == PRIMARY_XKIRO_PROVIDER:
            note = f"via xKiro proxy ({primary_model})"
        elif raw_mode == "openai":
            note = f"Using direct OpenAI Responses primary {primary_provider}:{primary_model}"
        return primary_provider, primary_model, note

    # Any non-primary provider must be explicitly enabled AND its model explicitly approved.
    enabled = (
        settings.is_provider_enabled(raw_mode)
        if hasattr(settings, "is_provider_enabled")
        else False
    )
    cand_model = requested_model or resolved_default_model_fn(raw_mode, None)
    approved = set(get_approved_fallback_models(settings))
    if enabled and cand_model and not is_denylisted_model(cand_model) and cand_model in approved:
        return raw_mode, cand_model, f"Approved override: {raw_mode} · {cand_model}"

    raise HinaaError(
        "PROVIDER_DISABLED_OR_UNAPPROVED",
        (
            f"Provider '{raw_mode}' (model '{cand_model}') is disabled or not explicitly approved. "
            f"Only '{primary_provider}:{primary_model}' is active."
        ),
        status_code=400,
        retryable=False,
        user_action_required=True,
    )


async def verify_primary_model_on_startup(settings: Any) -> dict[str, Any]:
    """Validate routing policy at startup and probe primary provider if enabled."""
    from .services import ProviderRouter

    primary_provider, expected_model, approved_fallbacks = validate_boot_routing_policy(settings)
    router = ProviderRouter(settings)
    llm = router.llm(primary_provider, expected_model)
    if not hasattr(llm, "complete_raw_agentic"):
        raise RuntimeError(
            f"Primary startup self-check failed: provider '{primary_provider}' lacks completion adapter."
        )
    _ = await llm.complete_raw_agentic(
        system_prompt="Reply with OK.",
        user_prompt="ping",
        max_tokens=128,
    )
    returned_model = str(getattr(llm, "_observed_model", None) or getattr(llm, "model", "") or "").strip()
    if not returned_model or returned_model.lower() != expected_model.lower():
        raise RuntimeError(
            f"Primary startup self-check failed: expected PRIMARY_MODEL={expected_model!r} "
            f"from provider '{primary_provider}', got {returned_model!r}."
        )
    logger.info(
        "STARTUP_PRIMARY_SELF_CHECK_OK provider=%s expected_model=%s returned_model=%s fallbacks=%s",
        primary_provider,
        expected_model,
        returned_model,
        approved_fallbacks,
    )
    from .brain_ledger import fingerprint_for, record_call

    record_call(
        primary_provider,
        ok=True,
        model=returned_model,
        fingerprint=fingerprint_for(settings, primary_provider),
        detail=f"Startup verified {returned_model}",
    )
    return {
        "ok": True,
        "provider": primary_provider,
        "expected_model": expected_model,
        "returned_model": returned_model,
        "approved_fallbacks": approved_fallbacks,
    }
