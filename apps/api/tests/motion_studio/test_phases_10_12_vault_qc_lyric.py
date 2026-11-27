"""Phases 10-12 tests: opt-in MediaVault confinement, Temporal Frame QC, and Lyric Video beat alignment."""
from __future__ import annotations

import io
import math
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from hinaa_api.creative.lyric_video.spec import LyricLine, LyricVideoSpec, resolve_timeline
from hinaa_api.errors import HinaaError
from hinaa_api.motion_studio import MediaVault, evaluate_rendered_frames


def _write_wav(path: Path, bpm: float = 120.0, duration: float = 6.0, sr: int = 22050) -> None:
    n = int(sr * duration)
    samples = np.zeros(n, dtype=np.float32)
    step = 60.0 / bpm
    t = 0.3
    idx_b = 0
    while t < duration - 0.1:
        pos = int(t * sr)
        amp = 0.95 if idx_b % 4 == 0 else 0.5
        tt = np.arange(min(900, n - pos), dtype=np.float32) / sr
        samples[pos : pos + len(tt)] += np.sin(2.0 * math.pi * 110.0 * tt) * np.exp(-tt * 28.0) * amp
        t += step
        idx_b += 1
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    path.write_bytes(buf.getvalue())


def test_media_vault_starts_empty_and_enforces_root_confinement(tmp_path: Path) -> None:
    vault = MediaVault(db_path=tmp_path / "vault.db")
    assert vault.configured_roots == ()
    assert vault.search("") == []

    stock_root = tmp_path / "approved_stock"
    (stock_root / "tokyo").mkdir(parents=True)
    portrait_img = stock_root / "tokyo" / "neon_rain.png"
    landscape_img = stock_root / "cyber_horizon.jpg"
    Image.new("RGB", (540, 960), (20, 40, 80)).save(portrait_img)
    Image.new("RGB", (960, 540), (80, 20, 40)).save(landscape_img)

    outside_img = tmp_path / "outside_secret.png"
    Image.new("RGB", (100, 100), (255, 0, 0)).save(outside_img)
    symlink_escape = stock_root / "escape.png"
    symlink_escape.symlink_to(outside_img)

    summary = vault.index_roots([stock_root], source_license="cc0_local")
    assert summary["indexed"] == 2
    assert summary["skipped"] >= 1
    assert vault.search("neon", orientation="portrait")[0].filename == "neon_rain.png"
    assert vault.search("cyber", orientation="landscape")[0].filename == "cyber_horizon.jpg"

    asset = vault.search("neon")[0]
    ws_dir = tmp_path / "work"
    ws_dir.mkdir()
    rel = vault.stage_into_workspace(asset.asset_id, ws_dir)
    assert rel.startswith("vault-media/")
    assert (ws_dir / rel).is_file()


def test_evaluate_rendered_frames_qc_metrics_and_blank_rejection(tmp_path: Path) -> None:
    blank_dir = tmp_path / "blank"
    blank_dir.mkdir()
    for i in range(4):
        Image.new("RGB", (160, 90), (8, 8, 8)).save(blank_dir / f"frame_{i:05d}.jpg")
    with pytest.raises(HinaaError) as exc_info:
        evaluate_rendered_frames(blank_dir, 4)
    assert exc_info.value.code == "RENDER_QC_FAILED"

    anim_dir = tmp_path / "anim"
    anim_dir.mkdir()
    for i in range(8):
        im = Image.new("RGB", (240, 160), (12, 16, 28))
        dr = ImageDraw.Draw(im)
        dr.rectangle([10 + i * 18, 40, 60 + i * 18, 120], fill=(56, 189, 248))
        im.save(anim_dir / f"frame_{i:05d}.jpg")
    qc = evaluate_rendered_frames(anim_dir, 8)
    assert qc["sampled_frames"] == 4
    assert qc["peak_luma_stddev"] > 10.0
    assert qc["motion_delta"] > 1.0
    assert qc["warnings"] == []


def test_lyric_video_align_to_beats_snaps_line_entrances(tmp_path: Path) -> None:
    audio_file = tmp_path / "beat.wav"
    _write_wav(audio_file, bpm=120.0, duration=6.0)
    spec = LyricVideoSpec(
        title="Beat Aligned",
        audio_path=str(audio_file),
        align_to_beats=True,
        lines=[LyricLine(text="First"), LyricLine(text="Second"), LyricLine(text="Third")],
    )
    resolved, total = resolve_timeline(spec, 6.0)
    assert total == 6.0
    assert len(resolved) == 3
    assert resolved[0].start == 0.0
    assert resolved[-1].end == 6.0
    assert resolved[0].end == resolved[1].start
