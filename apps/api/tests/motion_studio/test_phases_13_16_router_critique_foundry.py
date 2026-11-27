"""Phases 13-16 tests: Planner routing, Foundry motion-spec synergy, SelfCritique grounding, and Studio HTTP API."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from hinaa_api.agent.planner import AgentPlanner
from hinaa_api.agent.self_critique import SelfCritiqueEngine
from hinaa_api.agent.state import AgentGoal
from hinaa_api.config import Settings
from hinaa_api.foundry.service import FoundryService
from hinaa_api.main import create_app
from hinaa_api.motion_studio import MediaVault, MotionComposition
from hinaa_api.tools.intent_gate import sanction_tools


def test_phase13_one_shot_planner_and_intent_gate_routing() -> None:
    planner = AgentPlanner()
    motion_steps = planner.create_plan(AgentGoal(user_id="u1", text="Create a kinetic typography promo reel for SORA 8s"))
    assert len(motion_steps) == 1
    assert motion_steps[0].skill_id == "render_code_animation"
    assert motion_steps[0].parameters["creative_brief"]

    site_steps = planner.create_plan(AgentGoal(user_id="u1", text="Design a modern website storefront for SORA"))
    assert len(site_steps) == 1
    assert site_steps[0].skill_id == "design_website"

    s = sanction_tools("Render a 6s sakura landscape 16:9 kinetic typography animation in code")
    assert "render_code_animation" in s.allowed
    params = s.parameters["render_code_animation"]
    assert params["aspect"] == "16:9"
    assert params["palette"] == "sakura"
    assert params["creative_brief"]


def test_phase15_self_critique_catches_fabricated_lufs_and_assets() -> None:
    engine = SelfCritiqueEngine()
    fabricated = engine.evaluate(
        "Status of my render?",
        "Rendered AAC 2ch at -14.0 LUFS at /v1/creative/assets/asset-fake123/download",
        context_facts=["no audio stream", "0 bytes"],
    )
    assert fabricated.grounding_score < 0.6
    assert fabricated.passed is False
    assert any("LUFS" in fb or "asset" in fb for fb in fabricated.feedback)

    grounded = engine.evaluate(
        "Status of my render?",
        "Rendered 1080x1920 H264 MP4 AAC 2ch at -13.99 LUFS (/v1/creative/assets/asset-ok1/download).",
        context_facts=[
            "Rendered 1080x1920 H264 MP4; audio AAC 2ch (-13.99 LUFS)",
            "/v1/creative/assets/asset-ok1/download",
        ],
    )
    assert grounded.grounding_score == 1.0
    assert grounded.passed is True


def test_phase14_and_16_foundry_synergy_and_motion_studio_router(tmp_path: Path, monkeypatch) -> None:
    import hinaa_api.foundry.service as foundry_mod
    import hinaa_api.motion_studio.vault as vault_mod

    monkeypatch.setattr(foundry_mod, "_FOUNDRY_SINGLETON", FoundryService(db_path=tmp_path / "foundry.db"))
    monkeypatch.setattr(vault_mod, "_VAULT_SINGLETON", MediaVault(db_path=tmp_path / "vault.db"))

    app = create_app(Settings(_env_file=None, provider_mode="mock"))
    with TestClient(app) as client:
        # 1. Capabilities
        caps = client.get("/api/v1/motion-studio/capabilities")
        assert caps.status_code == 200
        cdata = caps.json()
        assert cdata["versions"] == [1, 2]
        assert "scale_blur_in" in cdata["motions"]
        assert "bounceOut" in cdata["easings"]

        # 2. Validate + Auto-repair
        val_res = client.post(
            "/api/v1/motion-studio/validate",
            json={
                "auto_repair": True,
                "composition_json": {
                    "version": 2,
                    "scenes": [
                        {
                            "duration": 55.0,
                            "layers": [{"kind": "text", "text": "AUTO FIX", "keyframes": [{"time": 0, "scale": 0.01}]}],
                        },
                        {"duration": 55.0, "layers": [{"kind": "text", "text": "SCENE TWO"}]},
                    ],
                },
            },
        )
        assert val_res.status_code == 200
        vdata = val_res.json()
        assert vdata["valid"] is True
        assert vdata["repaired"] is True
        assert vdata["duration_s"] <= 90.0

        # 3. Deterministic brief planner + preview HTML
        plan_res = client.post(
            "/api/v1/motion-studio/plan",
            json={
                "brief": "Scene 1: SORA DROP; Scene 2: OBSIDIAN EDGE 6s",
                "aspect": "9:16",
                "palette": "obsidian",
                "bpm": 128.0,
            },
        )
        assert plan_res.status_code == 200
        pdata = plan_res.json()
        assert "<!doctype html>" in pdata["preview_html"]
        MotionComposition.model_validate(pdata["composition"])

        # 4. Vault starts strictly unconfigured & empty
        vault_res = client.get("/api/v1/motion-studio/vault")
        assert vault_res.status_code == 200
        assert vault_res.json()["roots_configured"] == []
        assert vault_res.json()["assets"] == []

        # 5. Foundry -> Motion Composition Export
        site_res = client.post(
            "/api/v1/foundry/sites",
            json={"brief": "Kurogane Motion Studio in Tokyo", "palette": "violet"},
        )
        assert site_res.status_code == 200
        site_id = site_res.json()["site_id"]
        ms_res = client.get(f"/api/v1/foundry/sites/{site_id}/motion-spec?aspect=16:9")
        assert ms_res.status_code == 200
        ms = ms_res.json()
        assert ms["palette"] == "violet"
        assert ms["width"] == 1920 and ms["height"] == 1080
        MotionComposition.model_validate(ms["composition"])
