"""Explicit chat model selection is a contract, including failures."""
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import SecretStr

from hinaa_api.errors import HinaaError
from hinaa_api.media import ResolvedMedia
from hinaa_api.models import TurnRequest
from hinaa_api.prompts import build_plan_from_text
from hinaa_api.providers.base import ProviderResult
from hinaa_api.providers.openai_llm import OpenAILLMProvider
from hinaa_api.services import ConversationService, ProviderRouter


APPROVED = "deepseek/deepseek-v3.2"


@pytest.fixture
def model_settings(settings, monkeypatch):
    monkeypatch.setattr(ConversationService, "_primary_cooloff_remaining", lambda *args: 0.0)
    monkeypatch.setattr(ConversationService, "_record_brain_call", lambda *args, **kwargs: None)
    settings.xkiro_api_key = SecretStr("test-only")
    settings.xkiro_base_url = "https://provider.example.test/v1"
    settings.xkiro_model = "qwen/qwen3.8-max:free"
    settings.auto_fallback_enabled = True
    return settings


def request(model=APPROVED):
    return TurnRequest(
        sessionId="explicit-model", text="How are you doing today?",
        companionId="hinaa", providerMode="xkiro", brainModel=model,
    )


async def run_turn(service, body, live):
    if live:
        return await service.create_live_plan(body, AsyncMock())
    return await service.create_plan(body)


@pytest.mark.parametrize("live", [False, True])
async def test_unknown_model_rejected_before_any_provider_call(model_settings, monkeypatch, live):
    service = ConversationService(model_settings)
    router = Mock()
    monkeypatch.setattr(service.router, "llm", router)
    with pytest.raises(HinaaError) as raised:
        await run_turn(service, request("unknown/model"), live)
    assert raised.value.status_code == 422
    assert raised.value.code == "PROVIDER_MODEL_NOT_ALLOWED"
    assert all(model in raised.value.message for model in model_settings.xkiro_allowed_models)
    router.assert_not_called()


def test_unknown_model_is_http_422_before_stream_headers(client, settings):
    settings.xkiro_api_key = SecretStr("test-only")
    response = client.post("/v1/conversations/turns:stream", json=request("unknown/model").model_dump())
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["code"] == "PROVIDER_MODEL_NOT_ALLOWED"
    assert body["userActionRequired"] is True
    assert all(model in body["message"] for model in settings.xkiro_allowed_models)


@pytest.mark.parametrize("live", [False, True])
async def test_allowed_model_used_as_is_even_for_casual_chat(model_settings, monkeypatch, live):
    service = ConversationService(model_settings)
    fast = Mock(side_effect=AssertionError("explicit choice entered fast routing"))
    monkeypatch.setattr(service, "_fast_casual_provider", fast)
    models = []

    async def answer(provider, text, companion_id, language, history, *args):
        models.append(provider.model)
        plan = build_plan_from_text(text="I am ready to help.", companion_id=companion_id, language=language, depth="conversational")
        return ProviderResult(plan, f"xkiro:{provider.model}", 1)

    monkeypatch.setattr(OpenAILLMProvider, "create_plan", answer)
    monkeypatch.setattr(OpenAILLMProvider, "create_live_plan", answer)
    result = await run_turn(service, request(), live)
    assert models == [APPROVED]
    assert result.value.resolvedModel == APPROVED
    assert result.value.resolvedProvider == "xkiro"
    assert result.value.fallback is False
    fast.assert_not_called()


@pytest.mark.parametrize("live", [False, True])
@pytest.mark.parametrize("code,status", [
    ("PROVIDER_KEY_INVALID", 503), ("PROVIDER_TIMEOUT", 504),
    ("MODEL_RESPONSE_INVALID", 502),
])
async def test_explicit_provider_error_is_not_replaced(model_settings, monkeypatch, live, code, status):
    service = ConversationService(model_settings)
    fallback = AsyncMock(side_effect=AssertionError("must not enumerate fallback models"))
    monkeypatch.setattr(service, "_fallback_candidate_modes", fallback)
    models = []

    async def fail(provider, *args):
        models.append(provider.model)
        raise HinaaError(code, "Selected provider failed visibly.", status, True)

    monkeypatch.setattr(OpenAILLMProvider, "create_plan", fail)
    monkeypatch.setattr(OpenAILLMProvider, "create_live_plan", fail)
    with pytest.raises(HinaaError) as raised:
        await run_turn(service, request(), live)
    assert raised.value.code == code
    assert raised.value.message == "Selected provider failed visibly."
    assert models == [APPROVED]
    fallback.assert_not_called()


async def test_explicit_blind_model_rejects_image_without_mutating_request(model_settings):
    service = ConversationService(model_settings)
    body = request()
    photo = ResolvedMedia("photo", b"image", "image/png", "test-hash")
    with pytest.raises(HinaaError) as raised:
        await service._apply_vision_gate(body, [photo])
    assert raised.value.status_code == 422
    assert raised.value.code == "PROVIDER_CAPABILITY_MISMATCH"
    assert body.providerMode == "xkiro"
    assert body.brainModel == APPROVED


@pytest.mark.parametrize("provider", ["pgsgrove", "seekai", "tokentable", "xkiro", "cavoti", "apmix", "oxion", "respan"])
def test_gateway_allowlist_failure_never_uses_default(model_settings, monkeypatch, provider):
    router = ProviderRouter(model_settings)
    monkeypatch.setattr(router, f"_require_{provider}_brain", lambda: None)
    # Use real resolver rejection, with configured test credentials only.
    setattr(model_settings, f"{provider}_api_key", SecretStr("test-only"))
    setattr(model_settings, f"{provider}_base_url", "https://provider.example.test/v1")
    setattr(model_settings, f"{provider}_allowed_models_raw", "approved")
    with pytest.raises(HinaaError) as raised:
        router.llm(provider, "unknown/model")
    assert raised.value.status_code == 422
    assert raised.value.code == "PROVIDER_MODEL_NOT_ALLOWED"


@pytest.mark.parametrize("live", [False, True])
async def test_automatic_fast_route_reports_actual_brain(model_settings, monkeypatch, live):
    service = ConversationService(model_settings)
    provider = OpenAILLMProvider("test-only", "automatic-fast-model", provider_id="openai")
    monkeypatch.setattr(service, "_fast_casual_provider", lambda *args: provider)

    async def answer(provider, text, companion_id, language, history, *args):
        plan = build_plan_from_text(text="Ready to help.", companion_id=companion_id, language=language, depth="conversational")
        return ProviderResult(plan, "openai:automatic-fast-model", 1)

    monkeypatch.setattr(OpenAILLMProvider, "create_plan", answer)
    monkeypatch.setattr(OpenAILLMProvider, "create_live_plan", answer)
    result = await run_turn(service, request(None), live)
    assert result.value.resolvedProvider == "openai"
    assert result.value.resolvedModel == "automatic-fast-model"
    assert result.value.fallback is True
    assert "Automatic casual-chat route" in result.value.fallbackReason


@pytest.mark.parametrize("live", [False, True])
async def test_automatic_error_fallback_has_visible_provenance(model_settings, monkeypatch, live):
    service = ConversationService(model_settings)
    monkeypatch.setattr(service, "_fast_casual_provider", lambda *args: None)
    monkeypatch.setattr(service, "_fallback_candidate_modes", AsyncMock(return_value=[("openai", "fallback-model")]))
    chosen = []

    def route(mode, brain_model=None):
        chosen.append((mode, brain_model))
        return OpenAILLMProvider("test-only", brain_model or model_settings.active_xkiro_model, provider_id=mode)

    async def answer(provider, text, companion_id, language, history, *args):
        if provider.id == "xkiro":
            raise HinaaError("PROVIDER_TIMEOUT", "Upstream timeout.", 504, True)
        plan = build_plan_from_text(text="Ready to help.", companion_id=companion_id, language=language, depth="conversational")
        return ProviderResult(plan, "openai:fallback-model", 1)

    monkeypatch.setattr(service.router, "llm", route)
    monkeypatch.setattr(OpenAILLMProvider, "create_plan", answer)
    monkeypatch.setattr(OpenAILLMProvider, "create_live_plan", answer)
    result = await run_turn(service, request(None), live)
    assert chosen == [("xkiro", None), ("openai", "fallback-model")]
    assert result.value.resolvedProvider == "openai"
    assert result.value.resolvedModel == "fallback-model"
    assert result.value.fallback is True
    assert "PROVIDER_TIMEOUT" in result.value.fallbackReason


def test_explicit_provider_failure_emitted_as_stream_error(client, settings, monkeypatch):
    settings.xkiro_api_key = SecretStr("test-only")
    settings.auto_fallback_enabled = True
    fallback = AsyncMock(side_effect=AssertionError("explicit model must not switch"))
    monkeypatch.setattr(ConversationService, "_fallback_candidate_modes", fallback)
    monkeypatch.setattr(ConversationService, "_primary_cooloff_remaining", lambda *args: 0.0)
    monkeypatch.setattr(ConversationService, "_record_brain_call", lambda *args, **kwargs: None)

    async def fail(*args, **kwargs):
        raise HinaaError("PROVIDER_KEY_INVALID", "Selected model rejected its test key.", 503, True)

    monkeypatch.setattr(OpenAILLMProvider, "create_live_plan", fail)
    response = client.post("/v1/conversations/turns:stream", json=request().model_dump())
    assert response.status_code == 200  # Stream opened before upstream failed.
    import json
    events = [json.loads(line) for line in response.text.splitlines() if line]
    error = next(event for event in events if event["type"] == "error")
    assert error["code"] == "PROVIDER_KEY_INVALID"
    assert not any(event["type"] == "plan" for event in events)
    fallback.assert_not_called()


@pytest.mark.parametrize("provider", ["pgsgrove", "seekai", "tokentable", "cavoti"])
def test_gateway_unknown_model_is_422_before_stream_headers(client, settings, provider):
    setattr(settings, f"{provider}_allowed_models_raw", "approved-model")
    body = request("unknown/model").model_dump()
    body["providerMode"] = provider
    response = client.post("/v1/conversations/turns:stream", json=body)
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    error = response.json()
    assert error["code"] == "PROVIDER_MODEL_NOT_ALLOWED"
    assert error["userActionRequired"] is True
    assert "approved-model" in error["message"]
    assert "text.delta" not in response.text
