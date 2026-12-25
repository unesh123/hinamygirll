"""Tests for Phases 2-4: reference_analyze, long-form 30-60s beat-synced director, and self-review critique/repair loop."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hinaa_api.agent.agentic_runner import DEFAULT_AGENTIC_TOOLS
from hinaa_api.main import app
from hinaa_api.media.extractors import _get_ffmpeg_bin
from hinaa_api.media.reference_analyzer import analyze_reference_video
from hinaa_api.remotion.director import direct_remotion_plan
from hinaa_api.remotion.self_review import (
    critique_rendered_video,
    measure_beat_sync,
    repair_spec_from_critique,
    run_self_review_loop,
)
from hinaa_api.tools.registry import registry


def _make_two_scene_video(out_path: Path, *, width: int = 360, height: int = 640, fps: int = 30) -> Path:
    """Create a real 3s MP4 with an unmistakable hard cut at 1.5s (dark cyan -> bright amber)."""
    ffmpeg_bin = _get_ffmpeg_bin()
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-f",
        "lavfi",
        "-i",
        f"color=c=#082f49:s={width}x{height}:d=1.5:r={fps}",
        "-f",
        "lavfi",
        "-i",
        f"color=c=#f59e0b:s={width}x{height}:d=1.5:r={fps}",
        "-filter_complex",
        "[0:v][1:v]concat=n=2:v=1:a=0[v]",
        "-map",
        "[v]",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(out_path),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    return out_path


def test_tools_registered_in_registry_and_agentic_runner() -> None:
    tools = registry.list_tools()
    assert "reference_analyze" in tools
    assert "remotion_critique_video" in tools
    assert "reference_analyze" in DEFAULT_AGENTIC_TOOLS
    assert "remotion_critique_video" in DEFAULT_AGENTIC_TOOLS


def test_reference_analyze_endpoint_detects_cut_palette_and_aspect(tmp_path: Path) -> None:
    ref_mp4 = _make_two_scene_video(tmp_path / "ref_two_scene.mp4", width=360, height=640, fps=30)

    with TestClient(app) as client:
        with ref_mp4.open("rb") as f:
            res = client.post(
                "/api/v1/reference/analyze",
                files={"file": ("ref_two_scene.mp4", f, "video/mp4")},
                data={"scene_threshold": "0.25", "sample_count": "16"},
            )
    assert res.status_code == 200, res.text
    profile = res.json()
    assert profile["uploaded_asset_id"]
    assert profile["aspect"] == "9:16"
    assert profile["duration_seconds"] == pytest.approx(3.0, abs=0.25)
    assert len(profile["cut_times_sec"]) >= 1
    assert any(abs(c - 1.5) <= 0.35 for c in profile["cut_times_sec"])
    assert profile["shot_count"] >= 2
    assert len(profile["dominant_palette"]) >= 2
    assert profile["suggested_grade"] in {"noir", "neon", "warmFilm", "tealOrange", "none"}
    assert len(profile["motion_energy_curve"]) == 32


def test_director_long_form_60s_and_reference_style_adoption() -> None:
    beats = [round(i * 0.5, 3) for i in range(121)]
    downbeats = [round(i * 2.0, 3) for i in range(31)]
    drops = [16.0, 32.0, 48.0]
    music = {
        "bpm": 120.0,
        "duration_seconds": 60.0,
        "beat_times_sec": beats,
        "downbeats_sec": downbeats,
        "drop_times_sec": drops,
    }
    ref_style = {
        "aspect": "9:16",
        "avg_shot_length_sec": 2.0,
        "pacing": "medium",
        "suggested_grade": "neon",
        "suggested_accent": "#22d3ee",
        "letterbox": True,
        "typography_style_hint": "bold_kinetic_slam",
    }

    plan = asyncio.run(
        direct_remotion_plan(
            "HINA\nRISE\nSLICE\nFOCUS\nIGNITE\nBEYOND",
            music=music,
            duration_seconds=60.0,
            fps=60,
            use_llm_director=False,
            reference_style=ref_style,
        )
    )
    spec = plan["spec"]
    assert spec["width"] == 1080
    assert spec["height"] == 1920
    assert spec["fps"] == 60
    assert spec["duration"] == pytest.approx(60.0, abs=0.1)
    assert spec["grade"] == "neon"
    assert spec["letterbox"] is True
    assert spec["shots"][0]["start"] == 0.0
    assert spec["shots"][-1]["end"] == pytest.approx(60.0, abs=0.1)
    assert len(spec["shots"]) >= 4


def test_beat_sync_critique_and_repair_snaps_drifted_cuts(tmp_path: Path) -> None:
    ref_mp4 = _make_two_scene_video(tmp_path / "render_out.mp4", width=360, height=640, fps=30)
    music = {
        "bpm": 120.0,
        "beat_times_sec": [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0],
        "downbeats_sec": [0.0, 2.0],
        "drop_times_sec": [1.5],
    }
    ref_style = {
        "avg_shot_length_sec": 1.5,
        "suggested_grade": "neon",
        "suggested_accent": "#22d3ee",
    }
    drifted_spec: dict[str, Any] = {
        "fps": 30,
        "width": 360,
        "height": 640,
        "duration": 3.0,
        "grade": "warmFilm",
        "shots": [
            {"id": "s1", "start": 0.0, "end": 1.28, "component": "KatanaSlice", "props": {"text": "HINA", "accent": "#ff0000"}, "transitionOut": "none"},
            {"id": "s2", "start": 1.28, "end": 3.0, "component": "SpeedLinesHit", "props": {"text": "GO", "accent": "#ff0000"}, "transitionOut": "none"},
        ],
    }

    bs_before = measure_beat_sync(drifted_spec, music)
    assert bs_before["measured"] is True
    assert bs_before["mean_error_ms"] > 120.0

    with TestClient(app) as client:
        res = client.post(
            "/api/v1/remotion/critique",
            json={
                "mp4_path": str(ref_mp4),
                "spec_json": drifted_spec,
                "reference_style": ref_style,
                "suggest_repair": True,
            },
        )
    assert res.status_code == 200, res.text
    crit = res.json()
    assert crit["status"] == "ok"
    assert isinstance(crit["score"], int)
    assert crit["repair_actions"]

    repaired, actions = repair_spec_from_critique(
        drifted_spec,
        [{"element": "beat_sync"}, {"element": "reference_palette"}],
        music=music,
        reference_style=ref_style,
    )
    assert actions
    assert repaired["grade"] == "neon"
    assert repaired["shots"][0]["props"]["accent"] == "#22d3ee"
    bs_after = measure_beat_sync(repaired, music)
    assert bs_after["mean_error_ms"] < bs_before["mean_error_ms"]


def test_self_review_loop_emits_events_and_repairs(tmp_path: Path) -> None:
    mp4 = _make_two_scene_video(tmp_path / "loop_out.mp4", width=360, height=640, fps=30)
    music = {
        "beat_times_sec": [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0],
        "downbeats_sec": [0.0, 1.5],
        "drop_times_sec": [1.5],
    }
    initial_spec = {
        "fps": 30,
        "width": 360,
        "height": 640,
        "duration": 3.0,
        "grade": "none",
        "shots": [
            {"id": "s1", "start": 0.0, "end": 1.25, "component": "KatanaSlice", "props": {"text": "HINA", "accent": "#ffffff"}, "transitionOut": "flash"},
            {"id": "s2", "start": 1.25, "end": 3.0, "component": "SpeedLinesHit", "props": {"text": "SYNC", "accent": "#ffffff"}, "transitionOut": "none"},
        ],
    }
    events: list[tuple[str, dict[str, Any]]] = []

    async def fake_render(spec: dict[str, Any], round_num: int) -> dict[str, Any]:
        return {"round": round_num, "receipt": {"mp4_path": str(mp4)}, "spec": spec}

    async def on_evt(kind: str, payload: dict[str, Any]) -> None:
        events.append((kind, payload))

    out = asyncio.run(
        run_self_review_loop(
            render_fn=fake_render,
            initial_spec=initial_spec,
            music=music,
            max_rounds=2,
            target_score=95,
            on_event=on_evt,
        )
    )
    assert len(out["critique_history"]) >= 1
    assert any(k == "critique.result" for k, _ in events)
    assert any(k == "inspect.result" for k, _ in events)
    if len(out["critique_history"]) == 2:
        assert any(k == "repair.round" for k, _ in events)
        assert out["critique_history"][1]["score"] >= out["critique_history"][0]["score"]
