"""Stage 0 storage & Stage 1A/1B/1C lockdown verification tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.errors import HinaaError
from hinaa_api.main import create_app
from hinaa_api.ops.setup import cors_settings
from hinaa_api.routing_policy import (
    PRIMARY_XKIRO_MODEL,
    PRIMARY_XKIRO_PROVIDER,
    assert_non_flash_luna_reply,
    is_denylisted_model,
    is_xkiro_blocked_model,
    filter_user_facing_candidates,
    resolve_user_facing_primary,
    validate_boot_routing_policy,
)
from hinaa_api.services import ConversationService, ProviderRouter


@pytest.mark.parametrize(
    "bad_model",
    [
        "kimi-k3.1-pro-abliterated-free",
        "model-uncensored",
        "refuseless-pro",
        "jailbreak-v2",
        "qwen/qwen3.8-max:free",
        "claude-sonnet-4-6-free",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gpt-4o-mini",
        "gpt-5-nano",
    ],
)
def test_denylist_blocks_boot_on_primary_model(bad_model: str) -> None:
    with pytest.raises(RuntimeError, match="Boot blocked"):
        Settings(PRIMARY_MODEL=bad_model, _env_file=None)


def test_denylist_blocks_boot_on_refuseless_provider() -> None:
    with pytest.raises(RuntimeError, match="Boot blocked"):
        Settings(PRIMARY_PROVIDER="refuseless", _env_file=None)


def test_xkiro_blocks_anthropic_models_and_allows_gpt_62_sol() -> None:
    assert is_xkiro_blocked_model("anthropic/claude-opus-4.5") is True
    assert is_xkiro_blocked_model("anthropic/claude-sonnet-4-6") is True
    assert is_xkiro_blocked_model("openai/gpt-6.2-sol") is False
    assert is_denylisted_model("openai/gpt-6.2-sol") is False

    settings = Settings(
        PRIMARY_PROVIDER="xkiro",
        PRIMARY_MODEL="openai/gpt-6.2-sol",
        HINAA_PROVIDER_MODE="xkiro",
        HINAA_ENABLED_PROVIDERS="xkiro",
        HINAA_XKIRO_ENABLED=True,
        XKIRO_API_KEY="sk-xkiro-test",
        XKIRO_MODEL="openai/gpt-6.2-sol",
        XKIRO_ALLOWED_MODELS="openai/gpt-6.2-sol",
        _env_file=None,
    )
    prov, mod, fallbacks = validate_boot_routing_policy(settings)
    assert prov == PRIMARY_XKIRO_PROVIDER
    assert mod == PRIMARY_XKIRO_MODEL
    assert fallbacks == []

    svc = ConversationService(settings=settings)
    mode, resolved, note = resolve_user_facing_primary("auto", None, settings, svc._brain_model)
    assert mode == "xkiro"
    assert resolved == "openai/gpt-6.2-sol"
    assert note and "via xKiro proxy" in note

    with pytest.raises(HinaaError) as exc:
        resolve_user_facing_primary("xkiro", "anthropic/claude-sonnet-4-6", settings, svc._brain_model)
    assert exc.value.code == "XKIRO_ANTHROPIC_BLOCKED"

    with pytest.raises(HinaaError) as exc2:
        assert_non_flash_luna_reply("xkiro", "anthropic/claude-sonnet-4-6", settings=settings)
    assert exc2.value.code == "XKIRO_ANTHROPIC_BLOCKED"

    with pytest.raises(ValueError, match="prohibited on xKiro"):
        settings.resolve_xkiro_model("anthropic/claude-sonnet-4-6")


def test_explicit_xkiro_chat_keeps_model_when_primary_is_gemini() -> None:
    from hinaa_api.routers.chat_v2_router import ChatV2Request, _build_turn_request

    settings = Settings(
        PRIMARY_PROVIDER="gemini",
        PRIMARY_MODEL="gemini-4-hydrogen",
        HINAA_PROVIDER_MODE="real",
        HINAA_ENABLED_PROVIDERS="gemini,xkiro",
        HINAA_XKIRO_ENABLED=True,
        XKIRO_API_KEY="sk-xkiro-test",
        _env_file=None,
    )
    body = ChatV2Request(
        providerMode="xkiro", model="x-ai/grok-4.7", message="Hey Hina", depth="fast",
    )
    request, mode, model, _ = _build_turn_request(body, settings=settings, user_id=None)
    assert (mode, model) == ("xkiro", "x-ai/grok-4.7")
    assert (request.providerMode, request.brainModel) == (mode, model)
    assert request.agenticMode is False
    candidates = [(mode, model), (mode, "x-ai/grok-4.5")]
    assert filter_user_facing_candidates(candidates, settings=settings) == []
    assert filter_user_facing_candidates(
        candidates, settings=settings, explicit_xkiro_model=model,
    ) == [(mode, model)]


def test_standalone_greeting_skips_remote_chat_even_in_goal_mode() -> None:
    import asyncio
    import json

    from hinaa_api.models import TurnRequest
    from hinaa_api.services import _instant_greeting

    async def collect():
        service = ConversationService(settings=Settings(_env_file=None))
        request = TurnRequest(sessionId="greeting-smoke", text="HEY HINA!", providerMode="xkiro", agenticMode=True)
        return [json.loads(chunk) async for chunk in service.stream_turn(request, "greeting-smoke")]

    events = asyncio.run(collect())
    assert [event["type"] for event in events] == ["text.delta", "plan", "usage", "run.completed"]
    assert _instant_greeting("Hey Hina, fix the bug", "hinaa") is None


def test_optional_first_party_anthropic_provider_disabled_by_default() -> None:
    settings = Settings(
        PRIMARY_PROVIDER="xkiro",
        PRIMARY_MODEL="openai/gpt-6.2-sol",
        HINAA_PROVIDER_MODE="xkiro",
        HINAA_ENABLED_PROVIDERS="xkiro",
        HINAA_XKIRO_ENABLED=True,
        XKIRO_API_KEY="sk-xkiro-test",
        _env_file=None,
    )
    assert settings.anthropic_direct_enabled is False
    assert settings.anthropic_direct_configured is False
    router = ProviderRouter(settings)
    with pytest.raises(HinaaError) as exc:
        router.llm("anthropic", "claude-sonnet-4-6")
    assert exc.value.code == "PROVIDER_DISABLED"


def test_cors_explicit_origins_include_5174_and_5175() -> None:
    settings = Settings(_env_file=None)
    cors = cors_settings(settings)
    origins = cors["allow_origins"]
    assert isinstance(origins, list)
    assert "*" not in origins
    assert "http://localhost:5174" in origins
    assert "http://localhost:5175" in origins


def test_web_v2_storage_endpoints_roundtrip(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HINAA_WEB_V2_STORAGE_DIR", str(tmp_path))
    settings = Settings(
        PRIMARY_PROVIDER="xkiro",
        PRIMARY_MODEL="openai/gpt-6.2-sol",
        HINAA_PROVIDER_MODE="xkiro",
        HINAA_ENABLED_PROVIDERS="xkiro",
        HINAA_XKIRO_ENABLED=True,
        XKIRO_API_KEY="sk-xkiro-test",
        _env_file=None,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        # Providers advertise xkiro as primary with via-xkiro-proxy and anthropic disabled
        prov_res = client.get("/api/v1/providers")
        assert prov_res.status_code == 200
        providers = {p["id"]: p for p in prov_res.json()}
        assert "primary" in providers["xkiro"]["capabilities"]
        assert "via-xkiro-proxy" in providers["xkiro"]["capabilities"]
        assert providers["anthropic"]["state"] == "disabled"

        # Cinema favorites CRUD
        r1 = client.post("/api/v1/storage/cinema/favorites", json={"resource_id": "t:dissolve", "kind": "transition"})
        assert r1.status_code == 200
        r2 = client.get("/api/v1/storage/cinema/favorites")
        assert [x["resource_id"] for x in r2.json()["items"]] == ["t:dissolve"]
        r3 = client.delete("/api/v1/storage/cinema/favorites/t:dissolve")
        assert r3.status_code == 200 and r3.json()["deleted"] == 1

        # Cinema presets CRUD
        p1 = client.post("/api/v1/storage/cinema/presets", json={"kind": "title", "name": "Noir Card", "data": {"font": "display"}})
        assert p1.status_code == 200
        pid = p1.json()["item"]["id"]
        p2 = client.get("/api/v1/storage/cinema/presets")
        assert len(p2.json()["items"]) == 1
        p3 = client.delete(f"/api/v1/storage/cinema/presets/{pid}")
        assert p3.status_code == 200 and p3.json()["deleted"] == 1

        # Canvas runs CRUD
        c1 = client.post("/api/v1/storage/canvas/runs", json={"workflow": "Test Flow", "trigger": "manual", "status": "running"})
        assert c1.status_code == 200
        rid = c1.json()["item"]["id"]
        c2 = client.patch(f"/api/v1/storage/canvas/runs/{rid}", json={"status": "success", "steps": [{"id": "n1", "status": "success"}]})
        assert c2.status_code == 200 and c2.json()["item"]["status"] == "success"
        c3 = client.get("/api/v1/storage/canvas/runs")
        assert len(c3.json()["items"]) == 1
        c4 = client.delete(f"/api/v1/storage/canvas/runs/{rid}")
        assert c4.status_code == 200 and c4.json()["deleted"] == 1
