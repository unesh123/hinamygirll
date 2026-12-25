"""Single-brain routing enforcement tests replacing the legacy casual Flash/Mini fast-path.

Phase 02 & Phase 03 eliminate casual regex classification (`is_casual_chat -> False`),
eliminate silent `gpt-5-mini` / `gemini-flash` fast-path hijacks (`_fast_casual_provider -> None`),
and disallow silent `neutral_fallback_plan` replacement on primary errors.
"""

import asyncio
import pytest

from hinaa_api.config import Settings
from hinaa_api.errors import HinaaError
from hinaa_api.models import TurnRequest
from hinaa_api.prompts import neutral_fallback_plan
from hinaa_api.providers.base import ProviderResult
from hinaa_api.services import ConversationService, is_casual_chat


def _settings(**overrides) -> Settings:
    defaults = {
        "HINAA_PROVIDER_MODE": "cx-gateway",
        "OPENAI_API_KEY": None,
        "GEMINI_API_KEY": None,
        "CX_GATEWAY_API_KEY": None,
        "CX_GATEWAY_BASE_URL": None,
        "AGENT_ROUTER_API_KEY": None,
        "AGENT_ROUTER_BASE_URL": None,
        "_env_file": None,
    }
    defaults.update(overrides)
    return Settings(**defaults)


class TestCasualClassifierDisabled:
    def test_casual_regex_hijack_always_returns_false(self):
        for text in [
            "hi",
            "hello",
            "namaste",
            "hey bro",
            "mood ali off cha",
            "write a python function to sort a list",
            "",
            None,
        ]:
            assert is_casual_chat(text) is False

    def test_followup_history_does_not_enable_fast_path(self):
        history = (("user", "namaste"), ("assistant", "hello bro"))
        assert is_casual_chat("kasto chha?", history) is False


class TestSingleBrainNoFastPathBypass:
    def test_fast_casual_provider_always_disabled(self):
        settings = _settings(OPENAI_API_KEY="sk-test", GEMINI_API_KEY="gemini-test")
        service = ConversationService(settings)
        assert service._fast_casual_provider("cx-gateway", "hi bro") is None
        assert service._fast_casual_provider("agent-router", "mood off") is None
        assert service._fast_casual_provider("refuseless", "hello") is None
        assert service._fast_casual_provider("openai-responses", "hi") is None

    def test_greeting_runs_directly_on_primary_brain_without_mini_or_flash(self):
        settings = _settings(OPENAI_API_KEY="sk-test")
        service = ConversationService(settings)
        calls: list[str] = []

        class _PrimaryBrain:
            async def create_plan(self, text, companion_id, language, history, prompt):
                calls.append(text)
                plan = neutral_fallback_plan(
                    user_text=text,
                    companion_id=companion_id,
                    language=language,
                    depth=prompt.response_depth,
                )
                return ProviderResult(plan, "cx:gpt-5.6-sol", 1)

        service.router.llm = lambda mode, brain_model=None: _PrimaryBrain()
        request = TurnRequest(
            text="hi bro",
            companionId="hinaa",
            language="mixed",
            sessionId="s1",
            providerMode="cx-gateway",
        )
        result = asyncio.run(service.create_plan(request))
        assert calls == ["hi bro"]
        assert result.provider == "cx:gpt-5.6-sol"

    def test_primary_error_raises_visibly_instead_of_neutral_fallback(self):
        settings = _settings(OPENAI_API_KEY="sk-test")
        service = ConversationService(settings)

        class _BrokenProvider:
            id = "openai"

            async def create_plan(self, *args, **kwargs):
                raise HinaaError("MODEL_RESPONSE_INVALID", "bad json", 502, True)

        service.router.llm = lambda mode, brain_model=None: _BrokenProvider()
        request = TurnRequest(
            text="hi bro",
            companionId="hinaa",
            language="mixed",
            sessionId="s1",
            providerMode="cx-gateway",
        )
        with pytest.raises(HinaaError) as exc_info:
            asyncio.run(service.create_plan(request))
        assert exc_info.value.code == "MODEL_RESPONSE_INVALID"
