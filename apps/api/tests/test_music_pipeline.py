"""Comprehensive tests for Phase 3 Music Pipeline, REST APIs, Motion Studio wiring, and Non-Black-Frame QC."""

from __future__ import annotations

import asyncio
import math
import shutil
import subprocess
import uuid
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from fastapi.testclient import TestClient

from hinaa_api.agent.agentic_runner import DEFAULT_AGENTIC_TOOLS
from hinaa_api.creative import CreativeOperation, MediaType, creative_asset_manager
from hinaa_api.errors import HinaaError
from hinaa_api.main import app
from hinaa_api.motion_studio.qc import evaluate_rendered_frames
from hinaa_api.music.pipeline import (
    _pcm_to_wav_bytes,
    analyze_music_track,
    generate_music_track,
    get_music_capabilities,
    list_music_tracks,
    prepare_soundtrack,
    resolve_preset_for_prompt,
    synthesize_music_pcm,
)
from hinaa_api.tools.music_tools import (
    MusicAnalyzeParams,
    MusicGenerateParams,
    music_analyze_track_handler,
    music_generate_track_handler,
)
from hinaa_api.tools.registry import registry


def _make_voiceover_wav(path: Path, duration: float = 5.0, sample_rate: int = 44100) -> Path:
    n = int(duration * sample_rate)
    t = np.arange(n, dtype=np.float32) / sample_rate
    # Active speech-like burst between 1.0s and 3.5s
    gate = np.where((t >= 1.0) & (t <= 3.5), 1.0, 0.0).astype(np.float32)
    vo = (np.sin(2 * math.pi * 240.0 * t) * 0.45 + np.sin(2 * math.pi * 480.0 * t) * 0.25) * gate
    stereo = np.stack([vo, vo], axis=1)
    path.write_bytes(_pcm_to_wav_bytes(stereo, sample_rate))
    return path


def test_preset_routing_and_capabilities() -> None:
    assert resolve_preset_for_prompt("128 BPM dark cyberpunk trailer") == "cyber_bass"
    assert resolve_preset_for_prompt("emotional piano ballad") == "melodic_piano"
    assert resolve_preset_for_prompt("phonk drift anime katana edit") == "phonk_drift"
    assert resolve_preset_for_prompt("", preset="cinematic_strings") == "cinematic_strings"

    caps = get_music_capabilities()
    assert caps["local_dsp"]["available"] is True
    assert len(caps["local_dsp"]["presets"]) >= 7


def test_music_generation_beat_detection_and_loudness(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    tenant = f"music_t_{uuid.uuid4().hex[:8]}"
    res_mp3 = asyncio.run(
        generate_music_track(
            prompt="High energy 124 BPM launch track",
            preset="kinetic_pulse",
            duration_seconds=8.0,
            bpm=124.0,
            output_format="mp3",
            normalize_lufs=True,
            tenant_id=tenant,
        )
    )
    assert res_mp3["asset_id"].startswith("asset-")
    assert res_mp3["mime_type"] == "audio/mpeg"
    assert res_mp3["duration_seconds"] == pytest.approx(8.0, abs=0.4)
    assert res_mp3["bpm"] >= 60.0
    assert len(res_mp3["beat_times_sec"]) >= 6
    assert len(res_mp3["energy_curve"]) >= 4
    assert len(res_mp3["sections"]) >= 2
    lufs = (res_mp3.get("loudness") or {}).get("lufs_integrated")
    if lufs is not None:
        assert -18.0 <= lufs <= -10.0

    # WAV synthesis + download path check
    res_wav = asyncio.run(
        generate_music_track(
            prompt="Soft piano",
            preset="melodic_piano",
            duration_seconds=5.0,
            output_format="wav",
            normalize_lufs=False,
            tenant_id=tenant,
        )
    )
    assert res_wav["mime_type"] == "audio/wav"
    asset_path = creative_asset_manager.get_asset_path(res_wav["asset_id"], tenant)
    assert asset_path is not None and asset_path.is_file()
    raw = asset_path.read_bytes()
    assert raw[:4] == b"RIFF" and raw[8:12] == b"WAVE"

    listed = list_music_tracks(tenant_id=tenant, limit=10)
    assert {item["asset_id"] for item in listed} >= {res_mp3["asset_id"], res_wav["asset_id"]}


def test_elevenlabs_provider_honestly_blocks_when_unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    caps = get_music_capabilities()
    assert caps["external_providers"]["elevenlabs_sound_gen"]["configured"] is False
    with pytest.raises(HinaaError) as exc_info:
        asyncio.run(
            generate_music_track(
                prompt="Dramatic swoosh",
                duration_seconds=4.0,
                provider="elevenlabs",
            )
        )
    assert exc_info.value.code == "MUSIC_PROVIDER_UNAVAILABLE"


def test_video_audio_extraction_and_silent_video_error(tmp_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg required for MP4 audio extraction test")

    tenant = f"ext_t_{uuid.uuid4().hex[:8]}"
    stereo, sr, _ = synthesize_music_pcm(preset="kinetic_pulse", duration_seconds=6.0, bpm=120.0)
    wav_in = tmp_path / "source.wav"
    wav_in.write_bytes(_pcm_to_wav_bytes(stereo, sr))

    mp4_with_audio = tmp_path / "clip_with_audio.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "color=c=#111827:s=320x180:d=6.0",
            "-i", str(wav_in),
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-shortest",
            str(mp4_with_audio),
        ],
        check=True, capture_output=True, text=True, timeout=60,
    )

    analyzed = analyze_music_track(
        file_path=mp4_with_audio,
        extract_video_audio_asset=True,
        tenant_id=tenant,
    )
    assert analyzed["extracted_audio_asset_id"]
    assert analyzed["duration_seconds"] == pytest.approx(6.0, abs=0.4)
    assert len(analyzed["beat_times_sec"]) >= 5

    # Silent MP4 should raise clear NO_AUDIO_STREAM
    silent_mp4 = tmp_path / "silent.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "color=c=#0f172a:s=320x180:d=2.0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(silent_mp4),
        ],
        check=True, capture_output=True, text=True, timeout=30,
    )
    with pytest.raises(HinaaError) as silent_err:
        analyze_music_track(file_path=silent_mp4, tenant_id=tenant)
    assert silent_err.value.code == "NO_AUDIO_STREAM"


def test_prepare_soundtrack_with_voiceover_ducking_and_lyrics(tmp_path: Path) -> None:
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg required for soundtrack mastering")

    tenant = f"prep_t_{uuid.uuid4().hex[:8]}"
    music_res = asyncio.run(
        generate_music_track(
            preset="lofi_chill",
            duration_seconds=8.0,
            output_format="wav",
            tenant_id=tenant,
        )
    )
    vo_wav = _make_voiceover_wav(tmp_path / "voiceover.wav", duration=4.5)
    vo_asset = creative_asset_manager.store_asset(
        vo_wav.read_bytes(),
        filename="voiceover.wav",
        operation=CreativeOperation.AUDIO_EXTRACT,
        provider="test_vo",
        model_version="1.0",
        tenant_id=tenant,
    )

    prepped = prepare_soundtrack(
        music_asset_id=music_res["asset_id"],
        voiceover_asset_id=vo_asset.asset_id,
        start_seconds=0.5,
        duration_seconds=6.0,
        fade_in_sec=0.25,
        fade_out_sec=0.8,
        ducking_db=-12.0,
        target_lufs=-14.0,
        output_format="mp3",
        lyrics=["First line drops", "Second line flows", "Outro lands cleanly"],
        tenant_id=tenant,
    )
    assert prepped["asset_id"] != music_res["asset_id"]
    assert prepped["voiceover_ducked"] is True
    assert prepped["duration_seconds"] == pytest.approx(6.0, abs=0.45)
    assert prepped["lyric_alignment"] and len(prepped["lyric_alignment"]["lines"]) == 3


def test_music_tools_registered_and_executable() -> None:
    for tool_name in ("music_generate_track", "music_analyze_track", "music_prepare_soundtrack"):
        assert registry.get(tool_name) is not None
        assert tool_name in DEFAULT_AGENTIC_TOOLS

    gen_out = asyncio.run(
        music_generate_track_handler(
            MusicGenerateParams(
                prompt="Clean minimal bed 108 BPM",
                preset="minimal_clean",
                duration_seconds=4.0,
                output_format="wav",
            )
        )
    )
    assert gen_out["status"] == "success"
    assert gen_out["asset_id"]

    ana_out = asyncio.run(
        music_analyze_track_handler(MusicAnalyzeParams(asset_id=gen_out["asset_id"], target_scenes=3))
    )
    assert ana_out["status"] == "success"
    assert len(ana_out["scene_durations_sec"]) == 3


def test_music_rest_endpoints_and_motion_studio_audio_asset_id(tmp_path: Path) -> None:
    client = TestClient(app)

    caps_resp = client.get("/api/v1/music/capabilities")
    assert caps_resp.status_code == 200
    assert caps_resp.json()["local_dsp"]["available"] is True

    gen_resp = client.post(
        "/api/v1/music/generate",
        json={
            "prompt": "Cyberpunk trailer pulse 128 BPM",
            "preset": "cyber_bass",
            "duration_seconds": 3.0,
            "output_format": "mp3",
            "title": "API Test Cyber Beat",
        },
    )
    assert gen_resp.status_code == 200, gen_resp.text
    track = gen_resp.json()
    asset_id = track["asset_id"]

    dl_resp = client.get(track["download_url"])
    assert dl_resp.status_code == 200
    assert "audio/" in (dl_resp.headers.get("content-type") or "")
    assert len(dl_resp.content) > 500

    list_resp = client.get("/api/v1/music/tracks")
    assert list_resp.status_code == 200
    assert any(item["asset_id"] == asset_id for item in list_resp.json()["tracks"])

    # Upload analysis test
    stereo, sr, _ = synthesize_music_pcm(preset="melodic_piano", duration_seconds=3.0)
    up_resp = client.post(
        "/api/v1/music/analyze",
        files={"file": ("uploaded_piano.wav", _pcm_to_wav_bytes(stereo, sr), "audio/wav")},
        data={"target_scenes": "2"},
    )
    assert up_resp.status_code == 200, up_resp.text
    assert up_resp.json()["duration_seconds"] == pytest.approx(3.0, abs=0.4)

    # Wire Phase 3 audio_asset_id into Motion Studio render
    render_resp = client.post(
        "/api/v1/motion-studio/render",
        json={
            "title": "Music Synced Test Reel",
            "creative_brief": "Launch 2026 | Fast Neon Beats",
            "aspect": "16:9",
            "width": 320,
            "height": 180,
            "fps": 12,
            "audio_asset_id": asset_id,
        },
    )
    assert render_resp.status_code == 200, render_resp.text
    rendered = render_resp.json()
    assert rendered["status"] == "success"
    assert rendered.get("download_url")
    receipt = rendered.get("receipt") or {}
    assert (receipt.get("audio") or {}).get("source_kind") == "file"
    assert (rendered.get("output") or {}).get("audio_codec") is not None


def test_non_black_frame_qc_rejects_blank_frames_and_accepts_lit_frames(tmp_path: Path) -> None:
    from PIL import Image

    blank_dir = tmp_path / "blank"
    blank_dir.mkdir()
    for i in range(4):
        Image.new("RGB", (128, 128), (6, 8, 14)).save(blank_dir / f"frame_{i:05d}.jpg")
    with pytest.raises(HinaaError) as blank_err:
        evaluate_rendered_frames(blank_dir, 4)
    assert blank_err.value.code == "RENDER_QC_FAILED"

    lit_dir = tmp_path / "lit"
    lit_dir.mkdir()
    for i in range(4):
        img = Image.new("RGB", (128, 128), (8, 12, 24))
        for x in range(20 + i * 8, 100):
            for y in range(40, 88):
                img.putpixel((x, y), (56, 189, 248))
        img.save(lit_dir / f"frame_{i:05d}.jpg")
    qc_ok = evaluate_rendered_frames(lit_dir, 4)
    assert qc_ok["peak_luma_stddev"] > 5.0
    assert qc_ok["peak_max_luma"] >= 100.0
