"""Beat grid analysis, honest lyric line alignment, multi-track mixing, and EBU R128 loudness (P25)."""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field

from ..creative.audio_beats import detect_beats_file
from .reporting import parse_loudnorm_json

_EBUR128_SUMMARY_RE = re.compile(
    r"Summary:\s*[\s\S]*?Integrated loudness:\s*[\r\n]+\s*I:\s*([+-]?\d+(?:\.\d+)?)\s*LUFS"
    r"[\s\S]*?Loudness range:\s*[\r\n]+\s*LRA:\s*([+-]?\d+(?:\.\d+)?)\s*LU",
    re.MULTILINE,
)
_TRUE_PEAK_RE = re.compile(r"True peak:\s*[\r\n]+\s*Peak:\s*([+-]?\d+(?:\.\d+)?)\s*dBFS", re.MULTILINE)


class BeatGrid(BaseModel):
    bpm: float = 0.0
    beats: list[float] = Field(default_factory=list)
    downbeats: list[float] = Field(default_factory=list)
    confidence: float = 0.0
    duration_seconds: float = 0.0
    cut_timestamps: list[float] = Field(default_factory=list)
    scene_durations: list[float] = Field(default_factory=list)
    cut_mode: Literal["beat_locked", "even_fallback"] = "even_fallback"
    fallback_reason: str | None = None


def analyze(
    audio_path: str | Path,
    *,
    total_duration: float | None = None,
    target_scenes: int = 4,
    min_scene_duration: float = 0.4,
    min_confidence: float = 0.4,
    start_seconds: float = 0.0,
) -> BeatGrid:
    """Analyze audio beats via creative.audio_beats and select cut boundaries or an honest even fallback."""
    info = detect_beats_file(audio_path)
    full_dur = float(info.get("duration_seconds") or 0.0)
    window_dur = float(total_duration) if total_duration is not None else max(0.0, full_dur - max(0.0, start_seconds))
    window_dur = max(0.5, window_dur)

    raw_beats = [float(b) - start_seconds for b in (info.get("beat_times_sec") or [])]
    raw_downbeats = [float(d) - start_seconds for d in (info.get("downbeats_sec") or [])]
    beats = sorted({round(b, 4) for b in raw_beats if 0.0 <= b < window_dur})
    downbeats = sorted({round(d, 4) for d in raw_downbeats if 0.0 <= d < window_dur})
    confidence = float(info.get("bpm_confidence") or 0.0)
    bpm = float(info.get("bpm") or 0.0)
    scenes = max(1, int(target_scenes))

    def _even_grid(reason: str) -> BeatGrid:
        step = window_dur / scenes
        cuts = [round(step * i, 4) for i in range(1, scenes)]
        bounds = [0.0, *cuts, window_dur]
        durs = [round(bounds[i + 1] - bounds[i], 4) for i in range(scenes)]
        return BeatGrid(
            bpm=round(bpm, 2),
            beats=beats,
            downbeats=downbeats,
            confidence=round(confidence, 4),
            duration_seconds=round(window_dur, 4),
            cut_timestamps=cuts,
            scene_durations=durs,
            cut_mode="even_fallback",
            fallback_reason=reason,
        )

    if scenes == 1:
        return BeatGrid(
            bpm=round(bpm, 2),
            beats=beats,
            downbeats=downbeats,
            confidence=round(confidence, 4),
            duration_seconds=round(window_dur, 4),
            cut_timestamps=[],
            scene_durations=[round(window_dur, 4)],
            cut_mode="beat_locked" if confidence >= min_confidence else "even_fallback",
            fallback_reason=None if confidence >= min_confidence else f"bpm_confidence {confidence:.2f} < {min_confidence:.2f}",
        )

    if confidence < min_confidence:
        return _even_grid(
            f"bpm_confidence_below_threshold ({confidence:.2f} < {min_confidence:.2f}); fell back to even cuts"
        )

    needed = scenes - 1
    eligible_downbeats = [t for t in downbeats if min_scene_duration <= t <= window_dur - min_scene_duration]
    eligible_beats = [t for t in beats if min_scene_duration <= t <= window_dur - min_scene_duration]

    chosen_cuts: list[float] = []
    candidates = eligible_downbeats if len(eligible_downbeats) >= needed else eligible_beats
    if len(candidates) >= needed:
        # Greedily match ideal spaced positions to closest real beat timestamp without violating min_scene_duration
        selected: list[float] = []
        last_t = 0.0
        for idx in range(needed):
            target_t = (idx + 1) * (window_dur / scenes)
            remaining_after = needed - idx - 1
            valid = [
                c for c in candidates
                if c - last_t >= min_scene_duration
                and (window_dur - c) >= min_scene_duration * (remaining_after + 1)
            ]
            if not valid:
                selected = []
                break
            pick = min(valid, key=lambda c: abs(c - target_t))
            selected.append(round(pick, 4))
            last_t = pick
        chosen_cuts = selected

    if len(chosen_cuts) != needed:
        return _even_grid(
            f"insufficient_beat_spacing (found {len(candidates)} candidate beats for {needed} cuts); fell back to even cuts"
        )

    bounds = [0.0, *chosen_cuts, window_dur]
    scene_durs = [round(bounds[i + 1] - bounds[i], 4) for i in range(scenes)]
    return BeatGrid(
        bpm=round(bpm, 2),
        beats=beats,
        downbeats=downbeats,
        confidence=round(confidence, 4),
        duration_seconds=round(window_dur, 4),
        cut_timestamps=chosen_cuts,
        scene_durations=scene_durs,
        cut_mode="beat_locked",
        fallback_reason=None,
    )


def snap_timestamp_to_beats(t_sec: float, beats: list[float], *, max_snap_s: float = 0.25) -> float:
    """Snap a candidate timestamp to its closest detected beat if within max_snap_s."""
    if not beats:
        return round(t_sec, 4)
    nearest = min(beats, key=lambda b: abs(b - t_sec))
    if abs(nearest - t_sec) <= max_snap_s:
        return round(float(nearest), 4)
    return round(t_sec, 4)


def align_lyrics_to_audio(
    lines: list[str],
    beat_grid: BeatGrid | None = None,
    *,
    audio_path: str | Path | None = None,
    total_duration: float | None = None,
    forced_aligner: Callable[[list[str], str | Path | None], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Align lyric lines honestly: delegate to configured forced aligner or label 'line_proportion_beat_snapped'."""
    cleaned = [str(ln).strip() for ln in lines if str(ln).strip()]
    if not cleaned:
        raise ValueError("At least one non-empty lyric line is required")

    if forced_aligner is not None:
        aligned = forced_aligner(cleaned, audio_path)
        return {
            "alignment_mode": "forced_aligner",
            "word_level": True,
            "lines": aligned,
            "note": "Aligned using configured external forced aligner.",
        }

    grid = beat_grid
    if grid is None and audio_path is not None:
        grid = analyze(audio_path, total_duration=total_duration, target_scenes=max(1, len(cleaned)))

    dur = float(total_duration or (grid.duration_seconds if grid else max(2.0, len(cleaned) * 2.5)))
    dur = max(0.8, dur)
    beats = grid.beats if grid and grid.cut_mode == "beat_locked" else []

    weights = [max(1, len(re.findall(r"\S+", ln))) for ln in cleaned]
    total_w = float(sum(weights))
    boundaries = [0.0]
    acc = 0.0
    for idx, w in enumerate(weights[:-1]):
        acc += (w / total_w) * dur
        min_prev = boundaries[-1] + 0.35
        max_next = dur - 0.35 * (len(cleaned) - idx - 1)
        snapped = snap_timestamp_to_beats(acc, beats, max_snap_s=min(0.35, dur / (len(cleaned) * 2.0)))
        clamped = round(max(min_prev, min(max_next, snapped)), 4)
        boundaries.append(clamped)
    boundaries.append(round(dur, 4))

    resolved = [
        {
            "index": i,
            "text": text,
            "start": boundaries[i],
            "end": boundaries[i + 1],
            "word_timestamps": None,
        }
        for i, text in enumerate(cleaned)
    ]
    return {
        "alignment_mode": "line_proportion_beat_snapped",
        "word_level": False,
        "bpm": grid.bpm if grid else 0.0,
        "beat_confidence": grid.confidence if grid else 0.0,
        "cut_mode": grid.cut_mode if grid else "even_fallback",
        "lines": resolved,
        "note": (
            "No word-level forced aligner configured (whisperx/aeneas); lines distributed by word proportion "
            + ("and snapped to detected beats." if beats else "over total duration.")
        ),
    }


def measure_ebur128_loudness(media_path: str | Path) -> dict[str, float | None]:
    """Run FFmpeg ebur128 measurement on a media file and parse integrated LUFS & LRA."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required for EBU R128 loudness measurement")
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-i", str(media_path), "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg ebur128 failed: {proc.stderr[-400:]}")
    match = _EBUR128_SUMMARY_RE.search(proc.stderr or "")
    if not match:
        raise RuntimeError(f"Could not parse ebur128 summary from ffmpeg stderr: {(proc.stderr or '')[-400:]}")
    tp_match = _TRUE_PEAK_RE.search(proc.stderr or "")
    return {
        "lufs_integrated": float(match.group(1)),
        "lra": float(match.group(2)),
        "true_peak_dbtp": float(tp_match.group(1)) if tp_match else None,
    }


def mix_audio_tracks(
    tracks: list[tuple[str | Path, float]],
    out_wav: str | Path,
    *,
    duration_seconds: float,
) -> Path:
    """Mix N audio tracks cleanly in FFmpeg with explicit per-track gain weights into a stereo WAV."""
    if not tracks:
        raise ValueError("tracks must not be empty")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required to mix audio tracks")
    out_path = Path(out_wav)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    cmd: list[str] = [ffmpeg, "-y", "-loglevel", "error"]
    filter_parts: list[str] = []
    mix_labels: list[str] = []
    for idx, (track_path, weight) in enumerate(tracks):
        cmd.extend(["-i", str(track_path)])
        gain = max(0.0, float(weight))
        label = f"a{idx}"
        filter_parts.append(
            f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={gain:.4f},apad=whole_dur={duration_seconds:.3f}[{label}]"
        )
        mix_labels.append(f"[{label}]")
    filter_complex = ";".join(filter_parts) + f";{''.join(mix_labels)}amix=inputs={len(tracks)}:duration=first:normalize=0,atrim=0:{duration_seconds:.3f}[out]"
    cmd.extend(["-filter_complex", filter_complex, "-map", "[out]", "-c:a", "pcm_s16le", str(out_path)])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg multi-track mix failed: {proc.stderr[-400:]}")
    return out_path


def normalize_and_mux_audio(
    video_path: str | Path,
    audio_path: str | Path,
    out_path: str | Path,
    *,
    target_lufs: float = -14.0,
    target_tp: float = -1.5,
    duration_seconds: float | None = None,
    audio_start_seconds: float = 0.0,
) -> dict[str, Any]:
    """Two-pass EBU R128 linear loudnorm + mux onto video stream + verified post-encode LUFS."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required for loudness normalization and muxing")

    vpath = Path(video_path)
    apath = Path(audio_path)
    opath = Path(out_path)
    opath.parent.mkdir(parents=True, exist_ok=True)

    loop_input = False
    if duration_seconds is not None and audio_start_seconds <= 0.0:
        ffprobe_bin = shutil.which("ffprobe")
        if ffprobe_bin:
            pr = subprocess.run(
                [ffprobe_bin, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(apath)],
                capture_output=True, text=True, timeout=15, check=False,
            )
            try:
                src_dur = float((pr.stdout or "").strip() or "0")
                if 0.1 < src_dur < (float(duration_seconds) - 0.15):
                    loop_input = True
            except Exception:
                pass

    pass1_cmd = [ffmpeg, "-y", "-hide_banner"]
    if audio_start_seconds > 0:
        pass1_cmd.extend(["-ss", f"{audio_start_seconds:.3f}"])
    elif loop_input:
        pass1_cmd.extend(["-stream_loop", "-1"])
    pass1_cmd.extend(["-i", str(apath)])
    if duration_seconds is not None:
        pass1_cmd.extend(["-t", f"{duration_seconds:.3f}"])
    pass1_cmd.extend([
        "-af", f"loudnorm=I={target_lufs:.2f}:TP={target_tp:.2f}:LRA=11:print_format=json",
        "-f", "null", "-",
    ])
    p1 = subprocess.run(pass1_cmd, capture_output=True, text=True, timeout=120, check=False)
    if p1.returncode != 0:
        raise RuntimeError(f"ffmpeg loudnorm pass 1 failed: {p1.stderr[-400:]}")
    stats1 = parse_loudnorm_json(p1.stderr, target_lufs=target_lufs) or {}

    if all(k in stats1 for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")) and math.isfinite(float(stats1["input_i"])):
        needed_gain = target_lufs - float(stats1["input_i"])
        projected_tp = float(stats1["input_tp"]) + needed_gain
        if projected_tp <= (target_tp - 0.5):
            af = (
                f"loudnorm=I={target_lufs:.2f}:TP={target_tp:.2f}:LRA=11:"
                f"measured_I={stats1['input_i']:.2f}:measured_TP={stats1['input_tp']:.2f}:"
                f"measured_LRA={stats1['input_lra']:.2f}:measured_thresh={stats1['input_thresh']:.2f}:"
                f"offset={stats1['target_offset']:.2f}:linear=true:print_format=json"
            )
        else:
            # High crest factor: gently tame transient peaks so loudnorm reaches target LUFS without TP clipping
            af = f"acompressor=threshold=-20dB:ratio=4:attack=2:release=50,loudnorm=I={target_lufs:.2f}:TP={target_tp:.2f}:LRA=11:print_format=json"
    else:
        af = f"loudnorm=I={target_lufs:.2f}:TP={target_tp:.2f}:LRA=11:print_format=json"

    with tempfile.TemporaryDirectory(prefix="hinaa_loudnorm_") as tmp:
        norm_wav = Path(tmp) / "normalized.wav"
        p2_cmd = [ffmpeg, "-y", "-hide_banner"]
        if audio_start_seconds > 0:
            p2_cmd.extend(["-ss", f"{audio_start_seconds:.3f}"])
        elif loop_input:
            p2_cmd.extend(["-stream_loop", "-1"])
        p2_cmd.extend(["-i", str(apath)])
        if duration_seconds is not None:
            p2_cmd.extend(["-t", f"{duration_seconds:.3f}"])
        p2_cmd.extend(["-af", af, "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(norm_wav)])
        p2 = subprocess.run(p2_cmd, capture_output=True, text=True, timeout=120, check=False)
        if p2.returncode != 0:
            raise RuntimeError(f"ffmpeg loudnorm pass 2 failed: {p2.stderr[-400:]}")
        stats2 = parse_loudnorm_json(p2.stderr, target_lufs=target_lufs)

        pre_check = measure_ebur128_loudness(norm_wav)
        if abs(float(pre_check["lufs_integrated"] or 0.0) - target_lufs) > 1.0:
            comp_af = (
                f"acompressor=threshold=-20dB:ratio=4:attack=2:release=50,"
                f"loudnorm=I={target_lufs:.2f}:TP={target_tp:.2f}:LRA=11:print_format=json"
            )
            comp_wav = Path(tmp) / "compressed_normalized.wav"
            p3_cmd = [ffmpeg, "-y", "-hide_banner"]
            if audio_start_seconds > 0:
                p3_cmd.extend(["-ss", f"{audio_start_seconds:.3f}"])
            elif loop_input:
                p3_cmd.extend(["-stream_loop", "-1"])
            p3_cmd.extend(["-i", str(apath)])
            if duration_seconds is not None:
                p3_cmd.extend(["-t", f"{duration_seconds:.3f}"])
            p3_cmd.extend(["-af", comp_af, "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(comp_wav)])
            p3 = subprocess.run(p3_cmd, capture_output=True, text=True, timeout=120, check=False)
            if p3.returncode == 0 and comp_wav.exists():
                norm_wav = comp_wav
                stats2 = parse_loudnorm_json(p3.stderr, target_lufs=target_lufs) or stats2

        mux_cmd = [
            ffmpeg, "-y", "-loglevel", "error",
            "-i", str(vpath), "-i", str(norm_wav),
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart",
        ]
        if duration_seconds is not None:
            mux_cmd.extend(["-t", f"{duration_seconds:.3f}"])
        mux_cmd.append(str(opath))
        mux_proc = subprocess.run(mux_cmd, capture_output=True, text=True, timeout=120, check=False)
        if mux_proc.returncode != 0:
            raise RuntimeError(f"ffmpeg mux failed: {mux_proc.stderr[-400:]}")

    measured = measure_ebur128_loudness(opath)
    return {
        "out_path": str(opath),
        "target_lufs": target_lufs,
        "lufs_integrated": measured["lufs_integrated"],
        "lra": measured["lra"],
        "true_peak_dbtp": measured["true_peak_dbtp"],
        "loudnorm": stats2 or stats1,
    }
