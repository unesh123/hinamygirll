"""Tests for P25 beat-locked cuts, low-confidence fallback, 3-track FFmpeg mixing, and -14 LUFS."""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path

import pytest

from hinaa_api.motion_studio import (
    MotionComposition,
    analyze,
    measure_ebur128_loudness,
    mix_audio_tracks,
    normalize_and_mux_audio,
    plan_composition_from_brief,
)


def _write_beat_wav(path: Path, *, duration_s: float = 15.0, bpm: float = 120.0, amplitude: float = 0.85) -> None:
    sr = 22050
    n = int(round(duration_s * sr))
    beat_period = 60.0 / bpm
    samples = bytearray()
    for i in range(n):
        t = i / sr
        bt = t % beat_period
        # Sharp percussive transient every beat so onset flux locks onto BPM cleanly
        env = math.exp(-bt * 42.0) if bt < 0.14 else 0.0
        click = math.sin(2.0 * math.pi * 110.0 * bt) * env * amplitude
        bed = math.sin(2.0 * math.pi * 220.0 * t) * 0.03
        val = max(-32767, min(32767, int((click + bed) * 32000)))
        samples.extend(struct.pack("<hh", val, val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(samples))


def _write_irregular_ambient_wav(path: Path, *, duration_s: float = 8.0) -> None:
    sr = 22050
    n = int(round(duration_s * sr))
    irregular_spikes = {int(t * sr) for t in (0.04, 0.21, 1.37, 2.91, 4.44, 6.83)}
    samples = bytearray()
    for i in range(n):
        t = i / sr
        spike = 0.55 if any(abs(i - sp) < 120 for sp in irregular_spikes) else 0.0
        drone = 0.02 * math.sin(2.0 * math.pi * 110.0 * t)
        val = max(-32767, min(32767, int((spike + drone) * 32000)))
        samples.extend(struct.pack("<hh", val, val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(samples))


def _write_pad_sine_wav(path: Path, *, duration_s: float = 15.0, amplitude: float = 0.12) -> None:
    sr = 22050
    n = int(round(duration_s * sr))
    samples = bytearray()
    for i in range(n):
        t = i / sr
        val = max(-32767, min(32767, int(math.sin(2.0 * math.pi * 440.0 * t) * amplitude * 32000)))
        samples.extend(struct.pack("<hh", val, val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(samples))


def test_low_confidence_audio_falls_back_to_even_cuts_with_reason(tmp_path: Path) -> None:
    ambient_wav = tmp_path / "irregular_ambient.wav"
    _write_irregular_ambient_wav(ambient_wav, duration_s=8.0)

    grid = analyze(ambient_wav, total_duration=8.0, target_scenes=4, min_confidence=0.4)
    assert grid.cut_mode == "even_fallback"
    assert grid.confidence < 0.4
    assert grid.fallback_reason is not None
    assert "0.4" in grid.fallback_reason or "even" in grid.fallback_reason.lower()
    assert len(grid.cut_timestamps) == 3
    assert grid.cut_timestamps == pytest.approx([2.0, 4.0, 6.0], abs=0.05)


def test_beat_locked_analysis_and_planner_align_within_40ms(tmp_path: Path) -> None:
    beat_wav = tmp_path / "pulse_120.wav"
    _write_beat_wav(beat_wav, duration_s=15.0, bpm=120.0)

    grid = analyze(beat_wav, total_duration=15.0, target_scenes=4, min_confidence=0.4)
    assert grid.cut_mode == "beat_locked"
    assert grid.fallback_reason is None
    assert grid.confidence >= 0.4
    assert len(grid.cut_timestamps) == 3
    for cut_t in grid.cut_timestamps:
        nearest_dist = min(abs(cut_t - b) for b in grid.beats)
        assert nearest_dist <= 0.04

    comp, meta = plan_composition_from_brief(
        "Scene 1: SIGNAL ACTIVE; Scene 2: STAY CLOSE; Scene 3: MOVE FAST; Scene 4: HINA OS",
        aspect="16:9",
        duration_seconds=15.0,
        fps=30,
        accents=grid.beats,
        bpm=grid.bpm,
        downbeats=grid.downbeats,
        beat_grid=grid,
    )
    assert isinstance(comp, MotionComposition)
    assert meta["cut_mode"] == "beat_locked"
    assert len(comp.scenes) == 4
    assert len(comp.beat_cuts) == 3
    for cut_t in comp.beat_cuts:
        assert min(abs(cut_t - b) for b in grid.beats) <= 0.04


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg/ffprobe unavailable")
def test_15s_three_track_render_ebur128_and_beat_aligned_cuts(tmp_path: Path) -> None:
    track1 = tmp_path / "kick_120.wav"
    track2 = tmp_path / "sub_pad.wav"
    track3 = tmp_path / "high_spark.wav"
    _write_beat_wav(track1, duration_s=15.0, bpm=120.0, amplitude=0.75)
    _write_pad_sine_wav(track2, duration_s=15.0, amplitude=0.12)
    _write_beat_wav(track3, duration_s=15.0, bpm=120.0, amplitude=0.18)

    mixed_wav = tmp_path / "mixed_3track.wav"
    mix_audio_tracks([(track1, 0.9), (track2, 0.25), (track3, 0.4)], mixed_wav, duration_seconds=15.0)
    assert mixed_wav.exists() and mixed_wav.stat().st_size > 10000

    grid = analyze(mixed_wav, total_duration=15.0, target_scenes=4, min_confidence=0.4)
    assert grid.cut_mode == "beat_locked"
    assert len(grid.scene_durations) == 4

    # Render distinct solid-color MP4 scenes at exact beat-locked durations via FFmpeg concat
    colors = ["0x1e293b", "0x7c3aed", "0x0ea5e9", "0xf43f5e"]
    fps = 30
    seg_paths: list[Path] = []
    for idx, dur in enumerate(grid.scene_durations):
        seg = tmp_path / f"seg_{idx}.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", f"color=c={colors[idx]}:s=160x90:r={fps}:d={dur:.4f}",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(seg),
            ],
            check=True,
            timeout=30,
        )
        seg_paths.append(seg)

    concat_txt = tmp_path / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in seg_paths), encoding="utf-8")
    raw_mp4 = tmp_path / "raw_video.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps), str(raw_mp4),
        ],
        check=True,
        timeout=30,
    )

    final_mp4 = tmp_path / "final_15s_render.mp4"
    norm_res = normalize_and_mux_audio(
        raw_mp4,
        mixed_wav,
        final_mp4,
        target_lufs=-14.0,
        duration_seconds=15.0,
    )
    assert final_mp4.exists()

    # Verify duration and loudness directly on final encoded MP4
    probe = json.loads(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(final_mp4)],
            capture_output=True, text=True, check=True, timeout=30,
        ).stdout
    )
    dur_actual = float(probe["format"]["duration"])
    assert 14.5 <= dur_actual <= 15.2

    ebur = measure_ebur128_loudness(final_mp4)
    assert ebur["lufs_integrated"] == norm_res["lufs_integrated"]
    assert abs(float(ebur["lufs_integrated"]) - (-14.0)) <= 1.5

    # Inspect actual rendered frame color transitions to verify scene cuts land <= 40ms from beats
    frames_dir = tmp_path / "check_frames"
    frames_dir.mkdir(exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(final_mp4), "-vf", f"fps={fps}", str(frames_dir / "f_%05d.bmp"),
        ],
        check=True,
        timeout=30,
    )
    frame_files = sorted(frames_dir.glob("f_*.bmp"))
    assert len(frame_files) >= 430

    def _center_rgb(p: Path) -> tuple[int, int, int]:
        from PIL import Image
        with Image.open(p) as im:
            return im.getpixel((80, 45))[:3]

    observed_cuts: list[float] = []
    prev_rgb = _center_rgb(frame_files[0])
    for idx, fpath in enumerate(frame_files[1:], start=1):
        rgb = _center_rgb(fpath)
        diff = sum(abs(a - b) for a, b in zip(rgb, prev_rgb))
        if diff > 45:
            t_cut = idx / float(fps)
            if not observed_cuts or t_cut - observed_cuts[-1] > 0.25:
                observed_cuts.append(t_cut)
        prev_rgb = rgb

    assert len(observed_cuts) == 3
    for obs_t in observed_cuts:
        assert min(abs(obs_t - b) for b in grid.beats) <= 0.04
