"""Studio-grade frame-by-frame & audio-synced video analyzer for HINA.

Builds on `reference_analyzer.py` and `video_inspector.py` to produce:
- Stream metadata (`ffprobe` / `ffmpeg`)
- Exact scene/cut boundaries, pacing curve & cuts-per-minute
- Per-shot color palette, luminance, contrast, letterbox & typography cues
- `librosa` tempo (BPM), beat grid, onset curve & energy drops
- Optional `faster-whisper` word-level transcript (never fabricated)
- Optional `demucs` stem availability / separation flag
- Labeled contact sheet PNG saved for visual inspection
- `director_blueprint` mapping real beats, cuts & palette for MP4 synthesis
"""

from __future__ import annotations

import importlib.util
import json
import math
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from ..runtime_paths import project_root
from .extractors import _get_ffmpeg_bin
from .reference_analyzer import analyze_reference_video
from .video_inspector import _fmt_timecode, _probe_video_metadata


def _analyses_root() -> Path:
    root = project_root() / ".hina" / "video_analyses"
    root.mkdir(parents=True, exist_ok=True)
    return root


def probe_video_ml_capabilities() -> dict[str, bool]:
    """Report which local audio/video analysis packages are actually importable."""
    return {
        "faster_whisper": bool(importlib.util.find_spec("faster_whisper")),
        "demucs": bool(importlib.util.find_spec("demucs")),
        "librosa": bool(importlib.util.find_spec("librosa")),
        "soundfile": bool(importlib.util.find_spec("soundfile")),
        "cv2": bool(importlib.util.find_spec("cv2")),
        "numpy": bool(importlib.util.find_spec("numpy")),
    }


def _resample_list(vals: list[float], n: int = 32) -> list[float]:
    if not vals:
        return []
    if len(vals) == n:
        return [round(float(v), 4) for v in vals]
    out: list[float] = []
    for i in range(n):
        pos = (i / max(1, n - 1)) * (len(vals) - 1)
        lo = int(math.floor(pos))
        hi = min(len(vals) - 1, lo + 1)
        frac = pos - lo
        out.append(round(float(vals[lo] * (1.0 - frac) + vals[hi] * frac), 4))
    return out


def _extract_audio_wav(video_path: Path, ffmpeg_bin: str, out_wav: Path, sr: int = 22050) -> bool:
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(sr),
            "-f",
            "wav",
            str(out_wav),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=60,
    )
    return proc.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 1024


def _analyze_audio_numpy_fallback(wav_path: Path) -> dict[str, Any]:
    """Dependency-free BPM, beat-grid & energy-peak fallback using stdlib wave + numpy."""
    try:
        import wave
        import numpy as np

        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            raw = wf.readframes(wf.getnframes())
        if not raw or sr <= 0:
            return {"status": "empty", "reason": "no_audio_samples"}

        if sampwidth == 2:
            y = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        elif sampwidth == 4:
            y = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
        elif sampwidth == 1:
            y = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        else:
            return {"status": "unsupported", "reason": f"sampwidth_{sampwidth}"}

        if channels > 1:
            y = y.reshape(-1, channels).mean(axis=1)
        if y.size < sr // 2:
            return {"status": "empty", "reason": "audio_too_short"}

        hop = max(1, int(sr * 0.02))  # 20ms frames -> 50 Hz envelope
        n_frames = y.size // hop
        framed = y[: n_frames * hop].reshape(n_frames, hop)
        rms = np.sqrt(np.mean(np.square(framed), axis=1))
        onset = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
        onset_std = float(np.std(onset))
        if onset_std < 1e-6:
            return {"status": "empty", "reason": "silent_audio"}

        onset_centered = (onset - float(np.mean(onset))) / onset_std
        env_hz = sr / float(hop)
        min_lag = max(1, int(env_hz * 60.0 / 180.0))
        max_lag = min(onset_centered.size - 1, int(env_hz * 60.0 / 60.0))
        best_lag = min_lag
        if max_lag > min_lag:
            ac = np.correlate(onset_centered, onset_centered, mode="full")[onset_centered.size - 1 :]
            window = ac[min_lag : max_lag + 1]
            best_lag = min_lag + int(np.argmax(window))
        bpm_val = round(float(60.0 * env_hz / max(1, best_lag)), 1)
        period_sec = 60.0 / max(40.0, bpm_val)
        duration = y.size / float(sr)

        rms_max = float(np.max(rms)) if rms.size else 1.0
        onset_max = float(np.max(onset)) if onset.size else 1.0
        rms_norm = [float(v / max(1e-6, rms_max)) for v in rms]
        onset_norm = [float(v / max(1e-6, onset_max)) for v in onset]

        # Align beat grid to strongest onset in first period
        first_n = min(onset.size, max(1, int(period_sec * env_hz)))
        phase_sec = float(int(np.argmax(onset[:first_n]))) / env_hz
        beat_times: list[float] = []
        t = phase_sec
        while t < duration and len(beat_times) < 180:
            beat_times.append(round(t, 3))
            t += period_sec

        peaks: list[float] = []
        ranked = sorted(enumerate(onset_norm), key=lambda kv: kv[1], reverse=True)
        for idx, score in ranked:
            if score < 0.45:
                break
            ts = round(idx / env_hz, 3)
            if all(abs(ts - p) >= 1.0 for p in peaks):
                peaks.append(ts)
            if len(peaks) >= 10:
                break
        peaks.sort()

        return {
            "status": "ok",
            "engine": "numpy_fallback",
            "bpm": bpm_val,
            "beat_count": len(beat_times),
            "beat_times_sec": beat_times,
            "energy_peaks_sec": peaks,
            "rms_curve": _resample_list(rms_norm, 32),
            "onset_curve": _resample_list(onset_norm, 32),
            "peak_amplitude": round(float(np.max(np.abs(y))), 4),
            "rms_mean": round(float(np.sqrt(np.mean(np.square(y)))), 4),
        }
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "reason": str(exc)[:240]}


def _analyze_audio_librosa(wav_path: Path) -> dict[str, Any]:
    """Extract BPM, beat grid, onset/RMS curves, and top energy drops via librosa (with pure-numpy fallback)."""
    if not importlib.util.find_spec("librosa"):
        return _analyze_audio_numpy_fallback(wav_path)
    try:
        import librosa
        import numpy as np

        y, sr = librosa.load(str(wav_path), sr=22050, mono=True)
        if y.size == 0:
            return {"status": "empty", "reason": "no_audio_samples"}

        tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
        bpm_val = float(np.atleast_1d(tempo)[0])
        beat_times = [round(float(t), 3) for t in librosa.frames_to_time(beat_frames, sr=sr)[:180]]

        rms = librosa.feature.rms(y=y)[0]
        rms_max = float(np.max(rms)) if rms.size else 1.0
        rms_norm = [float(v / max(1e-6, rms_max)) for v in rms]
        onset_env = librosa.onset.onset_strength(y=y, sr=sr)
        onset_max = float(np.max(onset_env)) if onset_env.size else 1.0
        onset_norm = [float(v / max(1e-6, onset_max)) for v in onset_env]
        times = librosa.times_like(onset_env, sr=sr)

        # Find strongest energy drops/peaks spaced >= 1.0s apart
        peaks: list[float] = []
        ranked = sorted(enumerate(onset_norm), key=lambda kv: kv[1], reverse=True)
        for idx, score in ranked:
            if score < 0.45:
                break
            t = round(float(times[idx]), 3)
            if all(abs(t - p) >= 1.0 for p in peaks):
                peaks.append(t)
            if len(peaks) >= 10:
                break
        peaks.sort()

        return {
            "status": "ok",
            "engine": "librosa",
            "bpm": round(bpm_val, 1),
            "beat_count": len(beat_times),
            "beat_times_sec": beat_times,
            "energy_peaks_sec": peaks,
            "rms_curve": _resample_list(rms_norm, 32),
            "onset_curve": _resample_list(onset_norm, 32),
            "peak_amplitude": round(float(np.max(np.abs(y))), 4),
            "rms_mean": round(float(np.sqrt(np.mean(np.square(y)))), 4),
        }
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "reason": str(exc)[:240]}


def _transcribe_faster_whisper(wav_path: Path, model_size: str = "tiny") -> dict[str, Any]:
    """Optional word-level transcription via faster-whisper; honest on missing/error."""
    if not importlib.util.find_spec("faster_whisper"):
        return {"status": "unavailable", "reason": "faster_whisper_not_installed", "segments": []}
    try:
        from faster_whisper import WhisperModel

        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments, info = model.transcribe(str(wav_path), word_timestamps=True, vad_filter=True)
        seg_out: list[dict[str, Any]] = []
        words_out: list[dict[str, Any]] = []
        for seg in segments:
            text = (seg.text or "").strip()
            if not text:
                continue
            seg_out.append({
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
                "text": text,
            })
            for w in getattr(seg, "words", None) or []:
                words_out.append({
                    "start": round(float(w.start), 3),
                    "end": round(float(w.end), 3),
                    "word": (w.word or "").strip(),
                })
            if len(seg_out) >= 80:
                break
        return {
            "status": "ok",
            "engine": f"faster-whisper/{model_size}",
            "language": getattr(info, "language", None),
            "segments": seg_out,
            "word_count": len(words_out),
            "words": words_out[:240],
        }
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "reason": str(exc)[:240], "segments": []}


def _extract_optical_motion_stats(video_path: Path, duration: float, sample_fps: float = 2.0) -> dict[str, Any]:
    """Measure frame-level optical flow / motion stats with OpenCV if available."""
    if not importlib.util.find_spec("cv2"):
        return {"status": "unavailable"}
    try:
        import cv2
        import numpy as np

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return {"status": "error", "reason": "cv2_open_failed"}
        native_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        step = max(1, int(round(native_fps / max(0.5, sample_fps))))
        prev_gray = None
        flow_mags: list[float] = []
        sharpness_vals: list[float] = []
        idx = 0
        sampled = 0
        max_samples = 60
        while sampled < max_samples:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % step == 0:
                small = cv2.resize(frame, (180, 320) if frame.shape[0] > frame.shape[1] else (320, 180))
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                sharpness_vals.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))
                if prev_gray is not None:
                    flow = cv2.calcOpticalFlowFarneback(prev_gray, gray, None, 0.5, 2, 12, 2, 5, 1.1, 0)
                    mag, _ = cv2.cartToPolar(flow[..., 0], flow[..., 1])
                    flow_mags.append(float(np.mean(mag)))
                prev_gray = gray
                sampled += 1
            idx += 1
        cap.release()
        return {
            "status": "ok",
            "samples": sampled,
            "mean_optical_flow": round(float(np.mean(flow_mags)), 4) if flow_mags else 0.0,
            "peak_optical_flow": round(float(np.max(flow_mags)), 4) if flow_mags else 0.0,
            "mean_sharpness": round(float(np.mean(sharpness_vals)), 2) if sharpness_vals else 0.0,
            "optical_flow_curve": _resample_list(flow_mags, 32),
            "camera_energy": (
                "high_motion" if (flow_mags and float(np.mean(flow_mags)) >= 2.2)
                else ("moderate_motion" if (flow_mags and float(np.mean(flow_mags)) >= 0.8) else "calm_or_static")
            ),
        }
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "reason": str(exc)[:240]}


def _build_contact_sheet(
    video_path: Path,
    ffmpeg_bin: str,
    duration: float,
    out_path: Path,
    cut_times: list[float],
    max_tiles: int = 12,
) -> dict[str, Any]:
    """Extract evenly spaced + cut-anchored thumbnails into a labeled contact sheet PNG."""
    anchors: list[float] = [0.2]
    for c in cut_times:
        anchors.append(min(max(0.05, c + 0.12), max(0.2, duration - 0.15)))
    # Fill remaining evenly across duration
    target_n = min(max_tiles, max(6, int(round(duration / 2.5))))
    for i in range(target_n):
        anchors.append(round((i + 0.5) * (duration / target_n), 2))
    # Dedupe close timestamps
    chosen: list[float] = []
    for t in sorted(anchors):
        if not chosen or abs(t - chosen[-1]) >= max(0.4, duration / (max_tiles * 1.6)):
            chosen.append(round(min(max(0.05, t), max(0.1, duration - 0.1)), 2))
        if len(chosen) >= max_tiles:
            break

    tiles: list[tuple[float, Image.Image]] = []
    with tempfile.TemporaryDirectory(prefix="hina_cs_") as td:
        for i, t in enumerate(chosen):
            fp = Path(td) / f"f_{i:02d}.jpg"
            subprocess.run(
                [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-ss", str(t), "-i", str(video_path), "-frames:v", "1", "-vf", "scale=320:-2", str(fp)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=15,
            )
            if fp.is_file():
                with Image.open(fp) as im:
                    rgb = im.convert("RGB")
                    rgb.load()
                    tiles.append((t, rgb))

    if not tiles:
        return {"status": "empty", "path": None, "frame_count": 0}

    cols = 4 if len(tiles) >= 4 else len(tiles)
    rows = int(math.ceil(len(tiles) / cols))
    tw, th = tiles[0][1].size
    tw = min(tw, 320)
    th = min(th, 560)
    pad = 8
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * (th + 22) + (rows + 1) * pad), (10, 12, 18))
    draw = ImageDraw.Draw(sheet)
    for idx, (t, img) in enumerate(tiles):
        r, c = divmod(idx, cols)
        x = pad + c * (tw + pad)
        y = pad + r * (th + 22 + pad)
        fit = img.resize((tw, th), Image.Resampling.LANCZOS)
        sheet.paste(fit, (x, y))
        draw.text((x + 6, y + th + 4), f"{_fmt_timecode(t)}  (#{idx + 1})", fill=(210, 222, 240))
    sheet.save(out_path, format="PNG")
    return {"status": "ok", "path": str(out_path), "frame_count": len(tiles), "timestamps_sec": [t for t, _ in tiles]}


def _build_director_blueprint(
    style: dict[str, Any],
    audio: dict[str, Any],
    motion: dict[str, Any],
    transcript: dict[str, Any],
) -> dict[str, Any]:
    """Produce a grounded JSON edit/generation plan directly consumable by HINA MP4 tools."""
    duration = float(style.get("duration_seconds") or 0.0)
    cuts = list(style.get("cut_times_sec") or [])
    beats = list(audio.get("beat_times_sec") or [])
    bpm = audio.get("bpm")
    palette = list(style.get("dominant_palette") or [])

    # Snap recommended shots onto reference cuts or beat grid (first 30s)
    beat_snapped: list[float] = []
    if cuts:
        for c in cuts[:14]:
            if beats:
                nearest = min(beats, key=lambda b: abs(b - c))
                beat_snapped.append(round(nearest if abs(nearest - c) <= 0.35 else c, 3))
            else:
                beat_snapped.append(round(c, 3))
    elif beats:
        step = max(1, len(beats) // 8)
        beat_snapped = [round(b, 3) for b in beats[::step][:10]]

    return {
        "hook_window_sec": [0.0, round(min(2.2, duration * 0.25 if duration else 2.0), 2)],
        "target_aspect": style.get("aspect", "9:16"),
        "target_duration_sec": round(duration, 2),
        "pacing": style.get("pacing", "medium"),
        "camera_energy": motion.get("camera_energy", "unknown"),
        "bpm": bpm,
        "recommended_cut_times_sec": beat_snapped,
        "accent_color": style.get("suggested_accent", "#38bdf8"),
        "palette": palette,
        "grade": style.get("suggested_grade", "none"),
        "typography_style": style.get("typography_style_hint", "cinematic_title"),
        "has_speech_captions": bool(transcript.get("status") == "ok" and transcript.get("segments")),
        "caption_cues": (transcript.get("segments") or [])[:12],
    }


def analyze_video_deep(
    *,
    video_path: str | Path,
    analysis_id: str | None = None,
    transcribe: bool = False,
    whisper_model: str = "tiny",
    scene_threshold: float = 0.28,
    sample_count: int = 24,
) -> dict[str, Any]:
    """Run complete frame-by-frame + audio + optical-flow + contact-sheet analysis on a local video."""
    target = Path(video_path).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"Video file not found: {target.name}")

    aid = analysis_id or f"vid-{uuid.uuid4().hex[:12]}"
    out_dir = _analyses_root() / aid
    out_dir.mkdir(parents=True, exist_ok=True)

    ffmpeg_bin = _get_ffmpeg_bin()
    meta = _probe_video_metadata(str(target), ffmpeg_bin)
    duration = float(meta.get("duration_seconds") or 0.0)
    if duration <= 0.0:
        raise ValueError(f"Could not determine duration for video: {target.name}")

    # Visual style & scene cuts via existing analyzer (avoid duplication)
    style = analyze_reference_video(
        _verified_path=target,
        scene_threshold=scene_threshold,
        sample_count=sample_count,
    )

    # OpenCV optical flow & sharpness
    motion = _extract_optical_motion_stats(target, duration)

    # Audio extraction + librosa BPM/beat grid + optional faster-whisper
    audio: dict[str, Any] = {"status": "no_audio", "has_audio": False}
    transcript: dict[str, Any] = {"status": "skipped", "reason": "transcribe_false", "segments": []}
    if meta.get("has_audio"):
        with tempfile.TemporaryDirectory(prefix="hina_aud_") as td:
            wav = Path(td) / "audio.wav"
            if _extract_audio_wav(target, ffmpeg_bin, wav):
                audio = _analyze_audio_librosa(wav)
                audio["has_audio"] = True
                if transcribe:
                    transcript = _transcribe_faster_whisper(wav, model_size=whisper_model)
            else:
                audio = {"status": "extract_failed", "has_audio": True}
    else:
        transcript = {"status": "no_audio", "segments": []}

    # Labeled contact sheet PNG
    cs_path = out_dir / "contact_sheet.png"
    contact_sheet = _build_contact_sheet(
        target,
        ffmpeg_bin,
        duration,
        cs_path,
        cut_times=list(style.get("cut_times_sec") or []),
    )

    blueprint = _build_director_blueprint(style, audio, motion, transcript)
    result: dict[str, Any] = {
        "status": "ok",
        "analysis_id": aid,
        "source_file": target.name,
        "capabilities": probe_video_ml_capabilities(),
        "metadata": meta,
        "style": style,
        "motion": motion,
        "audio": audio,
        "transcript": transcript,
        "contact_sheet": {
            **contact_sheet,
            "url": f"/api/v1/video/analyses/{aid}/contact-sheet" if contact_sheet.get("status") == "ok" else None,
        },
        "director_blueprint": blueprint,
    }
    (out_dir / "analysis.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def get_analysis_contact_sheet_path(analysis_id: str) -> Path:
    safe_id = "".join(ch for ch in analysis_id if ch.isalnum() or ch in "-_")
    path = _analyses_root() / safe_id / "contact_sheet.png"
    if not path.is_file():
        raise FileNotFoundError(f"Contact sheet not found for analysis '{safe_id}'.")
    return path


def download_and_analyze_url(
    *,
    url: str,
    transcribe: bool = False,
    whisper_model: str = "tiny",
    max_filesize_mb: int = 150,
    timeout_sec: int = 90,
) -> dict[str, Any]:
    """Download a public reel/video via installed yt-dlp (no login/CAPTCHA bypass) and run deep analysis."""
    import shutil

    yt_dlp_bin = shutil.which("yt-dlp")
    if not yt_dlp_bin:
        return {"status": "unavailable", "reason": "yt-dlp is not installed on this server."}

    aid = f"vid-{uuid.uuid4().hex[:12]}"
    out_dir = _analyses_root() / aid
    out_dir.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(out_dir / "source.%(ext)s")

    proc = subprocess.run(
        [
            yt_dlp_bin,
            "--no-playlist",
            "--max-filesize",
            f"{max(10, min(250, max_filesize_mb))}M",
            "-f",
            "mp4/best[ext=mp4]/best",
            "-o",
            out_tmpl,
            url,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        timeout=max(20, min(180, timeout_sec)),
    )
    media_files = [
        p for p in out_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".mp4", ".webm", ".mkv", ".mov", ".m4v"}
    ]
    if proc.returncode != 0 or not media_files:
        err = (proc.stderr or proc.stdout or "").strip()[-400:]
        return {
            "status": "blocked_or_failed",
            "analysis_id": aid,
            "url": url,
            "error": err or f"yt-dlp exited with code {proc.returncode}. Platform may require login or restrict public download.",
        }

    result = analyze_video_deep(
        video_path=media_files[0],
        analysis_id=aid,
        transcribe=transcribe,
        whisper_model=whisper_model,
    )
    result["source_url"] = url
    result["downloaded_file"] = str(media_files[0])
    return result
