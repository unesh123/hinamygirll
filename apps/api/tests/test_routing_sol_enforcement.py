"""Routing regression & enforcement tests: gpt-6.2-sol primary, labeled proxies, zero Flash/Luna user replies."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from hinaa_api.agent.live_agentic_service import make_provider_planner
from hinaa_api.cognitive.resilient_router import ResilientProviderRouter
from hinaa_api.config import Settings
from hinaa_api.errors import HinaaError
from hinaa_api.models import TurnRequest
from hinaa_api.routing_policy import (
    PRIMARY_SOL_MODEL,
    PRIMARY_SOL_PROVIDER,
    assert_non_flash_luna_reply,
    filter_user_facing_candidates,
    format_proxy_fallback_label,
    is_flash_or_luna_model,
    resolve_user_facing_primary,
)
from hinaa_api.services import ConversationService


@pytest.mark.parametrize(
    "flash_or_luna",
    [
        "deepseek-v4-1-flash-1017",
        "gemini-3.5-flash-lite",
        "gemini-3-flash-preview",
        "agnes-2.5-flash",
        "glm-5.3-flash",
        "openai/gpt-6-luna",
        "openai/gpt-5.6-luna",
        "gpt-6-luna",
    ],
)
def test_flash_or_luna_models_rejected_for_user_facing_replies(flash_or_luna: str) -> None:
    assert is_flash_or_luna_model(flash_or_luna) is True
    with pytest.raises(HinaaError) as exc_info:
        assert_non_flash_luna_reply("coarena", flash_or_luna, surface="chat")
    assert exc_info.value.code == "FLASH_LUNA_BLOCKED_FOR_USER_CHAT"


@pytest.mark.parametrize(
    "sol_or_frontier",
    [
        "gpt-6.2-sol",
        "openai/gpt-6.2-sol",
        "cx/gpt-5.6-sol",
        "claude-sonnet-5-5",
        "claude-opus-5-5",
        "claude-haiku-5-5",
    ],
)
def test_sol_and_frontier_models_allowed_for_user_facing_replies(sol_or_frontier: str) -> None:
    assert is_flash_or_luna_model(sol_or_frontier) is False
    assert_non_flash_luna_reply("openai-responses", sol_or_frontier, surface="chat")


def test_user_facing_primary_prefers_gpt_62_sol_over_flash_or_coarena() -> None:
    settings = Settings(
        OPENAI_API_KEY="sk-openai-direct-test",
        OPENAI_MODEL="gpt-6.2-sol",
        COARENA_API_KEY="coa-test-key",
        COARENA_MODEL="deepseek-v4-1-flash-1017",
        GEMINI_API_KEY="AIza-test",
        GEMINI_MODEL="gemini-3.5-flash-lite",
        HINAA_PROVIDER_MODE="real",
        _env_file=None,
    )
    svc = ConversationService(settings=settings)
    with pytest.raises(HinaaError) as blocked:
        resolve_user_facing_primary(
            "coarena",
            "deepseek-v4-1-flash-1017",
            settings,
            svc._brain_model,
        )
    assert blocked.value.code == "MODEL_DENYLISTED"

    mode2, model2, _ = resolve_user_facing_primary(
        "auto",
        None,
        settings,
        svc._brain_model,
    )
    assert mode2 == PRIMARY_SOL_PROVIDER
    assert model2 == PRIMARY_SOL_MODEL


@pytest.mark.asyncio
async def test_coarena_demoted_and_flash_luna_filtered_in_user_facing_fallback() -> None:
    settings = Settings(
        OPENAI_API_KEY="sk-openai-direct-test",
        XKIRO_API_KEY="sk-xkiro-test",
        HINAA_XKIRO_ENABLED=True,
        HINAA_ENABLED_PROVIDERS="openai-responses,xkiro",
        HINAA_APPROVED_FALLBACK_MODELS="openai/gpt-6.2-sol",
        COARENA_API_KEY="coa-test-key",
        COARENA_MODEL="deepseek-v4-1-flash-1017",
        GEMINI_API_KEY="AIza-test",
        GEMINI_MODEL="gemini-3.5-flash-lite",
        _env_file=None,
    )
    svc = ConversationService(settings=settings)
    user_facing_cands = await svc._fallback_candidate_modes(
        "openai-responses",
        exclude_flash_luna=True,
    )
    assert ("xkiro", "openai/gpt-6.2-sol") in user_facing_cands
    assert all(not is_flash_or_luna_model(m) for _, m in user_facing_cands)
    assert ("coarena", "deepseek-v4-1-flash-1017") not in user_facing_cands

    router = ResilientProviderRouter()
    chain = router.select_healthy_provider_chain(preferred_provider="openai-responses")
    assert chain.index("xkiro") < chain.index("coarena")


@pytest.mark.asyncio
async def test_agentic_planner_never_falls_back_to_flash_or_luna_and_labels_proxy() -> None:
    settings = Settings(
        OPENAI_API_KEY="sk-openai-direct-test",
        XKIRO_API_KEY="sk-xkiro-test",
        HINAA_XKIRO_ENABLED=True,
        HINAA_ENABLED_PROVIDERS="openai-responses,xkiro",
        HINAA_APPROVED_FALLBACK_MODELS="openai/gpt-6.2-sol",
        COARENA_API_KEY="coa-test-key",
        COARENA_MODEL="deepseek-v4-1-flash-1017",
        GEMINI_API_KEY="AIza-test",
        GEMINI_MODEL="gemini-3.5-flash-lite",
        _env_file=None,
    )
    calls: list[tuple[str, str | None]] = []

    class _MockLLM:
        def __init__(self, pid: str, model: str) -> None:
            self.id = pid
            self.model = model

        async def complete_raw_agentic(self, **kwargs):
            calls.append((self.id, self.model))
            if self.id == "openai-responses":
                raise HinaaError("PROVIDER_QUOTA_OR_TIER", "billing quota exceeded", 402, False)
            return '{"action": "final", "summary": "Answered cleanly via Sol proxy."}'

    fake_router = MagicMock()
    fake_router.llm.side_effect = lambda m, bm=None: _MockLLM(m, bm or "openai/gpt-6.2-sol")

    planner = make_provider_planner(
        router=fake_router,
        settings=settings,
        provider_mode="openai-responses",
        brain_model="gpt-6.2-sol",
        allowed_tools=set(),
        max_steps=4,
        allow_fallback=True,
    )
    out = await planner([{"role": "user", "content": "Hello"}], 1, None)
    assert "Sol proxy" in out
    assert calls[0] == ("openai-responses", "gpt-6.2-sol")
    assert calls[1] == ("xkiro", "openai/gpt-6.2-sol")
    assert all(not is_flash_or_luna_model(model) for _, model in calls)

    label = format_proxy_fallback_label(
        requested_mode="openai-responses",
        requested_model="gpt-6.2-sol",
        resolved_mode="xkiro",
        resolved_model="openai/gpt-6.2-sol",
        failure_detail=planner._last_trace.get("primary_error"),  # type: ignore[attr-defined]
    )
    assert "fallback" in label
    assert "xkiro · openai/gpt-6.2-sol" in label


@pytest.mark.asyncio
async def test_planner_raises_when_only_flash_model_available() -> None:
    settings = Settings(
        COARENA_API_KEY="coa-test-key",
        COARENA_MODEL="deepseek-v4-1-flash-1017",
        _env_file=None,
    )
    fake_router = MagicMock()
    planner = make_provider_planner(
        router=fake_router,
        settings=settings,
        provider_mode="coarena",
        brain_model="deepseek-v4-1-flash-1017",
        allowed_tools=set(),
        max_steps=2,
        allow_fallback=True,
    )
    with pytest.raises(HinaaError) as exc_info:
        await planner([{"role": "user", "content": "Hello"}], 1, None)
    assert exc_info.value.code == "FLASH_LUNA_BLOCKED_FOR_USER_CHAT"
    fake_router.llm.assert_not_called()


def test_agentic_tool_schemas_sanitize_dotted_tool_names() -> None:
    import re
    from hinaa_api.agent.live_agentic_service import build_agentic_tool_schemas
    from hinaa_api.tools import registry as _tool_reg

    schemas = build_agentic_tool_schemas({"reminder.create", "remotion_render_video"})
    names = [s["function"]["name"] for s in schemas]
    assert "reminder_create" in names
    assert "remotion_render_video" in names
    for name in names:
        assert re.match(r"^[a-zA-Z0-9_-]+$", name), f"Illegal OpenAI tool schema name: {name}"
    # Verify reverse alias lookup works
    assert _tool_reg.get("reminder.create") is not None


def test_adaptionlabs_databricks_and_xkiro_catalog_routing() -> None:
    from hinaa_api.routers.chat_v2_router import Stage2AdapterState

    settings = Settings(
        PRIMARY_PROVIDER="xkiro",
        PRIMARY_MODEL="openai/gpt-6.2-sol",
        XKIRO_API_KEY="sk-xkiro-test",
        HINAA_XKIRO_ENABLED=True,
        ADAPTIONLABS_API_KEY="pt-test-key",
        ADAPTIONLABS_BASE_URL="https://api.prod.adaptionlabs.ai/api/v1",
        DATABRICKS_API_KEY="dapi-test-key",
        DATABRICKS_BASE_URL="https://dbc-example.cloud.databricks.com",
        HINAA_ENABLED_PROVIDERS="xkiro,adaptionlabs,databricks",
        _env_file=None,
    )
    assert settings.active_databricks_base_url == "https://dbc-example.cloud.databricks.com/serving-endpoints"

    # Adaption Labs routes DeepSeek flash & SEA-LION cleanly even when default primary is xkiro
    m1, mod1, _ = resolve_user_facing_primary(None, "deepseek-v4.1-flash-1017", settings, lambda *_: None)
    assert (m1, mod1) == ("adaptionlabs", "deepseek-v4.1-flash-1017")
    m1b, mod1b, _ = resolve_user_facing_primary("xkiro", "deepseek-v4.1-flash-1017", settings, lambda *_: None)
    assert (m1b, mod1b) == ("adaptionlabs", "deepseek-v4.1-flash-1017")
    m2, mod2, _ = resolve_user_facing_primary(None, "qwen-SEA-LION-v5-397b-a17b-plus", settings, lambda *_: None)
    assert (m2, mod2) == ("adaptionlabs", "qwen-SEA-LION-v5-397b-a17b-plus")

    # Databricks routes trial foundation models cleanly
    m3, mod3, _ = resolve_user_facing_primary(None, "databricks-gpt-oss-120b", settings, lambda *_: None)
    assert (m3, mod3) == ("databricks", "databricks-gpt-oss-120b")
    m4, mod4, _ = resolve_user_facing_primary("databricks", "databricks-llama-4-maverick", settings, lambda *_: None)
    assert (m4, mod4) == ("databricks", "databricks-llama-4-maverick")

    # Full non-Anthropic xKiro catalog routes cleanly
    m5, mod5, _ = resolve_user_facing_primary(None, "x-ai/grok-4.7", settings, lambda *_: None)
    assert (m5, mod5) == ("xkiro", "x-ai/grok-4.7")

    # filter_user_facing_candidates MUST preserve approved adaptionlabs & databricks candidates
    assert filter_user_facing_candidates([("adaptionlabs", "deepseek-v4.1-flash-1017")], settings=settings) == [
        ("adaptionlabs", "deepseek-v4.1-flash-1017")
    ]
    assert filter_user_facing_candidates([("adaptionlabs", "qwen-SEA-LION-v5-397b-a17b-plus")], settings=settings) == [
        ("adaptionlabs", "qwen-SEA-LION-v5-397b-a17b-plus")
    ]
    assert filter_user_facing_candidates([("databricks", "databricks-gpt-oss-120b")], settings=settings) == [
        ("databricks", "databricks-gpt-oss-120b")
    ]
    assert filter_user_facing_candidates([("adaptionlabs", "bad-abliterated-free")], settings=settings) == []

    # Hard-denylisted & anthropic/* on xKiro remain strictly blocked
    with pytest.raises(HinaaError) as bad_free:
        resolve_user_facing_primary("adaptionlabs", "deepseek-v4.1:free", settings, lambda *_: None)
    assert bad_free.value.code == "MODEL_DENYLISTED"
    with pytest.raises(HinaaError) as bad_anth:
        resolve_user_facing_primary("xkiro", "anthropic/claude-opus-4", settings, lambda *_: None)
    assert bad_anth.value.code == "XKIRO_ANTHROPIC_BLOCKED"

    # Stage2AdapterState does not mark approved adaptionlabs / databricks / xkiro catalog replies unapproved
    for prov, mod in (
        ("adaptionlabs", "deepseek-v4.1-flash-1017"),
        ("databricks", "databricks-gpt-oss-120b"),
        ("xkiro", "x-ai/grok-4.7"),
    ):
        st = Stage2AdapterState(
            run_id="r-test",
            requested_model=mod,
            requested_provider=prov,
            reasoning_effort="medium",
            title="Test",
            approved_models={"openai/gpt-6.2-sol"},
        )
        assert st._is_unapproved_model(mod) is False
    # Hard denylist still flagged unapproved even on adaptionlabs
    st_bad = Stage2AdapterState(
        run_id="r-bad",
        requested_model="kimi-abliterated-free",
        requested_provider="adaptionlabs",
        reasoning_effort="medium",
        title="Test",
        approved_models={"openai/gpt-6.2-sol"},
    )
    assert st_bad._is_unapproved_model("kimi-abliterated-free") is True


def test_databricks_without_base_url_fails_clearly() -> None:
    settings = Settings(
        PRIMARY_PROVIDER="xkiro",
        PRIMARY_MODEL="openai/gpt-6.2-sol",
        XKIRO_API_KEY="sk-xkiro-test",
        HINAA_XKIRO_ENABLED=True,
        DATABRICKS_API_KEY="dapi-test-key",
        DATABRICKS_BASE_URL="",
        HINAA_ENABLED_PROVIDERS="xkiro,databricks",
        _env_file=None,
    )
    assert settings.databricks_token_present is True
    assert settings.databricks_configured is False
    with pytest.raises(HinaaError) as exc_info:
        resolve_user_facing_primary("databricks", "databricks-gpt-oss-120b", settings, lambda *_: None)
    assert exc_info.value.code == "PROVIDER_UNAVAILABLE"


@pytest.mark.asyncio
async def test_adaptionlabs_omits_reasoning_effort_and_retries_on_400() -> None:
    import json
    import httpx
    from hinaa_api.providers.openai_llm import OpenAILLMProvider

    seen_payloads: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        seen_payloads.append(body)
        if "reasoning_effort" in body:
            return httpx.Response(400, json={"error": {"message": "unsupported reasoning_effort"}})
        return httpx.Response(
            200,
            json={
                "model": body.get("model"),
                "choices": [{"message": {"content": '{"thought":"ok","plan":[],"calls":[],"done":true,"final":"hi"}'}}],
            },
        )

    transport = httpx.MockTransport(handler)
    orig_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_client(*args, **kwargs)

    from unittest.mock import patch

    p = OpenAILLMProvider(
        "pt-test",
        "deepseek-v4.1-flash-1017",
        base_url="https://api.prod.adaptionlabs.ai/api/v1",
        provider_id="adaptionlabs",
    )
    with patch("hinaa_api.providers.openai_llm.httpx.AsyncClient", side_effect=patched_client):
        out = await p.complete_raw_agentic(
            system_prompt="Reply JSON.",
            user_prompt="hi",
            max_tokens=1024,
            reasoning_effort="medium",
        )
    assert '"done":true' in out
    assert len(seen_payloads) == 1
    assert "reasoning_effort" not in seen_payloads[0]

