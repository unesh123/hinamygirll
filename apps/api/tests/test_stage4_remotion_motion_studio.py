"""Stage 4 tests: MotionProcedural bridge, /api/v1/render Comp normalization, librosa beat sync & 1080x1920 60fps MP4."""

from __future__ import annotations

import asyncio
import math
import struct
import wave
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hinaa_api.main import app
from hinaa_api.remotion import RemotionVideoSpec, get_remotion_capabilities, remotion_job_service, render_remotion_video
from hinaa_api.remotion.jobs import RemotionJobRecord
from hinaa_api.remotion.schema import comp_to_remotion_spec_dict


def _sample_comp(preset: str = "glitch", title: str = "HINA", fps: int = 60, duration: float = 15.0) -> dict[str, Any]:
    params_by_preset = {
        "katana": {"angle": -18, "gap": 260, "flash": 0.85},
        "glitch": {"intensity": 0.72, "slices": 14, "rate": 12, "settle": 1.6},
        "echo": {"copies": 6, "spread": 240, "decay": 0.55},
        "typewriter": {"cps": 12, "blink": 1.6, "jitter": 2},
        "wave": {"amp": 70, "freq": 0.8, "phase": 0.6, "tilt": 10},
        "stroke": {"draw": 1.6, "width": 3, "fill": 0.2},
    }
    return {
        "title": title,
        "subtitle": "MOTION ENGINE",
        "notes": "Stage 4 procedural test",
        "aspect": "9:16",
        "duration": duration,
        "fps": fps,
        "preset": preset,
        "palette": {"bg": "#08080a", "ink": "#f2f0eb", "accent": "#4c8dff"},
        "params": params_by_preset.get(preset, {"intensity": 0.72, "slices": 14, "rate": 12, "settle": 1.6}),
        "effects": {
            "chromatic": 3.0,
            "grain": 0.35,
            "vignette": 0.5,
            "letterbox": 0.0,
        },
        "layers": [
            {
                "id": "title",
                "name": "Title",
                "visible": True,
                "blend": "source-over",
                "props": {
                    "x": {"value": 0, "keys": []},
                    "y": {"value": 0, "keys": []},
                    "scale": {"value": 1, "keys": []},
                    "rotation": {"value": 0, "keys": []},
                    "opacity": {"value": 1, "keys": []},
                    "weight": {"value": 650, "keys": []},
                    "tracking": {"value": -0.025, "keys": []},
                    "fx": {"value": 1.0, "keys": []},
                },
            },
            {
                "id": "subtitle",
                "name": "Subtitle",
                "visible": True,
                "blend": "source-over",
                "props": {
                    "y": {"value": 92, "keys": []},
                    "opacity": {"value": 0.75, "keys": []},
                    "tracking": {"value": 0.32, "keys": []},
                },
            },
            {
                "id": "camera",
                "name": "Camera",
                "visible": True,
                "blend": "source-over",
                "props": {
                    "zoom": {"value": 1, "keys": []},
                    "rotation": {"value": 0, "keys": []},
                    "tilt": {"value": 0, "keys": []},
                    "shake": {"value": 0, "keys": []},
                },
            },
        ],
    }


@pytest.mark.parametrize("preset", ["katana", "glitch", "echo", "typewriter", "wave", "stroke"])
def test_comp_to_remotion_spec_normalizes_all_presets(preset: str) -> None:
    comp = _sample_comp(preset=preset, title="HINA STAGE 4", fps=60, duration=15.0)
    spec_dict = comp_to_remotion_spec_dict(comp)
    validated = RemotionVideoSpec.model_validate(spec_dict)
    assert validated.width == 1080
    assert validated.height == 1920
    assert validated.fps == 60
    assert validated.duration == pytest.approx(15.0)
    assert validated.grade == "none"
    assert validated.letterbox is False
    assert len(validated.shots) == 1
    shot = validated.shots[0]
    assert shot.component == "MotionProcedural"
    assert shot.props["comp"]["preset"] == preset
    assert shot.props["comp"]["title"] == "HINA STAGE 4"


def test_post_render_accepts_web_v2_comp_and_v3_spec(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[dict[str, Any]] = []

    def fake_submit(*, params: dict[str, Any], tenant_id: str, user_id: str) -> dict[str, Any]:
        captured.append({"params": params, "tenant_id": tenant_id, "user_id": user_id})
        return {"jobId": f"rmj_{len(captured)}", "status": "queued", "progress": 0.0}

    monkeypatch.setattr(remotion_job_service, "submit", fake_submit)

    with TestClient(app) as client:
        # 1) Raw Comp object with musicAssetId
        comp = _sample_comp(preset="glitch", title="HINA", fps=60, duration=15.0)
        comp["musicAssetId"] = "asset-track-1"
        r1 = client.post("/api/v1/render", json={"composition": comp, "format": "mp4"})
        assert r1.status_code == 202, r1.text
        assert r1.json()["jobId"] == "rmj_1"

        # 2) Pre-serialized RemotionVideoSpecV3 from compToRemotionSpec
        spec_v3 = comp_to_remotion_spec_dict(_sample_comp(preset="katana", title="HINA", fps=60, duration=15.0))
        r2 = client.post(
            "/api/v1/render",
            json={"composition": spec_v3, "format": "mp4", "music_asset_id": "asset-track-2"},
        )
        assert r2.status_code == 202, r2.text
        assert r2.json()["jobId"] == "rmj_2"

    assert len(captured) == 2
    p1 = captured[0]["params"]
    assert p1["width"] == 1080
    assert p1["height"] == 1920
    assert p1["fps"] == 60
    assert p1["music_asset_id"] == "asset-track-1"
    assert p1["spec_json"]["shots"][0]["component"] == "MotionProcedural"

    p2 = captured[1]["params"]
    assert p2["music_asset_id"] == "asset-track-2"
    assert p2["spec_json"]["shots"][0]["component"] == "MotionProcedural"
    assert p2["spec_json"]["fps"] == 60


def test_remotion_job_public_dict_flattens_ffprobe_receipt() -> None:
    rec = RemotionJobRecord(
        job_id="rmj_probe_test",
        status="completed",
        stage="completed",
        progress=1.0,
        params={"spec_json": {"fps": 60, "duration": 15.0}},
        result={
            "video_url": "/v1/creative/assets/ast_123/download",
            "frames": 900,
            "output": {"fps": 60, "width": 1080, "height": 1920},
            "receipt": {
                "renderer": "remotion_studio",
                "probe": {
                    "width": 1080,
                    "height": 1920,
                    "fps": 60.0,
                    "video_codec": "h264",
                    "duration_sec": 15.0,
                    "frame_count": 900,
                },
            },
        },
    )
    pub = rec.to_public_dict()
    assert pub["jobId"] == "rmj_probe_test"
    assert pub["fps"] == 60
    assert pub["frame"] == 900
    assert pub["totalFrames"] == 900
    assert pub["etaSec"] == 0.0
    assert pub["url"] == "/v1/creative/assets/ast_123/download"
    assert pub["ffprobe"]["width"] == 1080
    assert pub["ffprobe"]["height"] == 1920
    assert pub["ffprobe"]["video_codec"] == "h264"


def test_music_analyze_endpoint_returns_beats_and_asset_id(tmp_path: Path) -> None:
    wav_path = tmp_path / "pulse_120bpm.wav"
    sr = 22050
    dur = 4.0
    n_samples = int(sr * dur)
    frames = bytearray()
    for i in range(n_samples):
        t = i / sr
        beat_phase = t % 0.5
        env = math.exp(-beat_phase * 14.0)
        val = int(max(-1.0, min(1.0, env * math.sin(2 * math.pi * 110.0 * t))) * 24000)
        frames.extend(struct.pack("<h", val))
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))

    with TestClient(app) as client:
        with wav_path.open("rb") as f:
            res = client.post(
                "/api/v1/music/analyze",
                files={"file": ("pulse_120bpm.wav", f, "audio/wav")},
                data={"target_scenes": "6"},
            )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload.get("uploaded_asset_id")
    assert float(payload["bpm"]) > 0
    assert isinstance(payload.get("beat_times_sec"), list)
    assert isinstance(payload.get("downbeats_sec"), list)
    assert isinstance(payload.get("drop_times_sec"), list)
    assert float(payload["duration_seconds"]) == pytest.approx(4.0, abs=0.25)


def test_headless_remotion_renders_motion_procedural_1080x1920_60fps() -> None:
    caps = get_remotion_capabilities()
    if not caps["available"]:
        pytest.skip(f"Remotion runtime unavailable: {caps}")

    comp = _sample_comp(preset="glitch", title="HINA", fps=60, duration=1.5)
    spec = comp_to_remotion_spec_dict(comp, width=1080, height=1920, fps=60, duration_seconds=1.5)

    res = asyncio.run(
        render_remotion_video(
            title="Stage4 MotionProcedural 1080x1920 60fps",
            creative_brief="HINA procedural glitch title",
            spec_json=spec,
            auto_music=False,
            include_sfx=False,
            use_llm_director=False,
            width=1080,
            height=1920,
            fps=60,
            duration_seconds=1.5,
        )
    )
    receipt = res["receipt"]
    assert receipt["width"] == 1080
    assert receipt["height"] == 1920
    assert float(receipt["fps"]) == pytest.approx(60.0, abs=0.5)
    assert receipt["video_codec"] == "h264"
    assert receipt["frame_count"] >= 85
    assert receipt["ffprobe_verified"] is True
    assert res["output"]["resolution"] == "1080x1920"
    mp4_path = Path(receipt["mp4_path"])
    assert mp4_path.is_file()
    assert mp4_path.stat().st_size > 10_000
