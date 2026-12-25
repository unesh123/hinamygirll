"""Regression coverage for provider discovery, configuration and image routing.

All credentials are test values; status probes are intercepted and no paid calls
are made. Adapter construction verifies the model actually sent on the wire.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from hinaa_api.brain_ledger import fingerprint_for, newest_verdict, record_call
from hinaa_api.capabilities import brain_accepts_images
from hinaa_api.config import Settings
from hinaa_api.errors import HinaaError
from hinaa_api.main import create_app
from hinaa_api.models import TurnRequest
from hinaa_api.services import ConversationService, ProviderRouter


def configured_settings(settings, **updates):
    return settings.model_copy(update={
        "agent_runtime_enabled": False,
        "persistence_enabled": False,
        "enabled_providers_raw": "*",
        "approved_fallback_models_raw": f"{settings.active_explabs_model},deepseek-r1-pro,gpt-6.2-sol,Top-Tools-Ai-Pro",
        "explabs_api_key": SecretStr("test-explabs-key"),
        **updates,
    })


@pytest.mark.parametrize("mode", [
    "experiential", "ollama", "pgsgrove", "seekai", "tokentable", "xkiro", "cavoti", "apmix", "oxion", "respan", "toptools", "gmi",
])
def test_newer_providers_are_valid_defaults_and_request_modes(mode):
    config = Settings(_env_file=None, HINAA_PROVIDER_MODE=mode, HINAA_ENABLED_PROVIDERS="*")
    request = TurnRequest(sessionId="test-session", text="hello", providerMode=mode)
    assert config.provider_mode == request.providerMode == mode


def test_gemini_discovery_id_resolves_to_its_request_mode():
    assert TurnRequest(sessionId="test-session", text="hello", providerMode="gemini").providerMode == "real"


def test_gemini_text_brain_does_not_require_a_cloud_voice(settings):
    config = configured_settings(settings, gemini_api_key=SecretStr("test-gemini-key"),
                                 elevenlabs_api_key=None, azure_speech_key=None,
                                 deepgram_api_key=None, fish_audio_api_key=None)
    assert ProviderRouter(config).llm("real").id == "gemini"


@pytest.mark.parametrize("mode,prefix", [
    ("custom", "openai_codex"), ("qwen", "qwen"), ("agent-router", "agent_router"),
    ("codecraft", "codecraft"), ("pgsgrove", "pgsgrove"), ("seekai", "seekai"),
    ("tokentable", "tokentable"), ("xkiro", "xkiro"), ("cavoti", "cavoti"), ("apmix", "apmix"), ("oxion", "oxion"), ("respan", "respan"), ("toptools", "toptools"),
])
def test_each_openai_compatible_gateway_uses_its_own_key_model_and_endpoint(settings, mode, prefix):
    config = configured_settings(settings, **{
        f"{prefix}_api_key": SecretStr("test-provider-key"),
        f"{prefix}_base_url": "https://gateway.example.test/v1",
        f"{prefix}_model": "configured-model",
        f"{prefix}_allowed_models_raw": "configured-model,pinned-model",
    })
    provider = ProviderRouter(config).llm(mode, "pinned-model")
    assert provider.model == "pinned-model"
    assert provider._key == "test-provider-key"
    assert provider._base_url == "https://gateway.example.test/v1"


def test_experiential_uses_configured_model_and_enforces_allow_list(settings):
    config = configured_settings(settings, explabs_model="claude-sonnet-5",
                                 explabs_allowed_models_raw="claude-sonnet-5,claude-opus-5.5")
    router = ProviderRouter(config)
    assert router.llm("experiential").model == "claude-sonnet-5"
    assert router.llm("experiential", "claude-opus-5.5").model == "claude-opus-5.5"
    assert router.llm("experiential", "claude-opus-5-5").model == "claude-opus-5.5"
    with pytest.raises(HinaaError) as invalid:
        router.llm("experiential", "not-on-this-plan")
    assert invalid.value.code == "EXPLABS_MODEL_NOT_ALLOWED"
    assert invalid.value.status_code == 422


@pytest.mark.parametrize("mode", ["mock", "local"])
def test_stale_cloud_model_cannot_turn_offline_mode_into_paid_call(settings, mode):
    router = ProviderRouter(settings)
    assert router.llm(mode, "claude-opus-5.5").id.startswith(mode)


@pytest.mark.parametrize("mode,field,model", [
    ("experiential", "explabs_model", "claude-opus-5.5"),
    ("pgsgrove", "pgsgrove_model", "gpt-5-test"),
    ("seekai", "seekai_model", "claude-sonnet-test"),
    ("tokentable", "tokentable_model", "gpt-5-test"),
    ("xkiro", "xkiro_model", "qwen-test-vl"),
    ("cavoti", "cavoti_model", "claude-opus-test"),
    ("apmix", "apmix_model", "deepseek-vision-test"),
    ("oxion", "oxion_model", "claude-sonnet-vision-test"),
    ("toptools", "toptools_model", "Top-Tools-Ai-Pro"),
    ("ollama", "ollama_model", "local-test-vision"),
])
def test_newer_vision_adapters_resolve_unnamed_default(settings, mode, field, model):
    service = ConversationService.__new__(ConversationService)
    service.settings = configured_settings(settings, **{field: model})
    assert service._brain_model(mode, None) == model
    assert brain_accepts_images(mode, model)
    assert not brain_accepts_images(mode, "text-only-model")


async def test_experiential_participates_in_text_and_image_fallbacks(settings):
    service = ConversationService.__new__(ConversationService)
    service.settings = configured_settings(settings)
    assert ("experiential", service.settings.active_explabs_model) in await service._fallback_candidate_modes("groq")
    assert ("experiential", service.settings.active_explabs_model) in await service._fallback_candidate_modes("groq", requires_vision=True)
    assert all(mode != "experiential" for mode, _ in await service._fallback_candidate_modes("experiential"))


def test_experiential_health_is_bound_to_current_key(settings):
    config = configured_settings(settings)
    first = fingerprint_for(config, "experiential")
    assert first
    changed = configured_settings(settings, explabs_api_key=SecretStr("different-test-key"))
    assert first != fingerprint_for(changed, "experiential")
    record_call("experiential", ok=True, model=config.active_explabs_model, fingerprint=first)
    assert newest_verdict(["experiential"], fingerprints={"experiential": first}).state == "healthy"
    assert newest_verdict(["experiential"], fingerprints={"experiential": fingerprint_for(changed, "experiential")}) is None


def test_rate_limit_alias_remains_transient():
    record_call("test-gateway", ok=False, code="PROVIDER_RATE_LIMITED")
    assert newest_verdict(["test-gateway"]).state == "degraded"


def test_discovery_agrees_with_configured_models_and_measured_health(settings, monkeypatch):
    response = MagicMock(status_code=200)
    response.json.return_value = {"models": [{"name": "local-test"}]}
    monkeypatch.setattr("httpx.AsyncClient.get", AsyncMock(return_value=response))
    from hinaa_api.reachability import GatewayModelsOutcome
    monkeypatch.setattr("hinaa_api.main.probe_gateway_models", AsyncMock(return_value=GatewayModelsOutcome(True, 1, "ok", "Test catalog answered")))
    config = configured_settings(settings, gemini_api_key=SecretStr("test-gemini-key"),
                                 gemini_model="gemini-test-custom",
                                 gemini_allowed_models_raw="gemini-test-custom,gemini-test-other")
    with TestClient(create_app(config)) as client:
        statuses = client.get("/v1/providers").json()
        capabilities = client.get("/v1/capabilities").json()
        exp = next(p for p in statuses if p["id"] == "experiential")
        assert exp["state"] == "untested"
        assert f"default-model:{config.active_explabs_model}" in exp["capabilities"]
        exp_catalog = next(p for p in capabilities["providers"] if p["id"] == "experiential")
        assert exp_catalog["health"] == "untested"
        assert exp_catalog["allowedModels"] == config.explabs_allowed_models
        gemini = next(p for p in capabilities["providers"] if p["id"] == "gemini")
        assert gemini["defaultModel"] == config.gemini_model
        assert gemini["allowedModels"] == config.gemini_allowed_models
        record_call("experiential", ok=True, model=config.active_explabs_model,
                    fingerprint=fingerprint_for(config, "experiential"))
        assert next(p for p in client.get("/v1/providers").json() if p["id"] == "experiential")["state"] == "healthy"


@pytest.mark.parametrize(
    "mode,non_flash_model",
    [("gmi", "deepseek-r1-pro"), ("respan", "gpt-6.2-sol"), ("toptools", "Top-Tools-Ai-Pro")],
)
async def test_new_lanes_are_available_to_backend_fallbacks(settings, mode, non_flash_model):
    config = configured_settings(
        settings,
        **{f"{mode}_api_key": SecretStr("test-key"), f"{mode}_model": non_flash_model},
    )
    service = ConversationService.__new__(ConversationService)
    service.settings = config
    candidates = await service._fallback_candidate_modes("groq")
    assert (mode, getattr(config, f"active_{mode}_model")) in candidates
    assert all(candidate != mode for candidate, _ in await service._fallback_candidate_modes(mode))
    # Default flash/mini variants must remain excluded by Phase 02 no-flash policy
    flash_or_mini = configured_settings(settings, respan_api_key=SecretStr("test-key"), respan_model="gpt-4o-mini")
    svc_blocked = ConversationService.__new__(ConversationService)
    svc_blocked.settings = flash_or_mini
    assert ("respan", "gpt-4o-mini") not in await svc_blocked._fallback_candidate_modes("groq")


def test_successful_catalog_is_not_evidence_of_chat_inference(settings, monkeypatch):
    from hinaa_api.reachability import GatewayModelsOutcome
    monkeypatch.setattr("hinaa_api.main.probe_gateway_models", AsyncMock(return_value=GatewayModelsOutcome(True, 3, "ok", "Model catalog answered")))
    monkeypatch.setattr("httpx.AsyncClient.get", AsyncMock(return_value=MagicMock(status_code=200, json=lambda: {"models": []})))
    config = configured_settings(settings, respan_api_key=SecretStr("test-respan"), gmi_api_key=SecretStr("test-gmi"), gmi_model="deepseek-r1-pro")
    with TestClient(create_app(config)) as client:
        rows = client.get("/v1/providers").json()
        assert len({p["id"] for p in rows}) == len(rows)
        statuses = {p["id"]: p for p in rows}
        for mode in ("experiential", "respan", "gmi"):
            assert statuses[mode]["state"] == "untested"
        catalog = client.get("/v1/capabilities").json()
        assert any(m["provider"] == "gmi" and m["id"] == config.gmi_model for m in catalog["models"])
        record_call("respan", ok=True, model=config.respan_model, fingerprint=fingerprint_for(config, "respan"))
        statuses = {p["id"]: p for p in client.get("/v1/providers").json()}
        assert statuses["respan"]["state"] == "healthy"
        assert statuses["gmi"]["state"] == "untested"
