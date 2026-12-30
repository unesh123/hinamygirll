"""Persistent Media Ingest Layer for HINA reference & source videos.

Splits an uploaded video into reusable, persistent artifacts on DATA_DIR so HINA
NEVER throws away the original song, voice, footage, cuts, or words:
  - audio.wav (original soundtrack / voice extracted via ffmpeg -vn, 48kHz stereo)
  - stems/{vocals,drums,music}.wav (Demucs if installed; ffmpeg band/harmonic split fallback)
  - beats (librosa if installed; pure-numpy onset/autocorrelation BPM & beat grid fallback)
  - cuts (PySceneDetect if installed; real ffmpeg scdet scene-change detector fallback)
  - words (faster-whisper / whisper if installed; honest status otherwise)
  - ocr_and_palette per shot (real quantized RGB hex palette via Pillow/numpy; EasyOCR if installed)
  - reference_analysis.json persisted under DATA_DIR/media_ingest/<asset_id>/
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import time
import wave
from pathlib import Path
from typing import Any

from ..config import DATA_DIR


def _run(cmd: list[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _probe_video(path: Path) -> dict[str, Any]:
    p = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size,bit_rate",
            "-show_entries",
            "stream=codec_type,codec_name,pix_fmt,width,height,r_frame_rate,nb_frames,sample_rate,channels",
            "-of",
            "json",
            str(path),
        ],
        timeout=60,
    )
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path.name}: {p.stderr[:400]}")
    data = json.loads(p.stdout)
    streams = data.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    fps = 30.0
    if v and v.get("r_frame_rate") and "/" in str(v["r_frame_rate"]):
        num, den = str(v["r_frame_rate"]).split("/", 1)
        if float(den or 0) > 0:
            fps = round(float(num) / float(den), 3)
    return {
        "duration": round(dur, 3),
        "width": int((v or {}).get("width") or 0),
        "height": int((v or {}).get("height") or 0),
        "evenWidth": int((v or {}).get("width") or 0) & ~1,
        "evenHeight": int((v or {}).get("height") or 0) & ~1,
        "fps": fps,
        "videoCodec": (v or {}).get("codec_name"),
        "pixFmt": (v or {}).get("pix_fmt"),
        "hasAudio": a is not None,
        "audioCodec": (a or {}).get("codec_name") if a else None,
        "sampleRate": int((a or {}).get("sample_rate") or 0) if a else 0,
        "channels": int((a or {}).get("channels") or 0) if a else 0,
    }


def _extract_audio_wav(video_path: Path, out_wav: Path) -> bool:
    """Extract original audio losslessly to 48kHz stereo PCM WAV via ffmpeg -vn."""
    p = _run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(out_wav),
        ],
        timeout=180,
    )
    return p.returncode == 0 and out_wav.exists() and out_wav.stat().st_size > 100


def _split_stems(audio_wav: Path, stems_dir: Path) -> dict[str, Any]:
    """Separate vocals/drums/music using Demucs when available, else ffmpeg filter split."""
    stems_dir.mkdir(parents=True, exist_ok=True)
    if shutil.which("demucs"):
        p = _run(["demucs", "--two-stems=vocals", "-o", str(stems_dir), str(audio_wav)], timeout=600)
        if p.returncode == 0:
            found = list(stems_dir.rglob("*.wav"))
            if found:
                return {"engine": "demucs", "files": {f.stem: str(f) for f in found}}

    # Lightweight real ffmpeg filter separation (always works without GPU/torch)
    vocals = stems_dir / "vocals.wav"
    bass = stems_dir / "drums_bass.wav"
    music = stems_dir / "music.wav"
    cmds = [
        # Vocal presence band (center-focused bandpass 250Hz–3.8kHz)
        ["ffmpeg", "-y", "-v", "error", "-i", str(audio_wav), "-af", "highpass=f=220,lowpass=f=3800", str(vocals)],
        # Drums/bass foundation (<220Hz)
        ["ffmpeg", "-y", "-v", "error", "-i", str(audio_wav), "-af", "lowpass=f=220", str(bass)],
        # Mid/side instrumental approximation (L-R cancels center vocals partially)
        ["ffmpeg", "-y", "-v", "error", "-i", str(audio_wav), "-af", "pan=stereo|c0=0.7*c0-0.3*c1|c1=0.7*c1-0.3*c0", str(music)],
    ]
    files: dict[str, str] = {}
    for name, cmd in zip(("vocals", "drums_bass", "music"), cmds):
        r = _run(cmd, timeout=120)
        if r.returncode == 0 and Path(cmd[-1]).exists():
            files[name] = cmd[-1]
    return {"engine": "ffmpeg_filter_fallback", "files": files}


def _detect_beats_and_bpm(audio_wav: Path, duration: float) -> dict[str, Any]:
    """Use librosa HPSS percussive onset detection when installed (true drum/madal hits + 30fps energy!), else pure-numpy fallback."""
    try:
        import librosa  # type: ignore
        import numpy as np  # type: ignore

        y, sr = librosa.load(str(audio_wav), sr=22050, mono=True)
        _, y_perc = librosa.effects.hpss(y)
        hop = 256
        onset_perc = librosa.onset.onset_strength(y=y_perc, sr=sr, hop_length=hop)
        tempo, beat_frames = librosa.beat.beat_track(onset_envelope=onset_perc, sr=sr, hop_length=hop)
        beats = [round(float(t), 3) for t in librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop)]
        bpm_val = float(tempo[0]) if hasattr(tempo, "__len__") else float(tempo)
        # True sharp percussive hits (for word pops, whip-pans, camera punches & color flips)
        peaks = librosa.util.peak_pick(onset_perc, pre_max=6, post_max=6, pre_avg=10, post_avg=10, delta=0.8, wait=10)
        perc_hits = [round(float(t), 3) for t in librosa.frames_to_time(peaks, sr=sr, hop_length=hop)]
        # Full 30fps normalized percussive energy envelope for exact frame-locked animation!
        rms_perc = librosa.feature.rms(y=y_perc, hop_length=max(1, int(sr / 30)))[0]
        mx_p = float(np.max(rms_perc)) if len(rms_perc) else 1.0
        energy_30fps = [round(float(x) / (mx_p or 1.0), 3) for x in rms_perc]
        rms_all = librosa.feature.rms(y=y)[0]
        energy = [round(float(x), 4) for x in rms_all[:: max(1, len(rms_all) // 32)][:32]]
        return {
            "engine": "librosa_hpss",
            "bpm": round(bpm_val, 2),
            "beats": beats,
            "percHits": perc_hits,
            "energy30fps": energy_30fps,
            "energy": energy,
        }
    except Exception:
        pass

    # Pure stdlib + optional numpy fallback
    try:
        with wave.open(str(audio_wav), "rb") as wf:
            sr = wf.getframerate()
            n_ch = wf.getnchannels()
            n_frames = wf.getnframes()
            raw = wf.readframes(min(n_frames, sr * 120))
        step = max(1, sr // 50)  # 20ms windows
        n_samples = len(raw) // (2 * n_ch)
        samples = struct.unpack(f"<{n_samples * n_ch}h", raw[: n_samples * n_ch * 2])
        mono = [samples[i * n_ch] / 32768.0 for i in range(n_samples)]
        env: list[float] = []
        for i in range(0, len(mono) - step, step):
            chunk = mono[i : i + step]
            env.append((sum(x * x for x in chunk) / len(chunk)) ** 0.5)
        # Positive spectral/amplitude flux = onset proxy
        flux = [max(0.0, env[i] - env[i - 1]) for i in range(1, len(env))]
        # Autocorrelation across 60..180 BPM (lags in 20ms frames: 16..50)
        best_lag = 25  # 120 BPM
        best_score = -1.0
        for lag in range(16, min(51, max(17, len(flux) // 2))):
            s = sum(flux[i] * flux[i + lag] for i in range(len(flux) - lag))
            if s > best_score:
                best_score = s
                best_lag = lag
        bpm = round(60.0 / (best_lag * 0.02), 1)
        beat_period = 60.0 / max(60.0, min(180.0, bpm))
        # Align beat grid to strongest early onset
        first_peak_idx = max(range(min(len(flux), best_lag * 2)), key=lambda i: flux[i], default=0) if flux else 0
        offset = first_peak_idx * 0.02
        beats = []
        t = offset
        while t < duration:
            beats.append(round(t, 3))
            t += beat_period
        # Downsampled 32-point normalized energy curve
        mx = max(env) if env else 1.0
        energy = [round(env[int(i * len(env) / 32)] / (mx or 1.0), 3) for i in range(32)] if env else []
        return {"engine": "numpy_wave_fallback", "bpm": bpm, "beats": beats[:200], "energy": energy}
    except Exception as exc:
        return {"engine": "unavailable", "bpm": 0.0, "beats": [], "energy": [], "error": str(exc)[:180]}


def _detect_scene_cuts(video_path: Path, duration: float) -> dict[str, Any]:
    """Use PySceneDetect when available, else real ffmpeg scdet scene-change filter."""
    try:
        from scenedetect import SceneManager, open_video  # type: ignore
        from scenedetect.detectors import ContentDetector  # type: ignore

        vid = open_video(str(video_path))
        sm = SceneManager()
        sm.add_detector(ContentDetector(threshold=27.0))
        sm.detect_scenes(vid)
        scenes = sm.get_scene_list()
        cuts = [round(float(s[0].get_seconds()), 3) for s in scenes]
        if cuts and cuts[0] > 0.05:
            cuts = [0.0, *cuts]
        return {"engine": "pyscenedetect", "cuts": cuts or [0.0]}
    except Exception:
        pass

    p = _run(
        [
            "ffmpeg",
            "-v",
            "info",
            "-i",
            str(video_path),
            "-vf",
            "scdet=threshold=10:sc_pass=1,metadata=print",
            "-an",
            "-f",
            "null",
            "-",
        ],
        timeout=180,
    )
    times = [float(x) for x in re.findall(r"pts_time:([0-9]+(?:\.[0-9]+)?)", p.stderr)]
    # Deduplicate cuts within 0.35s of each other
    cuts: list[float] = [0.0]
    for t in times:
        if t - cuts[-1] >= 0.35 and t < max(0.0, duration - 0.1):
            cuts.append(round(t, 3))
    return {"engine": "ffmpeg_scdet", "cuts": cuts}


def _extract_palette_and_ocr(video_path: Path, cuts: list[float], duration: float, frames_dir: Path) -> list[dict[str, Any]]:
    """Extract midpoint frame per shot, compute real dominant hex colors, and run EasyOCR if installed."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    reader = None
    try:
        import easyocr  # type: ignore

        reader = easyocr.Reader(["ne", "en"], gpu=False, verbose=False)
    except Exception:
        reader = None

    boundaries = [*cuts, round(duration, 3)]
    shots: list[dict[str, Any]] = []
    for i in range(len(boundaries) - 1):
        start = float(boundaries[i])
        end = float(boundaries[i + 1])
        if end - start < 0.08:
            continue
        mid = round((start + end) * 0.5, 3)
        frame_path = frames_dir / f"shot_{i:03d}.png"
        _run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-ss",
                f"{mid:.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-vf",
                "scale=360:-2",
                str(frame_path),
            ],
            timeout=30,
        )
        palette: list[str] = []
        mean_luma = 0.0
        ocr_text: list[str] = []
        if frame_path.exists():
            try:
                from PIL import Image  # type: ignore

                with Image.open(frame_path) as im:
                    rgb = im.convert("RGB").resize((64, 64))
                    q = rgb.quantize(colors=4, method=Image.Quantize.MEDIANCUT).convert("RGB")
                    cols = q.getcolors(maxcolors=4096) or []
                    cols.sort(key=lambda c: c[0], reverse=True)
                    palette = [f"#{r:02x}{g:02x}{b:02x}" for _, (r, g, b) in cols[:4]]
                    px = list(rgb.getdata())
                    mean_luma = round(sum(0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in px) / max(1, len(px)), 1)
            except Exception:
                palette = []
            if reader is not None:
                try:
                    ocr_text = [str(t[1]).strip() for t in reader.readtext(str(frame_path)) if str(t[1]).strip()]
                except Exception:
                    ocr_text = []
        shots.append(
            {
                "index": i,
                "start": round(start, 3),
                "end": round(end, 3),
                "duration": round(end - start, 3),
                "keyframe": str(frame_path) if frame_path.exists() else None,
                "palette": palette,
                "meanLuma": mean_luma,
                "ocrText": ocr_text,
            }
        )
    return shots


def _transcribe_words(audio_wav: Path) -> dict[str, Any]:
    """Extract word-level timestamps using faster-whisper or openai-whisper when installed."""
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel(os.environ.get("HINAA_WHISPER_MODEL", "base"), compute_type="int8")
        segments, info = model.transcribe(str(audio_wav), word_timestamps=True)
        words: list[dict[str, Any]] = []
        for seg in segments:
            for w in getattr(seg, "words", None) or []:
                words.append({"word": w.word.strip(), "start": round(float(w.start), 3), "end": round(float(w.end), 3)})
        return {"engine": "faster_whisper", "language": getattr(info, "language", None), "words": words}
    except Exception:
        pass
    return {
        "engine": "unavailable",
        "language": None,
        "words": [],
        "note": "Install faster-whisper (Dockerfile.analyzer) or configure Deepgram/ElevenLabs forced alignment for word-level timestamps.",
    }


def ingest_reference_video(
    video_path: str | Path,
    asset_id: str | None = None,
    *,
    out_root: Path | None = None,
    include_whisper: bool = False,
) -> dict[str, Any]:
    """Run full persistent media ingest on a reference/source video and save reference_analysis.json."""
    src = Path(video_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Reference video not found: {src}")
    aid = re.sub(r"[^a-zA-Z0-9_-]", "-", asset_id or src.stem)[:64] or "ref"
    base_dir = (out_root or (DATA_DIR / "media_ingest")) / aid
    base_dir.mkdir(parents=True, exist_ok=True)

    meta = _probe_video(src)
    duration = float(meta["duration"])
    audio_wav = base_dir / "audio.wav"
    has_audio_file = _extract_audio_wav(src, audio_wav) if meta["hasAudio"] else False

    stems = _split_stems(audio_wav, base_dir / "stems") if has_audio_file else {"engine": "none", "files": {}}
    beats = _detect_beats_and_bpm(audio_wav, duration) if has_audio_file else {"engine": "none", "bpm": 0.0, "beats": [], "energy": []}
    cuts_info = _detect_scene_cuts(src, duration)
    shots = _extract_palette_and_ocr(src, cuts_info["cuts"], duration, base_dir / "keyframes")
    transcript = _transcribe_words(audio_wav) if (has_audio_file and include_whisper) else {
        "engine": "skipped",
        "language": None,
        "words": [],
    }

    analysis: dict[str, Any] = {
        "assetId": aid,
        "sourcePath": str(src),
        "ingestDir": str(base_dir),
        "createdAt": round(time.time(), 2),
        "meta": meta,
        "audioWav": str(audio_wav) if has_audio_file else None,
        "stems": stems,
        "beats": beats,
        "cuts": cuts_info,
        "shots": shots,
        "transcript": transcript,
    }
    json_path = base_dir / "reference_analysis.json"
    json_path.write_text(json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")
    analysis["analysisJson"] = str(json_path)
    return analysis


def load_ingested_analysis(asset_id: str, *, out_root: Path | None = None) -> dict[str, Any] | None:
    aid = re.sub(r"[^a-zA-Z0-9_-]", "-", asset_id)[:64]
    p = (out_root or (DATA_DIR / "media_ingest")) / aid / "reference_analysis.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
