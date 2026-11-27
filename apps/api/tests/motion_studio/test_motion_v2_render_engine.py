"""Phases 2-4 verification: v2 stage.js easings, glyph FX, 3D transforms, poly/particles, and post-FX."""
from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from hinaa_api.motion_studio import MotionComposition, compile_composition
from hinaa_api.tools.code_animation_tool import (
    RenderCodeAnimationParams,
    render_code_animation_handler,
)


def _has_chromium() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            configured = os.environ.get("HINAA_CHROMIUM_EXECUTABLE", "")
            return Path(configured or pw.chromium.executable_path).is_file()
    except Exception:
        return False


def _render_single_frame_png(html_path: Path, out_png: Path, time_sec: float, w: int = 360, h: int = 640) -> list[str]:
    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    with sync_playwright() as pw:
        configured = os.environ.get("HINAA_CHROMIUM_EXECUTABLE", "").strip()
        exe = configured or pw.chromium.executable_path
        browser = pw.chromium.launch(headless=True, executable_path=exe)
        try:
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(html_path.as_uri(), wait_until="load", timeout=15000)
            page.evaluate(f"async () => {{ await window.__motionReady; await window.setAnimationTime({time_sec}); }}")
            page.screenshot(path=str(out_png), type="png")
        finally:
            browser.close()
    return errors


def test_v2_canvas_stage_determinism_particles_poly_3d_glyphs_postfx(tmp_path: Path) -> None:
    if not _has_chromium():
        pytest.skip("Playwright Chromium required")

    comp = MotionComposition(
        version=2,
        fps=24,
        accents=[0.4, 1.2],
        scenes=[
            {
                "duration": 2.0,
                "background": "#080d1a",
                "accent": "#22d3ee",
                "camera": "orbit",
                "camera_amount": 0.1,
                "camera_parallax": 0.25,
                "atmosphere": "bokeh",
                "vignette": 0.35,
                "chromatic_aberration": 3.0,
                "letterbox": 0.08,
                "grain": {"amount": 0.14, "size": 1.6, "colored": True},
                "scanlines": {"opacity": 0.1, "spacing_px": 4},
                "motion_blur": {"enabled": True, "shutter_angle": 180.0, "samples": 3},
                "layers": [
                    {
                        "kind": "particles",
                        "particle_count": 36,
                        "particle_preset": "sakura",
                        "color": "#f472b6",
                    },
                    {
                        "kind": "poly",
                        "points": [[0.2, 0.2], [0.8, 0.2], [0.5, 0.35]],
                        "color": "#22d3ee",
                        "outline": True,
                        "stroke": "#38bdf8",
                    },
                    {
                        "kind": "text",
                        "text": "नमस्ते HINA V2",
                        "x": 0.5,
                        "y": 0.42,
                        "size": 0.1,
                        "motion": "scale_blur_in",
                        "per_glyph": {"mode": "elastic", "by": "word", "stagger_s": 0.08, "random_order": True},
                        "transform_3d": {"rx": 10.0, "ry": -8.0, "rz": 4.0, "perspective": 900.0},
                        "text_effect": {
                            "outline_color": "#020617",
                            "outline_width": 3.0,
                            "shadow_color": "#22d3ee",
                            "shadow_blur": 12.0,
                            "gradient": ["#38bdf8", "#f472b6"],
                        },
                        "keyframes": [
                            {"time": 0.0, "scale": 0.8, "ease": "bounceOut"},
                            {"time": 1.0, "scale": 1.05, "ease": "backOut"},
                        ],
                    },
                    {
                        "kind": "text",
                        "text": "BLINDS & SLICE",
                        "x": 0.5,
                        "y": 0.62,
                        "size": 0.06,
                        "motion": "blinds",
                    },
                ],
            }
        ],
    )
    html_doc = compile_composition(comp, tmp_path, 360, 640)
    html_file = tmp_path / "v2_stage.html"
    html_file.write_text(html_doc, encoding="utf-8")

    png_a1 = tmp_path / "f_a1.png"
    png_a2 = tmp_path / "f_a2.png"
    png_b = tmp_path / "f_b.png"
    errs_a1 = _render_single_frame_png(html_file, png_a1, 0.45)
    errs_a2 = _render_single_frame_png(html_file, png_a2, 0.45)
    errs_b = _render_single_frame_png(html_file, png_b, 1.35)

    assert errs_a1 == []
    assert errs_a2 == []
    assert errs_b == []

    arr_a1 = np.asarray(Image.open(png_a1).convert("RGB"))
    arr_a2 = np.asarray(Image.open(png_a2).convert("RGB"))
    arr_b = np.asarray(Image.open(png_b).convert("RGB"))

    # Exact timestamp must be deterministic and frames over time must evolve clearly
    assert np.array_equal(arr_a1, arr_a2)
    assert float(np.abs(arr_a1.astype(np.float32) - arr_b.astype(np.float32)).mean()) > 1.0
    # Top/bottom letterbox bars must remain dark black
    assert float(arr_a1[:12].mean()) < 4.0
    assert float(arr_a1[-12:].mean()) < 4.0


@pytest.mark.parametrize(
    "motion,atmosphere,preset",
    [
        ("flip_up", "rain", "sparks"),
        ("slice_in", "stars", "confetti"),
        ("wave_in", "grid", "snow"),
    ],
)
def test_v2_all_motions_and_atmospheres_render_cleanly(tmp_path: Path, motion: str, atmosphere: str, preset: str) -> None:
    if not _has_chromium():
        pytest.skip("Playwright Chromium required")
    comp = MotionComposition(
        version=2,
        scenes=[
            {
                "duration": 1.2,
                "atmosphere": atmosphere,
                "layers": [
                    {"kind": "particles", "particle_preset": preset, "particle_count": 20},
                    {"kind": "text", "text": f"{motion.upper()} TEST", "motion": motion, "y": 0.5},
                ],
            }
        ],
    )
    html_file = tmp_path / f"{motion}.html"
    html_file.write_text(compile_composition(comp, tmp_path, 360, 640), encoding="utf-8")
    out_png = tmp_path / f"{motion}.png"
    errs = _render_single_frame_png(html_file, out_png, 0.55)
    assert errs == []
    assert float(np.asarray(Image.open(out_png).convert("RGB")).std()) > 5.0


@pytest.mark.asyncio
async def test_v2_full_pipeline_mp4_with_postfx_and_receipt(monkeypatch, tmp_path: Path) -> None:
    if not (await asyncio.to_thread(_has_chromium) and shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("Chromium + FFmpeg required")
    from hinaa_api.creative.assets.manager import CreativeAssetManager

    mgr = CreativeAssetManager(tmp_path / "assets")
    monkeypatch.setattr("hinaa_api.tools.code_animation_tool.creative_asset_manager", mgr)

    res = await render_code_animation_handler(
        RenderCodeAnimationParams(
            title="HINA V2 FX",
            preview=True,
            fps=12,
            width=1080,
            height=1920,
            audio_preset="cyber_bass",
            normalize_audio=True,
            workspace_root=str(tmp_path),
            composition_json={
                "version": 2,
                "fps": 12,
                "scenes": [
                    {
                        "duration": 1.2,
                        "atmosphere": "stars",
                        "vignette": 0.3,
                        "letterbox": 0.06,
                        "layers": [
                            {"kind": "particles", "particle_preset": "sparks", "particle_count": 25},
                            {
                                "kind": "text",
                                "text": "CINEMATIC V2",
                                "motion": "slice_in",
                                "text_effect": {"gradient": ["#38bdf8", "#a855f7"], "shadow_color": "#0ea5e9", "shadow_blur": 8.0},
                            },
                        ],
                    }
                ],
            },
        )
    )
    assert res["status"] == "success"
    assert res["receipt"]["ffprobe_verified"] is True
    assert Path(res["disk_path"]).stat().st_size > 8000
