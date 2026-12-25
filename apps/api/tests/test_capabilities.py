from __future__ import annotations

from hinaa_api.capabilities import build_capability_registry
from hinaa_api.config import Settings


def test_capability_registry_exposes_configured_model_and_truthful_defaults() -> None:
    settings = Settings(
        HINAA_PROVIDER_MODE="real",
        HINAA_ENABLED_PROVIDERS="*",
        GEMINI_MODEL="gemini-2.5-pro",
        GEMINI_ALLOWED_MODELS="gemini-2.5-pro",
        GEMINI_API_KEY="gemini-test-key",
        _env_file=None,
    )

    registry = build_capability_registry(settings)
    by_id = {model.id: model for model in registry.models}

    assert registry.default_brain == settings.gemini_model
    assert by_id[settings.gemini_model].availability == "healthy"
    assert by_id["mock"].availability == "healthy"


def test_capability_registry_marks_unconfigured_remote_models_unavailable() -> None:
    settings = Settings(HINAA_PROVIDER_MODE="mock", HINAA_ENABLED_PROVIDERS="*", GEMINI_MODEL="gemini-2.5-pro", GEMINI_ALLOWED_MODELS="gemini-2.5-pro", _env_file=None)

    registry = build_capability_registry(settings)
    by_id = {model.id: model for model in registry.models}

    assert registry.default_brain == "mock"
    assert by_id[settings.gemini_model].availability == "unavailable"
    assert by_id[settings.active_claude_model].availability == "unavailable"


def test_capability_registry_includes_gateway_catalog() -> None:
    settings = Settings(
        HINAA_PROVIDER_MODE="cx-gateway",
        HINAA_ENABLED_PROVIDERS="*",
        CX_GATEWAY_API_KEY="gateway-key",
        CX_GATEWAY_BASE_URL="https://gateway.example/v1",
        CX_GATEWAY_MODEL="cx/custom-model",
        CX_GATEWAY_ALLOWED_MODELS="cx/custom-model,cx/pro-model",
        _env_file=None,
    )

    registry = build_capability_registry(settings)
    by_id = {model.id: model for model in registry.models}

    assert registry.default_brain == "cx/custom-model"
    assert by_id["cx/custom-model"].availability == "healthy"
    assert by_id["cx/pro-model"].availability == "healthy"


def test_capability_registry_excludes_denylisted_and_disabled_providers_by_default() -> None:
    settings = Settings(
        OPENAI_API_KEY="sk-test",
        COARENA_API_KEY="coa-test",
        COARENA_MODEL="deepseek-v4-1-flash-1017",
        GEMINI_API_KEY="gem-test",
        GEMINI_MODEL="gemini-3.5-flash-lite",
        _env_file=None,
    )
    registry = build_capability_registry(settings)
    providers = {m.provider for m in registry.models if m.kind == "brain"}
    assert "coarena" not in providers
    assert "gemini" not in providers
    assert "refuseless" not in providers
    assert registry.default_brain == "gpt-6.2-sol"
