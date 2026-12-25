"""Regression tests for Project Infinity Phase 2: path, model honesty, & capabilities."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from hinaa_api.agent.coding_agent import CodePatch, apply_code_patch
from hinaa_api.artifacts.packager import ArchivePackager, ArchiveSecurityError
from hinaa_api.coding.project_engine import AutonomousProjectEngine
from hinaa_api.cognitive.resilient_router import ResilientProviderRouter, TaskProfile
from hinaa_api.config import Settings
from hinaa_api.creative.assets.manager import CreativeAssetManager
from hinaa_api.main import create_app
from hinaa_api.models import TurnRequest
from hinaa_api.prompts.turn_prompt import build_turn_prompt
from hinaa_api.providers.openai_llm import OpenAILLMProvider


def test_path_containment_blocks_sibling_prefix_escapes(tmp_path: Path) -> None:
    """Verify sibling directories sharing a string prefix cannot escape workspace bounds."""
    workspace = tmp_path / "ws"
    sibling = tmp_path / "ws_evil"
    workspace.mkdir()
    sibling.mkdir()
    secret_file = sibling / "secret.txt"
    secret_file.write_text("do not edit", encoding="utf-8")

    # 1. coding_agent.apply_code_patch
    patch_res = apply_code_patch(
        str(workspace),
        CodePatch(
            file_path="../ws_evil/secret.txt",
            target_content="do not edit",
            replacement_content="pwned",
        ),
    )
    assert patch_res.success is False
    assert "escapes workspace root" in (patch_res.error or "")
    assert secret_file.read_text(encoding="utf-8") == "do not edit"

    # 2. artifacts.packager.ArchivePackager.safe_extract (Zip Slip sibling)
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        zf.writestr("../ws_evil/pwn.txt", "zipslip")
    with pytest.raises(ArchiveSecurityError):
        ArchivePackager().safe_extract(zip_buf.getvalue(), workspace)
    assert not (sibling / "pwn.txt").exists()

    # 3. coding.project_engine.AutonomousProjectEngine._resolve_safe_path
    engine = AutonomousProjectEngine(workspaces_root=tmp_path / "projects_root")
    with pytest.raises(PermissionError):
        engine._resolve_safe_path(workspace, "../ws_evil/secret.txt")

    # 4. creative.assets.manager.CreativeAssetManager._meta_path
    assets_root = tmp_path / "assets"
    asset_sibling = tmp_path / "assets_evil"
    assets_root.mkdir()
    asset_sibling.mkdir()
    mgr = CreativeAssetManager(storage_root=assets_root)
    assert mgr._meta_path("../assets_evil", "item") is None


@pytest.mark.asyncio
async def test_openai_llm_reports_honest_observed_model_on_gateway_swap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If an OpenAI-compatible gateway swaps the model field, expose resolvedModel truthfully."""
    chunk1 = json.dumps(
        {
            "id": "1",
            "model": "MiniMax-M2.7",
            "choices": [{"delta": {"content": "Real text answer."}, "finish_reason": None}],
        }
    ).encode()
    chunk2 = json.dumps(
        {
            "id": "1",
            "model": "MiniMax-M2.7",
            "choices": [{"delta": {}, "finish_reason": "stop"}],
        }
    ).encode()
    sse_body = b"data: " + chunk1 + b"\n\ndata: " + chunk2 + b"\n\ndata: [DONE]\n\n"
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse_body,
        )
    )
    client = httpx.AsyncClient(transport=transport)
    monkeypatch.setattr("hinaa_api.providers.openai_llm._pooled_client", lambda: client)

    provider = OpenAILLMProvider(
        key="sk-custom-key",
        model="claude-sonnet",
        base_url="https://seekai.example/v1/chat/completions",
        provider_id="seekai",
    )
    prompt = build_turn_prompt(
        request=TurnRequest(sessionId="s_swap", text="Hi", providerMode="seekai"),
        history=(),
        settings=Settings(
            environment="development",
            auth_mode="dev",
            database_url="sqlite:///:memory:",
            _env_file=None,
        ),
        interaction_mode="realtime",
    )
    chunks: list[str] = []

    async def emit(chunk: str) -> None:
        chunks.append(chunk)

    res = await provider.create_live_plan("Hi", "hinaa", "en-US", (), emit, prompt)
    assert res.value.requestedModel == "claude-sonnet"
    assert res.value.resolvedModel == "MiniMax-M2.7"
    assert res.provider == "seekai:MiniMax-M2.7"
    assert provider.model == "MiniMax-M2.7"


def test_resilient_router_and_provider_capabilities_endpoint(tmp_path: Path) -> None:
    """ResilientRouter covers live custom gateways and /v1/providers/capabilities is non-secret."""
    router = ResilientProviderRouter()
    for _ in range(3):
        router.record_failure("claude", RuntimeError("insufficient_balance"))
    chain = router.rank_providers(TaskProfile(complexity=0.8, needs_tools=True))
    assert "coarena" in chain and "xkiro" in chain and "toptools" in chain
    assert chain.index("xkiro") < chain.index("cantrust")

    settings = Settings(
        environment="development",
        auth_mode="dev",
        database_url=f"sqlite:///{tmp_path}/cap.db",
        persistence_enabled=False,
        xkiro_enabled=True,
        xkiro_api_key="sk-secret-xkiro-do-not-leak",
        coarena_api_key="sk-secret-coarena-do-not-leak",
        gemini_api_key="AIzaSySecretDoNotLeak1234567890",
        _env_file=None,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        unauth = client.get("/v1/providers/capabilities", headers={"cf-ray": "public-edge"})
        assert unauth.status_code == 401

        resp = client.get(
            "/v1/providers/capabilities",
            headers={"X-HINAA-Dev-User": "owner-u1", "host": "127.0.0.1:8000"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["officialOpenAiRequired"] is False
        by_id = {p["id"]: p for p in body["providers"]}
        assert by_id["real"]["capabilities"]["functionCalling"] is True
        assert by_id["coarena"]["configured"] is True
        assert by_id["xkiro"]["configured"] is True
        assert by_id["cantrust"]["capabilities"]["functionCalling"] is False
        assert "do-not-leak" not in resp.text.lower()
        assert "donotleak" not in resp.text.lower()
