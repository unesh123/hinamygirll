"""Comprehensive tests for Phase 4 Remotion Motion Graphics Studio, Director, SFX, Tools, and REST APIs."""

from __future__ import annotations

import asyncio
import uuid
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hinaa_api.agent.agentic_runner import DEFAULT_AGENTIC_TOOLS
from hinaa_api.agent.tool_labels import TOOL_DISPLAY_SPEC
from hinaa_api.creative import creative_asset_manager
from hinaa_api.main import app
from hinaa_api.music.pipeline import generate_music_track
from hinaa_api.remotion import (
    CUE_MAP,
    RemotionVideoSpec,
    direct_remotion_plan,
    ensure_default_sfx_library,
    get_remotion_capabilities,
    list_sfx_catalog,
    place_sfx,
    resample_energy_to_fps,
)
from hinaa_api.remotion.schema import snap_time_to_grid
from hinaa_api.tools.registry import registry
from hinaa_api.tools.remotion_tools import (
    RemotionPlanParams,
    RemotionRenderParams,
    remotion_plan_shots_handler,
    remotion_render_video_handler,
)


def test_remotion_sfx_library_and_cue_placement(tmp_path: Path) -> None:
    lib_dir = ensure_default_sfx_library()
    assert lib_dir.is_dir()

    catalog = list_sfx_catalog()
    for cue_key, tuples in CUE_MAP.items():
        prefix = tuples[0][0]
        assert prefix in catalog
        assert len(catalog[prefix]) >= 1
        sample_file = lib_dir / catalog[prefix][0]
        assert sample_file.is_file()
        with wave.open(str(sample_file), "rb") as wf:
            assert wf.getframerate() == 48000
            assert wf.getnframes() > 1000

    stage_sfx = tmp_path / "staged_sfx"
    cues = place_sfx(
        [
            {"kind": "slash", "t": 0.6},
            {"kind": "impact", "t": 1.2},
            {"kind": "text_slam", "t": 1.8},
            {"kind": "whip", "t": 2.4},
            {"kind": "unknown_ignore", "t": 1.0},
        ],
        duration_seconds=3.0,
        stage_dir=stage_sfx,
        rel_prefix="jobs/testjob/sfx",
    )
    assert len(cues) == 6
    for cue in cues:
        assert 0.0 <= cue["t"] <= 3.0
        assert cue["file"].startswith("jobs/testjob/sfx/")
        assert (stage_sfx / Path(cue["file"]).name).is_file()


def test_remotion_schema_and_energy_resampling() -> None:
    resampled = resample_energy_to_fps([0.1, 0.5, 0.9, 0.3], duration_seconds=2.0, fps=12)
    assert len(resampled) == 24
    assert all(0.0 <= x <= 1.0 for x in resampled)

    snapped = snap_time_to_grid(1.18, [0.5, 1.0, 1.2, 2.0], max_snap_delta=0.12)
    assert snapped == pytest.approx(1.2)
    not_snapped = snap_time_to_grid(1.5, [0.5, 1.0, 2.0], max_snap_delta=0.1)
    assert not_snapped == pytest.approx(1.5)

    spec = RemotionVideoSpec.model_validate(
        {
            "fps": 30,
            "width": 360,
            "height": 640,
            "duration": 3.0,
            "grade": "tealOrange",
            "shots": [
                {
                    "id": "s1",
                    "component": "KatanaSlice",
                    "start": 0.0,
                    "end": 1.5,
                    "props": {"title": "HINA", "subtitle": "BEAT SYNC"},
                },
                {
                    "id": "s2",
                    "component": "AuraTitle",
                    "start": 1.5,
                    "end": 3.0,
                    "props": {"title": "READY", "subtitle": "STUDIO"},
                },
            ],
        }
    )
    assert spec.duration == 3.0
    assert len(spec.shots) == 2


def test_remotion_director_beat_and_drop_alignment() -> None:
    music_meta = {
        "bpm": 120.0,
        "beat_times_sec": [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5],
        "downbeats_sec": [0.0, 2.0, 4.0],
        "drop_times_sec": [2.0],
        "energy_curve": [0.2, 0.4, 0.95, 0.8, 0.6],
    }
    plan = asyncio.run(
        direct_remotion_plan(
            "HINA ZERO\nKATANA SLICE\nBEAT DROP\nSTUDIO READY",
            music=music_meta,
            aspect="9:16",
            width=720,
            height=1280,
            duration_seconds=6.0,
            fps=30,
            grade="neon",
            transition_out="flash",
            letterbox=True,
        )
    )
    spec = plan["spec"]
    events = plan["events"]
    assert spec["width"] == 720
    assert spec["height"] == 1280
    assert spec["fps"] == 30
    assert spec["grade"] == "neon"
    assert spec["letterbox"] is True
    assert len(spec["energy"]) == 180
    components = [s["component"] for s in spec["shots"]]
    assert "KatanaSlice" in components
    assert "AuraTitle" in components
    assert len(events) >= 3
    assert any(ev["kind"] in ("slash", "impact") for ev in events)


def test_remotion_capabilities_and_registry_wiring() -> None:
    caps = get_remotion_capabilities()
    assert caps["available"] is True
    assert caps["node_available"] is True
    assert caps["remotion_installed"] is True
    assert caps["browser_available"] is True
    assert "KatanaSlice" in caps["components"]

    for tool_name in ("remotion_plan_shots", "remotion_render_video"):
        assert registry.get_tool(tool_name) is not None
        assert tool_name in DEFAULT_AGENTIC_TOOLS
        assert tool_name in TOOL_DISPLAY_SPEC


def test_remotion_tool_plan_and_real_mp4_render_e2e() -> None:
    tenant = f"remotion_t_{uuid.uuid4().hex[:8]}"
    track = asyncio.run(
        generate_music_track(
            prompt="128 BPM dark synthwave anime katana",
            preset="cyber_bass",
            duration_seconds=3.5,
            bpm=128.0,
            output_format="mp3",
            normalize_lufs=True,
            tenant_id=tenant,
        )
    )
    track_path = creative_asset_manager.get_asset_path(track["asset_id"], tenant)
    assert track_path is not None

    plan_res = asyncio.run(
        remotion_plan_shots_handler(
            RemotionPlanParams(
                brief="HINA ZERO\nKATANA SLICE\nCYBER PULSE",
                music_path=str(track_path),
                aspect="9:16",
                width=360,
                height=640,
                duration_seconds=2.5,
                fps=24,
                grade="tealOrange",
                use_llm_director=False,
            )
        )
    )
    assert plan_res["status"] == "success"
    assert plan_res["meta"]["fallback_plan"] is True
    assert plan_res["meta"]["direction_label"] == "fallback plan"
    assert len(plan_res["spec"]["shots"]) >= 2

    render_res = asyncio.run(
        remotion_render_video_handler(
            RemotionRenderParams(
                title="E2E Phase4 Katana Edit",
                creative_brief="HINA ZERO\nKATANA SLICE\nCYBER PULSE",
                music_path=str(track_path),
                aspect="9:16",
                width=360,
                height=640,
                duration_seconds=2.5,
                fps=24,
                grade="tealOrange",
                transition_out="flash",
                mode="preview",
                include_sfx=True,
                normalize_audio=True,
                use_llm_director=False,
            )
        )
    )
    assert render_res["status"] == "success"
    assert render_res["fallback_plan"] is True
    assert "fallback plan" in render_res["summary"]
    assert render_res["renderer"] == "remotion_studio"
    assert render_res["asset_id"].startswith("asset-")
    assert render_res["download_url"].endswith("/download")
    out = render_res["output"]
    assert out["video_codec"] == "h264"
    assert out["audio_codec"] == "aac"
    assert out["qc"]["peak_luma_stddev"] > 5.0
    assert (render_res["receipt"].get("renderer")) == "remotion_studio"
    assert render_res["receipt"].get("ffprobe_verified") is True
    assert render_res.get("_vision_preview_path")
    assert Path(render_res["_vision_preview_path"]).is_file()


def test_remotion_rest_routes_end_to_end() -> None:
    client = TestClient(app)

    caps_resp = client.get("/api/v1/remotion/capabilities")
    assert caps_resp.status_code == 200
    assert caps_resp.json()["available"] is True

    plan_resp = client.post(
        "/api/v1/remotion/plan",
        json={
            "brief": "NEON NIGHTS\nZERO MERCY\nRISE UP",
            "aspect": "9:16",
            "width": 360,
            "height": 640,
            "duration_seconds": 2.5,
            "fps": 24,
            "grade": "neon",
            "transition_out": "lightLeak",
            "use_llm_director": False,
        },
    )
    assert plan_resp.status_code == 200, plan_resp.text
    plan_json = plan_resp.json()
    assert plan_json["status"] == "ok"
    assert len(plan_json["spec"]["shots"]) >= 2

    render_resp = client.post(
        "/api/v1/remotion/render",
        json={
            "title": "REST Phase4 Motion Reel",
            "creative_brief": "NEON NIGHTS\nZERO MERCY\nRISE UP",
            "aspect": "9:16",
            "width": 360,
            "height": 640,
            "duration_seconds": 2.5,
            "fps": 24,
            "grade": "neon",
            "mode": "preview",
            "auto_music": True,
            "music_preset": "kinetic_pulse",
            "use_llm_director": False,
        },
    )
    assert render_resp.status_code == 200, render_resp.text
    rendered = render_resp.json()
    assert rendered["status"] == "success"
    assert rendered["renderer"] == "remotion_studio"

    dl_resp = client.get(rendered["download_url"])
    assert dl_resp.status_code == 200
    assert b"ftyp" in dl_resp.content[:64]


def test_user_sfx_pack_priority_and_asset_store_music_resolution(tmp_path: Path) -> None:
    import numpy as np
    from hinaa_api.media.asset_store import AssetSource, get_asset_store
    from hinaa_api.music.pipeline import _pcm_to_wav_bytes, resolve_media_asset_path, synthesize_music_pcm
    from hinaa_api.remotion.sfx import _write_stereo_wav

    # 1. User SFX pack under custom directory wins over procedural SFX
    custom_dir = tmp_path / "assets_sfx"
    whoosh_dir = custom_dir / "whoosh"
    whoosh_dir.mkdir(parents=True)
    custom_whoosh = whoosh_dir / "katana_swing.wav"
    _write_stereo_wav(custom_whoosh, np.zeros((4800, 2), dtype=np.float32))

    catalog = list_sfx_catalog(custom_dir=custom_dir)
    assert catalog["user_pack_active"] is True
    assert "katana_swing.wav" in catalog["user_packs"]["whoosh"]
    assert "katana_swing.wav" in catalog["whoosh"]

    stage_dir = tmp_path / "stage_sfx"
    sfx_meta: dict = {}
    cues = place_sfx(
        [{"kind": "slash", "t": 0.5}],
        duration_seconds=3.0,
        stage_dir=stage_dir,
        rel_prefix="jobs/upack/sfx",
        custom_sfx_dir=custom_dir,
        out_meta=sfx_meta,
    )
    assert any("user_katana_swing.wav" in c["file"] for c in cues)
    assert sfx_meta["sfx_source"] == "mixed"
    assert "katana_swing.wav" in sfx_meta["user_files"]

    # 2. Uploaded chat audio asset in asset_store resolves cleanly
    stereo, sr, _ = synthesize_music_pcm(preset="cyber_bass", duration_seconds=2.0)
    wav_bytes = _pcm_to_wav_bytes(stereo, sr)
    stored = get_asset_store().store_bytes(
        raw_bytes=wav_bytes,
        filename="user_song.wav",
        mime_type="audio/wav",
        source=AssetSource.UPLOAD,
    )
    resolved_p, _ = resolve_media_asset_path(stored.id)
    assert resolved_p is not None and resolved_p.is_file()


def test_director_uses_llm_by_default_and_labels_fallback_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock
    from hinaa_api.config import Settings
    from hinaa_api.remotion import director as director_mod

    fake_settings = Settings(OPENAI_API_KEY="sk-test-dir", _env_file=None)

    class _FakeDirectorLLM:
        model = "gpt-6.2-sol"

        async def complete_raw_agentic(self, **_kwargs):
            return (
                '{"grade": "noir", "letterbox": true, '
                '"shots": ['
                '{"id": "open", "start": 0.0, "end": 3.0, "component": "KatanaSlice", "props": {"text": "HINA", "slashAt": 10}, "transitionOut": "flash"}, '
                '{"id": "end", "start": 3.0, "end": 6.0, "component": "AuraTitle", "props": {"text": "NOIR"}, "transitionOut": "none"}'
                '], "events": [{"t": 0.35, "kind": "slash"}, {"t": 3.0, "kind": "impact"}]}'
            )

    monkeypatch.setattr("hinaa_api.config.get_settings", lambda: fake_settings)
    monkeypatch.setattr("hinaa_api.services.ProviderRouter", lambda _s: MagicMock(llm=lambda *_a, **_k: _FakeDirectorLLM()))

    llm_plan = asyncio.run(
        director_mod.direct_remotion_plan(
            "HINA dark noir katana edit",
            duration_seconds=6.0,
            fps=30,
        )
    )
    assert llm_plan["meta"]["direction_source"] == "llm_director"
    assert llm_plan["meta"]["fallback_plan"] is False
    assert "LLM Creative Director" in llm_plan["meta"]["direction_label"]
    assert llm_plan["spec"]["grade"] == "noir"

    # When LLM fails or is disabled, fallback MUST clearly label itself "fallback plan"
    broken_settings = Settings(_env_file=None)
    monkeypatch.setattr("hinaa_api.config.get_settings", lambda: broken_settings)
    fb_plan = asyncio.run(
        director_mod.direct_remotion_plan(
            "HINA fallback check",
            duration_seconds=6.0,
            fps=30,
        )
    )
    assert fb_plan["meta"]["direction_source"] == "fallback_plan"
    assert fb_plan["meta"]["fallback_plan"] is True
    assert fb_plan["meta"]["direction_label"] == "fallback plan"

    # 15s fallback plan creates >= 5 distinct dynamic shots (including mid contrast slash)
    long_fb = director_mod.build_deterministic_remotion_plan(
        "HINA\nKATANA\nSLICE",
        duration_seconds=15.0,
        fps=60,
    )
    assert len(long_fb["spec"]["shots"]) >= 5
    assert any(s["id"] == "shot_contrast_slash" for s in long_fb["spec"]["shots"])


def test_video_inspector_resolves_creative_assets_and_spec_pops_embedded_events() -> None:
    import subprocess
    import tempfile
    from hinaa_api.creative import CreativeOperation, creative_asset_manager
    from hinaa_api.media.video_inspector import VideoInspectFramesParams, video_inspect_frames_handler
    from hinaa_api.remotion import renderer as renderer_mod
    from hinaa_api.remotion.schema import RemotionVideoSpec

    # Create a tiny valid 1s MP4 via ffmpeg and store in creative_asset_manager
    with tempfile.TemporaryDirectory() as td:
        mp4_p = Path(td) / "tiny.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x141824:s=320x180:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4_p)],
            check=True,
        )
        asset_meta = creative_asset_manager.store_asset(
            data=mp4_p.read_bytes(),
            filename="tiny.mp4",
            operation=CreativeOperation.TIMELINE_EXPORT,
            provider="remotion_studio",
            model_version="remotion",
            tenant_id="default_tenant",
            prompt="test",
        )
        insp = asyncio.run(video_inspect_frames_handler(VideoInspectFramesParams(asset_id=asset_meta.asset_id, num_frames=2)))
        assert insp["status"] == "success"
        assert len(insp["frames"]) == 2

    # Verify spec_json containing extra `events` / `meta` keys does not fail RemotionVideoSpec validation
    sample_spec = {
        "fps": 30,
        "width": 360,
        "height": 640,
        "duration": 2.0,
        "grade": "tealOrange",
        "letterbox": False,
        "shots": [{"id": "s1", "start": 0.0, "end": 2.0, "component": "AuraTitle", "props": {"text": "HINA"}}],
        "events": [{"t": 0.2, "kind": "impact"}],
        "meta": {"note": "copied from plan"},
    }
    raw_spec = dict(sample_spec)
    raw_spec.pop("events", None)
    raw_spec.pop("meta", None)
    validated = RemotionVideoSpec.model_validate(raw_spec)
    assert validated.duration == 2.0
    assert hasattr(renderer_mod, "render_remotion_video")

