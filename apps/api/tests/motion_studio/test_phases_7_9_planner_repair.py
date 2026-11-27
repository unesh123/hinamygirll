"""Phases 7-9 tests: v2 repair strategies, single-pass brief planner, and code_animation_tool bridge."""
from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

import pytest

from hinaa_api.agent.fingerprint import errors_from_exception
from hinaa_api.agent.loop import AgentLoop
from hinaa_api.agent.repair import REPAIRS
from hinaa_api.motion_studio import MotionComposition, plan_composition_from_brief
from hinaa_api.tools.code_animation_tool import (
    RenderCodeAnimationParams,
    render_code_animation_handler,
)
from hinaa_api.tools.motion_video_tool import MotionVideoParams


def _has_render_toolchain() -> bool:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return False
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            configured = os.environ.get("HINAA_CHROMIUM_EXECUTABLE", "")
            return Path(configured or pw.chromium.executable_path).is_file()
    except Exception:
        return False


def test_agent_loop_auto_repairs_broken_v2_composition() -> None:
    class _Result:
        def __init__(self, ok: bool, errors=None, value=None):
            self.ok = ok
            self.errors = errors or []
            self.value = value

    def validate_v2(payload):
        try:
            comp = MotionComposition.model_validate(payload)
            return _Result(True, value=comp)
        except Exception as exc:
            return _Result(False, errors=errors_from_exception(exc))

    broken = {
        "version": 2,
        "scenes": [
            {
                "duration": 60.0,
                "layers": [
                    {
                        "kind": "text",
                        "text": "Broken V2",
                        "x": 0.02,
                        "start": 10.0,
                        "end": 75.0,
                        "text_effect": {"gradient": ["#38bdf8"]},
                        "keyframes": [{"time": 0.0, "scale": 0.01}, {"time": 80.0, "scale": 1.0}],
                    }
                ],
            },
            {
                "duration": 50.0,
                "layers": [{"kind": "text", "text": "Scene 2"}],
            },
        ],
        "accents": [0.5, 120.0],
    }
    loop = AgentLoop(validate_v2, lambda _t: broken, REPAIRS, max_attempts=8)
    out = loop.run("repair-v2")
    assert out.ok is True
    assert out.value.duration <= 90.0
    assert out.value.scenes[0].layers[0].keyframes[0].scale >= 0.05
    assert len(out.value.scenes[0].layers[0].text_effect.gradient or []) == 2


def test_plan_composition_from_brief_respects_aspect_palette_and_safe_zones() -> None:
    comp, meta = plan_composition_from_brief(
        "Scene 1: SORA LAUNCH; Scene 2: KATANA BLADE; Scene 3: SHOP DROPS NOW 12s",
        aspect="16:9",
        palette="sakura",
        accents=[0.5, 2.0, 4.5, 8.0],
        bpm=128.0,
        downbeats=[0.0, 4.0, 8.0],
    )
    assert comp.version == 2
    assert len(comp.scenes) == 3
    assert meta["width"] == 1920 and meta["height"] == 1080
    assert meta["palette"] == "sakura"
    assert meta["warnings"] == []
    assert comp.duration == pytest.approx(12.0, abs=0.1)


def test_motion_video_params_accepts_palette_theme_alias() -> None:
    mv = MotionVideoParams.model_validate(
        {"title": "Cyber Reel", "palette": "emerald", "scenes": ["Hook Drop", "Finale"]}
    )
    assert mv.palette == "emerald"
    assert mv.scenes[0].accent == "#10b981"


@pytest.mark.asyncio
async def test_render_code_animation_single_shot_creative_brief_e2e(monkeypatch, tmp_path: Path) -> None:
    if not await asyncio.to_thread(_has_render_toolchain):
        pytest.skip("Chromium + FFmpeg required")
    from hinaa_api.creative.assets.manager import CreativeAssetManager

    mgr = CreativeAssetManager(tmp_path / "assets")
    monkeypatch.setattr("hinaa_api.tools.code_animation_tool.creative_asset_manager", mgr)

    res = await render_code_animation_handler(
        RenderCodeAnimationParams(
            title="Brief Auto Reel",
            creative_brief="Scene 1: HINA STUDIO; Scene 2: ONE SHOT BUILD 1.6s",
            aspect="1:1",
            palette="obsidian",
            preview=True,
            fps=12,
            audio_preset="none",
            workspace_root=str(tmp_path),
        )
    )
    assert res["status"] == "success"
    assert res["renderer"] == "hina_motion_studio_local"
    assert res["receipt"]["width"] == 480 and res["receipt"]["height"] == 480
    preview_html = (tmp_path / res["source_project"]["html"]).read_text(encoding="utf-8")
    assert '<canvas id="motion" width="1080" height="1080">' in preview_html
    assert res["receipt"]["warnings"] == []
    assert Path(res["disk_path"]).stat().st_size > 5000


def test_plan_composition_from_brief_strips_directorial_prose_and_scene_watermarks() -> None:
    prose_brief = (
        "High-end 9:16 kinetic typography music-video edit, exactly 9 seconds, dense motion graphics "
        "with massive readable typography. Avoid all corporate filler phrases and avoid the literal words 'VIOLET // SCENE'. "
        "1) STAY CLOSE zooms and slams in with huge tracking; "
        "2) I'M HERE explodes as the hero with per-glyph stagger and scale punch; "
        "3) WHEN THE WORLD GOES QUIET spans across three bold stacked lines with 3D tilt; "
        "4) HINAA fills the center with glowing rings and scanlines; "
        "5) HINAA resolves with a violet bloom and tiny 'signal received' lockup."
    )
    comp, meta = plan_composition_from_brief(
        prose_brief,
        aspect="9:16",
        palette="violet",
        duration_seconds=9.0,
    )
    all_texts = [
        layer.text
        for scene in comp.scenes
        for layer in scene.layers
        if layer.kind == "text"
    ]
    joined = " | ".join(all_texts)
    assert "HIGH-END" not in joined
    assert "EXPLODES AT THE HERO" not in joined
    assert "EXPLODES AS THE HERO" not in joined
    assert "FILLS THE CENTER" not in joined
    assert "VIOLET // SCENE" not in joined
    assert "STAY CLOSE" in joined
    assert "I'M HERE" in joined
    assert "WHEN THE WORLD GOES QUIET" in joined
    assert "HINAA" in joined
    assert "SIGNAL RECEIVED" in joined
    assert any(l.kind == "ring" for s in comp.scenes for l in s.layers)
    assert any(s.scanlines is not None for s in comp.scenes)
    assert any(s.chromatic_aberration > 0 for s in comp.scenes)
    assert meta["warnings"] == []
