"""Tests for Motion Code Mode, Director, and FFmpeg MP4 Export router."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.main import create_app


def _xkiro_test_settings() -> Settings:
    return Settings(
        PRIMARY_PROVIDER="xkiro",
        PRIMARY_MODEL="openai/gpt-6.2-sol",
        HINAA_PROVIDER_MODE="xkiro",
        HINAA_ENABLED_PROVIDERS="xkiro",
        HINAA_XKIRO_ENABLED=True,
        XKIRO_API_KEY="test-xkiro-key",
        HINAA_APPROVED_FALLBACK_MODELS="",
        HINAA_AUTO_FALLBACK_ENABLED=False,
        HINAA_PERSISTENCE_ENABLED=False,
        HINAA_AGENT_RUNTIME_ENABLED=False,
        _env_file=None,
    )


def _dummy_png_data_url() -> str:
    # 1x1 transparent PNG
    raw = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
    )
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def test_motion_code_step_streams_script_and_vision_frames() -> None:
    captured: dict[str, object] = {}

    async def _fake_complete(**kwargs):
        captured.update(kwargs)
        return json.dumps({
            "thought": "Building a 60s multi-act kinetic edit.",
            "title": "KATANA 60",
            "summary": "60-second beat-locked typography edit with reference cuts.",
            "duration": 60,
            "palette": {"bg": "#08080c", "ink": "#f4f4f6", "accent": "#ff3355"},
            "code": "function setup(k) { return {}; }\nfunction render(k, t, s) { k.bg(k.palette.bg); }",
            "score": 9,
            "issues": [],
            "done": True,
        })

    fake_llm = MagicMock()
    fake_llm.model = "openai/gpt-6.2-sol"
    fake_llm._observed_model = "openai/gpt-6.2-sol"
    fake_llm.complete_raw_agentic = AsyncMock(side_effect=_fake_complete)

    fake_router = MagicMock()
    fake_router.llm.return_value = fake_llm

    app = create_app(settings=_xkiro_test_settings())
    with (
        patch("hinaa_api.services.ProviderRouter", return_value=fake_router),
        TestClient(app) as client,
    ):
        resp = client.post(
            "/api/v1/motion/code-step",
            json={
                "prompt": "60s katana typography edit matching reference",
                "code": "",
                "comp": {
                    "W": 1080,
                    "H": 1920,
                    "duration": 60,
                    "fps": 60,
                    "title": "KATANA",
                    "subtitle": "IN MOTION",
                    "palette": {"bg": "#08080c", "ink": "#ffffff", "accent": "#ff3355"},
                },
                "audio": {
                    "name": "track.mp3",
                    "bpm": 140,
                    "beats": 140,
                    "duration": 60,
                    "downbeats": [0.0, 1.71],
                    "drops": [8.57, 25.71],
                },
                "clips": 2,
                "clipDurations": [15.0, 20.0],
                "reference": {
                    "brief": "Cut times: 2.0, 4.0",
                    "frames": [{"t": 1.0, "url": _dummy_png_data_url()}],
                },
                "review": {
                    "round": 1,
                    "frames": [{"t": 2.0, "url": _dummy_png_data_url()}, {"t": 10.0, "url": _dummy_png_data_url()}],
                },
                "model": "openai/gpt-6.2-sol",
            },
        )
    assert resp.status_code == 200
    events = [
        json.loads(line[5:].strip())
        for line in resp.text.splitlines()
        if line.startswith("data:")
    ]
    result_ev = next(ev for ev in events if ev.get("type") == "result")
    assert result_ev["model"] == "openai/gpt-6.2-sol"
    assert result_ev["result"]["duration"] == 60
    assert "function render" in result_ev["result"]["code"]
    imgs = captured.get("images")
    assert isinstance(imgs, list) and len(imgs) == 3
    assert "DROPS" in str(captured.get("user_prompt")).upper()


def test_motion_code_step_blocks_denylisted_model() -> None:
    app = create_app(settings=_xkiro_test_settings())
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/motion/code-step",
            json={
                "prompt": "Kinetic title",
                "comp": {"W": 1080, "H": 1920, "duration": 15, "fps": 30},
                "model": "gemini-3.8-flash",
            },
        )
    assert resp.status_code == 400


def test_director_and_storyboard_and_motion_spec_endpoints() -> None:
    async def _fake_complete(**kwargs):
        sys_p = kwargs.get("system_prompt", "")
        if sys_p.startswith("You are a film director"):
            return json.dumps({"title": "Neon Reel", "logline": "A sleek reel", "aspect": "9:16", "look": "Teal amber", "shots": []})
        if sys_p.startswith("You direct HINA"):
            return json.dumps({"preset": "katana", "title": "SIGNAL LOST", "duration": 30, "fps": 60, "aspect": "9:16", "params": {}})
        if sys_p.startswith("You are an exacting creative critic"):
            return json.dumps({"score": 9.5, "strengths": ["Crisp cuts"], "fixes": []})
        return json.dumps({"thought": "All set.", "plan": [{"title": "Draft", "done": True}], "calls": [], "done": True, "final": "Done!"})

    fake_llm = MagicMock()
    fake_llm.model = "openai/gpt-6.2-sol"
    fake_llm._observed_model = "openai/gpt-6.2-sol"
    fake_llm.complete_raw_agentic = AsyncMock(side_effect=_fake_complete)
    fake_router = MagicMock()
    fake_router.llm.return_value = fake_llm

    app = create_app(settings=_xkiro_test_settings())
    with (
        patch("hinaa_api.services.ProviderRouter", return_value=fake_router),
        TestClient(app) as client,
    ):
        r1 = client.post("/api/v1/cinema/storyboard-draft", json={"brief": "Katana chase", "model": "openai/gpt-6.2-sol"})
        assert r1.status_code == 200 and r1.json()["storyboard"]["title"] == "Neon Reel"

        r2 = client.post("/api/v1/motion/spec", json={"prompt": "30s katana title", "presets": [], "model": "openai/gpt-6.2-sol"})
        assert r2.status_code == 200 and r2.json()["spec"]["duration"] == 30

        r3 = client.post("/api/v1/director/review", json={"goal": "Reel", "kind": "motion", "content": "{}"})
        assert r3.status_code == 200 and r3.json()["result"]["score"] == 9.5

        r4 = client.post("/api/v1/director/step", json={"conversation": [{"role": "user", "content": "Make reel"}], "step": 1})
        assert r4.status_code == 200 and '"done": true' in r4.text.lower()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg binary required for real MP4 export test")
def test_export_motion_mp4_real_ffmpeg_mux_with_song() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        vid = tmp / "canvas.webm"
        aud = tmp / "song.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=360x640:r=30:d=1.0", "-c:v", "libvpx-vp9", str(vid)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.0", str(aud)],
            check=True,
            capture_output=True,
        )
        app = create_app(settings=_xkiro_test_settings())
        with TestClient(app) as client:
            with vid.open("rb") as vf, aud.open("rb") as af:
                resp = client.post(
                    "/api/v1/motion/export-mp4",
                    files={"video": ("capture.webm", vf, "video/webm"), "audio": ("song.wav", af, "audio/wav")},
                    data={"fps": "30", "duration": "1.0", "title": "Katana Test"},
                )
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "video/mp4"
        assert resp.headers["x-hina-video-codec"] == "h264"
        assert resp.headers["x-hina-audio-codec"] == "aac"
        assert resp.headers["x-hina-ffprobe-verified"] == "true"
        assert len(resp.content) > 1000
