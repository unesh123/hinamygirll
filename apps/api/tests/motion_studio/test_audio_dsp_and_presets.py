"""Phases 5-6 verification: octave-folded BPM, downbeats, energy curve, analyze_audio, and v2 presets."""
from __future__ import annotations

import io
import math
import shutil
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from hinaa_api.creative.audio_beats import detect_beats_wav
from hinaa_api.creative.motion_presets import PRESET_NAMES, apply_preset, apply_preset_sequence
from hinaa_api.motion_studio.analysis import analyze_audio


def _make_click_wav(bpm: float = 128.0, duration: float = 6.0, sr: int = 22050) -> bytes:
    n = int(sr * duration)
    samples = np.zeros(n, dtype=np.float32)
    step = 60.0 / bpm
    t_beat = 0.25
    beat_idx = 0
    while t_beat < duration - 0.15:
        idx = int(t_beat * sr)
        freq = 90.0 if (beat_idx % 4 == 0) else 660.0
        amp = 0.95 if (beat_idx % 4 == 0) else 0.55
        tt = np.arange(min(1200, n - idx), dtype=np.float32) / sr
        samples[idx : idx + len(tt)] += np.sin(2.0 * math.pi * freq * tt) * np.exp(-tt * 28.0) * amp
        t_beat += step
        beat_idx += 1
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def test_audio_beats_dsp_reports_bpm_confidence_downbeats_and_energy() -> None:
    wav_bytes = _make_click_wav(bpm=128.0, duration=6.0)
    res = detect_beats_wav(wav_bytes)
    assert 122.0 <= res["bpm"] <= 134.0
    assert res["bpm_confidence"] > 0.0
    assert len(res["downbeats_sec"]) >= 2
    assert len(res["energy_curve"]) >= 40
    assert max(res["energy_curve"]) == pytest.approx(1.0, abs=0.05)


def test_analyze_audio_includes_bpm_downbeats_and_energy(tmp_path: Path) -> None:
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg required")
    wav_path = tmp_path / "kick_120.wav"
    wav_path.write_bytes(_make_click_wav(bpm=120.0, duration=5.0))
    info = analyze_audio(wav_path, start=0, duration=5.0)
    assert info["bpm"] is not None
    assert 115.0 <= info["bpm"] <= 126.0
    assert isinstance(info["downbeats"], list) and len(info["downbeats"]) >= 1
    assert isinstance(info["energy_curve"], list) and len(info["energy_curve"]) >= 30


def test_all_12_presets_and_accent_sequence() -> None:
    assert {"katana_flurry", "halftone_manga", "light_leak", "film_burn"}.issubset(set(PRESET_NAMES))
    base = Image.new("RGB", (128, 96), (20, 24, 40))
    draw = ImageDraw.Draw(base)
    draw.rectangle([20, 18, 108, 76], fill=(70, 130, 210))
    base_arr = np.asarray(base)
    for preset in PRESET_NAMES:
        out = apply_preset(base, preset, progress=0.5, intensity=1.0)
        assert out.size == base.size
        assert not np.array_equal(np.asarray(out), base_arr), preset

    seq = apply_preset_sequence(
        [base, base.copy(), base.copy(), base.copy()],
        "light_leak",
        intensity=0.8,
        ease="expo",
        accent_progresses=[0.33, 0.9],
    )
    assert len(seq) == 4
    assert not np.array_equal(np.asarray(seq[0]), np.asarray(seq[-1]))
