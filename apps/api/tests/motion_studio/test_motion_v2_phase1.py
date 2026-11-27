"""Phase 1 tests: v2 schema extensions, guard boundaries, honest receipts, and JSON schema contract."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from hinaa_api.agent.hooks import apply_guards
from hinaa_api.motion_studio import (
    GlyphAnim,
    GrainSettings,
    MotionBlurSettings,
    MotionComposition,
    ScanlinesSettings,
    TextEffect,
    Transform3D,
    build_render_receipt,
    compile_composition,
    parse_loudnorm_json,
    summarize_receipt,
)
from hinaa_api.tools.code_animation_tool import (
    RenderCodeAnimationParams,
    render_code_animation_handler,
)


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


def test_v1_strict_30s_limits_preserved_while_v2_allows_up_to_90s() -> None:
    comp_default = MotionComposition(
        scenes=[{"duration": 2.0, "layers": [{"text": "V1"}]}]
    )
    assert comp_default.version == 1

    # v1 still rejects > 30s
    with pytest.raises(ValidationError):
        MotionComposition(
            version=1,
            scenes=[{"duration": 20.0, "layers": [{"text": "A"}]}] * 2,
        )
    with pytest.raises(ValidationError):
        MotionComposition(
            version=1,
            scenes=[
                {
                    "duration": 25.0,
                    "layers": [
                        {
                            "text": "Late",
                            "start": 0.0,
                            "keyframes": [{"time": 32.0, "opacity": 1.0}],
                        }
                    ],
                }
            ],
        )

    # v2 accepts up to 90s and rejects > 90s
    v2 = MotionComposition(
        version=2,
        fps=30,
        scenes=[{"duration": 22.5, "layers": [{"text": "Scene"}]}] * 2,
    )
    assert v2.duration == 45.0

    with pytest.raises(ValidationError):
        MotionComposition(
            version=2,
            scenes=[{"duration": 46.0, "layers": [{"text": "Too long"}]}] * 2,
        )


def test_hooks_duration_cap_respects_v1_and_v2_caps() -> None:
    v1_guarded = apply_guards(
        "render_code_animation",
        {
            "composition_json": {
                "version": 1,
                "scenes": [{"duration": 20.0, "layers": [{"text": "One"}]}] * 2,
            }
        },
    )
    assert sum(s["duration"] for s in v1_guarded["composition_json"]["scenes"]) <= 30.0 + 1e-6

    v2_guarded_ok = apply_guards(
        "render_code_animation",
        {
            "composition_json": {
                "version": 2,
                "scenes": [{"duration": 22.5, "layers": [{"text": "Two"}]}] * 2,
            }
        },
    )
    assert sum(s["duration"] for s in v2_guarded_ok["composition_json"]["scenes"]) == pytest.approx(45.0)

    v2_guarded_capped = apply_guards(
        "render_code_animation",
        {
            "composition_json": {
                "version": 2,
                "scenes": [{"duration": 60.0, "layers": [{"text": "Cap"}]}] * 2,
            }
        },
    )
    assert sum(s["duration"] for s in v2_guarded_capped["composition_json"]["scenes"]) <= 90.0 + 1e-6


def test_v2_typography_3d_postfx_and_poly_validation(tmp_path: Path) -> None:
    comp = MotionComposition(
        version=2,
        fps=30,
        scenes=[
            {
                "duration": 3.0,
                "atmosphere": "bokeh",
                "camera": "orbit",
                "camera_parallax": 0.25,
                "vignette": 0.35,
                "chromatic_aberration": 2.5,
                "letterbox": 0.08,
                "grain": GrainSettings(amount=0.12, size=1.8, colored=True),
                "scanlines": ScanlinesSettings(opacity=0.08, spacing_px=4),
                "motion_blur": MotionBlurSettings(enabled=True, shutter_angle=180.0, samples=4),
                "layers": [
                    {
                        "kind": "text",
                        "text": "HINA V2",
                        "x": 0.5,
                        "y": 0.5,
                        "motion": "scale_blur_in",
                        "per_glyph": GlyphAnim(mode="elastic", stagger_s=0.04, by="char"),
                        "transform_3d": Transform3D(rx=8.0, ry=-12.0, perspective=950.0),
                        "text_effect": TextEffect(
                            outline_color="#0f172a",
                            outline_width=3.0,
                            shadow_color="#38bdf8",
                            shadow_blur=14.0,
                            gradient=["#38bdf8", "#f472b6"],
                        ),
                        "keyframes": [
                            {"time": 0.0, "scale": 0.9, "ease": "backOut"},
                            {"time": 1.2, "scale": 1.05, "ease": "sineInOut"},
                        ],
                    },
                    {
                        "kind": "poly",
                        "points": [[0.2, 0.2], [0.8, 0.2], [0.5, 0.75]],
                        "color": "#38bdf8",
                    },
                    {
                        "kind": "particles",
                        "particle_count": 48,
                        "particle_preset": "sakura",
                    },
                ],
            }
        ],
    )
    html_doc = compile_composition(comp, tmp_path, 1080, 1920)
    assert '"version": 2' in html_doc

    with pytest.raises(ValidationError):
        TextEffect(gradient=["#ffffff"])
    with pytest.raises(ValidationError):
        MotionComposition(
            version=2,
            scenes=[{"duration": 2.0, "layers": [{"kind": "poly", "points": [[0.1, 0.1], [0.2, 0.2]]}]}],
        )


def test_safe_zone_warnings_flag_portrait_edge_crowding() -> None:
    edge_comp = MotionComposition(
        version=2,
        scenes=[
            {
                "duration": 2.0,
                "layers": [
                    {"kind": "text", "text": "Too Top", "x": 0.5, "y": 0.06, "max_width": 0.9},
                    {"kind": "text", "text": "Center OK", "x": 0.5, "y": 0.5, "max_width": 0.8},
                ],
            }
        ],
    )
    warnings = edge_comp.safe_zone_warnings(1080, 1920)
    assert any("crowds vertical safe zone" in w for w in warnings)
    assert any("exceeds safe interior" in w for w in warnings)

    clean_comp = MotionComposition(
        version=2,
        scenes=[
            {
                "duration": 2.0,
                "layers": [{"kind": "text", "text": "Clean", "x": 0.5, "y": 0.5, "max_width": 0.78}],
            }
        ],
    )
    assert clean_comp.safe_zone_warnings(1080, 1920) == []


def test_loudnorm_parser_and_honest_receipt_invariants() -> None:
    stderr = """
    [Parsed_loudnorm_0 @ 000001]
    {
        "input_i" : "-21.45",
        "input_tp" : "-3.10",
        "input_lra" : "6.20",
        "output_i" : "-14.08",
        "output_tp" : "-1.02",
        "output_lra" : "4.85"
    }
    """
    parsed = parse_loudnorm_json(stderr)
    assert parsed == {
        "integrated_lufs": -14.08,
        "target_lufs": -14.0,
        "true_peak_db": -1.02,
        "lra_lu": 4.85,
    }
    assert parse_loudnorm_json('{"input_i": "-inf", "output_i": "-inf"}') is None
    assert parse_loudnorm_json("no json here") is None

    # Silence / no-audio receipt never hallucinates AAC, LUFS, or beat-sync
    silent_receipt = build_render_receipt(
        renderer="hina_motion_studio_local",
        probe={
            "width": 480,
            "height": 854,
            "fps": 24,
            "duration_sec": 2.0,
            "video_codec": "h264",
            "audio_codec": None,
            "audio_channels": 0,
            "size_bytes": 42000,
            "checksum_sha256": "abc123",
            "ffprobe_output": {"streams": [{"codec_type": "video"}]},
        },
        frame_count=48,
        audio_source_kind="none",
        beats_count=0,
    )
    silent_summary = summarize_receipt(silent_receipt)
    assert "no audio stream" in silent_summary
    assert "LUFS" not in silent_summary
    assert "AAC" not in silent_summary
    assert "beat" not in silent_summary.lower()

    # Audio without loudnorm measurement never claims LUFS
    unnorm_receipt = build_render_receipt(
        renderer="hina_motion_studio_local",
        probe={
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "duration_sec": 3.0,
            "video_codec": "h264",
            "audio_codec": "aac",
            "audio_channels": 2,
            "size_bytes": 95000,
            "checksum_sha256": "def456",
            "loudnorm": None,
            "ffprobe_output": {
                "streams": [
                    {"codec_type": "video"},
                    {"codec_type": "audio", "sample_rate": "44100"},
                ]
            },
        },
        frame_count=90,
        audio_source_kind="preset",
        audio_preset="kinetic_pulse",
    )
    unnorm_summary = summarize_receipt(unnorm_receipt)
    assert "AAC 2ch" in unnorm_summary
    assert "LUFS" not in unnorm_summary

    # Measured loudness + beats included accurately
    measured_receipt = build_render_receipt(
        renderer="hina_motion_studio_local",
        probe={
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "duration_sec": 4.0,
            "video_codec": "h264",
            "audio_codec": "aac",
            "audio_channels": 2,
            "size_bytes": 120000,
            "checksum_sha256": "ghi789",
            "loudnorm": parsed,
            "ffprobe_output": {"streams": [{"codec_type": "video"}, {"codec_type": "audio"}]},
        },
        frame_count=120,
        audio_source_kind="file",
        beats_count=8,
        bpm=120.0,
        mp4_path="D:/renders/out.mp4",
        render_seconds=2.45,
        warnings=["scene[0].layers[0] text y=0.080 crowds vertical safe zone"],
    )
    measured_summary = summarize_receipt(measured_receipt)
    assert "-14.08 LUFS" in measured_summary
    assert "8 beat markers (~120 BPM)" in measured_summary
    assert "file=D:/renders/out.mp4" in measured_summary
    assert "Warnings (1):" in measured_summary


def test_motion_project_json_schema_contract_exists_and_valid() -> None:
    repo_root = Path(__file__).resolve().parents[4]
    schema_path = repo_root / "packages" / "contracts" / "schemas" / "motion-project.schema.json"
    assert schema_path.is_file()
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    defs = schema["$defs"]
    for required_def in (
        "MotionComposition",
        "MotionScene",
        "MotionLayer",
        "Keyframe",
        "GlyphAnim",
        "Transform3D",
        "TextEffect",
        "MotionRenderReceipt",
    ):
        assert required_def in defs


@pytest.mark.asyncio
async def test_render_code_animation_emits_honest_receipts_and_real_loudnorm(monkeypatch, tmp_path: Path) -> None:
    if not await asyncio.to_thread(_has_render_toolchain):
        pytest.skip("Playwright Chromium + ffmpeg + ffprobe required")
    from hinaa_api.creative.assets.manager import CreativeAssetManager

    mgr = CreativeAssetManager(tmp_path / "assets")
    monkeypatch.setattr("hinaa_api.tools.code_animation_tool.creative_asset_manager", mgr)

    # 1. Silent render: must NOT report LUFS or AAC
    res_silent = await render_code_animation_handler(
        RenderCodeAnimationParams(
            title="Silent V2",
            preview=True,
            fps=12,
            width=1080,
            height=1920,
            audio_preset="none",
            workspace_root=str(tmp_path),
            composition_json={
                "version": 2,
                "fps": 12,
                "scenes": [
                    {
                        "duration": 1.0,
                        "background": "#0c1019",
                        "accent": "#38bdf8",
                        "layers": [{"kind": "text", "text": "SILENT CHECK", "y": 0.5}],
                    }
                ],
            },
        )
    )
    assert res_silent["status"] == "success"
    assert res_silent["output"]["audio_channels"] == 0
    assert res_silent["output"]["loudness_lufs"] is None
    assert res_silent["receipt"]["audio"] is None
    assert "no audio stream" in res_silent["summary"]
    assert "LUFS" not in res_silent["summary"]
    assert (tmp_path / res_silent["source_project"]["receipt"]).is_file()

    # 2. Loudnorm render with kinetic_pulse preset: must report real FFmpeg LUFS and disk path
    res_audio = await render_code_animation_handler(
        RenderCodeAnimationParams(
            title="Pulse V2",
            preview=True,
            fps=12,
            width=1080,
            height=1920,
            audio_preset="kinetic_pulse",
            normalize_audio=True,
            workspace_root=str(tmp_path),
            composition_json={
                "version": 2,
                "fps": 12,
                "scenes": [
                    {
                        "duration": 1.2,
                        "background": "#090d16",
                        "accent": "#ec4899",
                        "layers": [
                            {"kind": "text", "text": "PULSE CHECK", "y": 0.08, "motion": "mask_rise"}
                        ],
                    }
                ],
            },
        )
    )
    assert res_audio["status"] == "success"
    assert res_audio["output"]["audio_codec"] == "aac"
    assert res_audio["output"]["audio_channels"] == 2
    assert isinstance(res_audio["output"]["loudness_lufs"], float)
    assert -30.0 <= res_audio["output"]["loudness_lufs"] <= -5.0
    assert res_audio["receipt"]["audio"]["loudness"]["integrated_lufs"] == res_audio["output"]["loudness_lufs"]
    assert res_audio["receipt"]["ffprobe_verified"] is True
    assert any("safe zone" in w for w in res_audio["receipt"]["warnings"])
    assert Path(res_audio["disk_path"]).is_file()
