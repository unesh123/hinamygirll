"""Free-account declaration, typed auth status, and visible fallback provenance."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import SecretStr

from hinaa_api.errors import HinaaError
from hinaa_api.models import TurnRequest
from hinaa_api.prompts import build_plan_from_text
from hinaa_api.providers.base import ProviderResult
from hinaa_api.services import ConversationService, ProviderRouter


def body():
    return TurnRequest(
        sessionId="auth-fallback",
        text="How are you doing today?",
        companionId="hinaa",
        providerMode="xkiro",
        brainModel="deepseek/deepseek-v3.2",
    )


@pytest.mark.parametrize("live", [False, True])
async def test_declared_free_auth_fallback_is_visible(settings, monkeypatch, live):
    settings.xkiro_api_key = SecretStr("fixture")
    settings.groq_api_key = SecretStr("fixture")
    settings.free_auth_fallbacks = "groq"
    service = ConversationService(settings)
    monkeypatch.setattr(service, "_primary_cooloff_remaining", lambda *args: 0)
    monkeypatch.setattr(service, "_record_brain_call", lambda *args, **kwargs: None)
    fail = AsyncMock(
        side_effect=HinaaError(
            "PROVIDER_KEY_INVALID", "Invalid ClientApiKey", 503, upstream_status=401
        )
    )
    plan = build_plan_from_text(
        text="Ready to help.", companion_id="hinaa", language="english", depth="conversational"
    )
    answer = AsyncMock(return_value=ProviderResult(plan, "groq:fixture", 2))
    primary = SimpleNamespace(
        id="xkiro", model=body().brainModel, create_plan=fail, create_live_plan=fail
    )
    alternate = SimpleNamespace(
        id="groq", model=settings.groq_model, create_plan=answer, create_live_plan=answer
    )
    calls = []

    def provider(mode, model=None):
        calls.append(mode)
        return primary if mode == "xkiro" else alternate

    monkeypatch.setattr(service.router, "llm", provider)
    result = (
        await service.create_live_plan(body(), AsyncMock())
        if live
        else await service.create_plan(body())
    )
    assert calls == ["xkiro", "groq"]
    assert result.value.requestedProvider == "xkiro"
    assert result.value.resolvedProvider == "groq"
    assert result.value.resolvedModel == settings.groq_model
    assert result.value.fallback is True
    assert "HTTP 401" in result.value.fallbackReason
    assert "free fallback" in result.value.fallbackReason


@pytest.mark.parametrize("status", [None, 403, 429, 500])
def test_non_401_cannot_opt_into_auth_fallback(settings, status):
    settings.groq_api_key = SecretStr("fixture")
    settings.free_auth_fallbacks = "groq,mock,openai"
    service = ConversationService(settings)
    assert (
        service._free_auth_fallback_modes(
            body(), HinaaError("PROVIDER_KEY_INVALID", "No", 503, upstream_status=status)
        )
        == []
    )


def test_free_account_requires_explicit_declaration_and_key(settings):
    service = ConversationService(settings)
    error = HinaaError("PROVIDER_KEY_INVALID", "No", 503, upstream_status=401)
    settings.groq_api_key = SecretStr("fixture")
    assert service._free_auth_fallback_modes(body(), error) == []
    settings.free_auth_fallbacks = "mock,openai,groq,groq"
    assert service._free_auth_fallback_modes(body(), error) == [("groq", settings.groq_model)]
    settings.groq_api_key = None
    assert service._free_auth_fallback_modes(body(), error) == []


def test_production_mock_brain_is_rejected(settings):
    settings.environment = "production"
    with pytest.raises(HinaaError, match="real brain"):
        ProviderRouter(settings).llm("mock")

def test_known_401_can_fallback_while_primary_is_benched_but_not_after_key_change(settings, monkeypatch):
    settings.xkiro_api_key = SecretStr("rejected-fixture")
    settings.groq_api_key = SecretStr("fixture")
    settings.free_auth_fallbacks = "groq"
    service = ConversationService(settings)
    monkeypatch.setattr(service, "_primary_cooloff_remaining", lambda mode: 100)
    rejected = HinaaError("PROVIDER_KEY_INVALID", "HTTP401", 503, upstream_status=401)
    assert service._free_auth_fallback_modes(body(), rejected) == [("groq", settings.groq_model)]
    benched = HinaaError("PROVIDER_TIMEOUT", "Primary benched", 503)
    assert service._free_auth_fallback_modes(body(), benched) == [("groq", settings.groq_model)]
    settings.xkiro_api_key = SecretStr("replacement-fixture")
    assert service._free_auth_fallback_modes(body(), benched) == []

@pytest.mark.parametrize("live", [False, True])
async def test_401_without_free_declaration_never_enters_paid_automatic_chain(settings, monkeypatch, live):
    settings.xkiro_api_key = SecretStr("fixture")
    settings.auto_fallback_enabled = True
    service = ConversationService(settings)
    monkeypatch.setattr(service, "_primary_cooloff_remaining", lambda *args: 0)
    monkeypatch.setattr(service, "_record_brain_call", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "_fast_casual_provider", lambda *args: None)
    fallback = AsyncMock(side_effect=AssertionError("must not inspect potentially paid accounts"))
    monkeypatch.setattr(service, "_fallback_candidate_modes", fallback)
    fail = AsyncMock(side_effect=HinaaError("PROVIDER_KEY_INVALID", "HTTP401", 503, upstream_status=401))
    primary = SimpleNamespace(id="xkiro",model=settings.active_xkiro_model,create_plan=fail,create_live_plan=fail)
    monkeypatch.setattr(service.router, "llm", lambda *args: primary)
    request = body().model_copy(update={"brainModel":None})
    with pytest.raises(HinaaError) as raised:
        if live:
            await service.create_live_plan(request, AsyncMock())
        else:
            await service.create_plan(request)
    assert raised.value.upstream_status == 401
    fallback.assert_not_called()
