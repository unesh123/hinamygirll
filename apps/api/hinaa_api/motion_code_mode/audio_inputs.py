"""M5 Audio Data as Code Inputs: beats, downbeats, onsets, sections/drops, per-frame band energy, lyrics timing."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np

from ..creative.audio_beats import detect_beats_file
from ..motion_studio.audio_track import snap_timestamp_to_beats
from ..music.pipeline import analyze_music_track


def _decode_wav_mono(audio_path: Path, sample_rate: int = 22050, max_seconds: float | None = None) -> tuple[np.ndarray, int]:
    """Decode any audio/media file to mono float32 numpy samples via ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if audio_path.suffix.lower() == ".wav" and not ffmpeg:
        with wave.open(str(audio_path), "rb") as wf:
            ch = wf.getnchannels()
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            if ch > 1:
                arr = arr.reshape(-1, ch).mean(axis=1)
            return arr, sr

    if not ffmpeg:
        return np.zeros(sample_rate, dtype=np.float32), sample_rate

    with tempfile.TemporaryDirectory(prefix="hina_m5_wav_") as td:
        out_wav = Path(td) / "mono.wav"
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(audio_path)]
        if max_seconds and max_seconds > 0:
            cmd.extend(["-t", f"{max_seconds:.3f}"])
        cmd.extend(["-ac", "1", "-ar", str(sample_rate), "-c:a", "pcm_s16le", str(out_wav)])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        if proc.returncode != 0 or not out_wav.is_file():
            return np.zeros(sample_rate, dtype=np.float32), sample_rate
        with wave.open(str(out_wav), "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            return arr, sr


def compute_per_frame_band_energy(
    samples: np.ndarray,
    sr: int,
    *,
    duration: float,
    fps: int = 60,
) -> dict[str, Any]:
    """Compute per-frame (bass 20-250Hz, mid 250-4000Hz, high 4000-11025Hz, energy) using windowed FFT."""
    total_frames = max(1, int(math.ceil(duration * fps)))
    n_samples = len(samples)
    if n_samples < 64:
        frames = [
            {"frame": f, "t": round(f / fps, 4), "energy": 0.0, "bass": 0.0, "mid": 0.0, "high": 0.0}
            for f in range(total_frames)
        ]
        return {"fps": fps, "total_frames": total_frames, "frames": frames}

    win_size = 2048
    hann = np.hanning(win_size).astype(np.float32)
    freqs = np.fft.rfftfreq(win_size, d=1.0 / max(1, sr))
    bass_mask = (freqs >= 20.0) & (freqs < 250.0)
    mid_mask = (freqs >= 250.0) & (freqs < 4000.0)
    high_mask = freqs >= 4000.0

    raw_bass = np.zeros(total_frames, dtype=np.float32)
    raw_mid = np.zeros(total_frames, dtype=np.float32)
    raw_high = np.zeros(total_frames, dtype=np.float32)
    raw_rms = np.zeros(total_frames, dtype=np.float32)

    for f in range(total_frames):
        center = int((f / fps) * sr)
        start = center - win_size // 2
        if start >= n_samples:
            break
        seg = np.zeros(win_size, dtype=np.float32)
        src_start = max(0, start)
        src_end = min(n_samples, start + win_size)
        dst_start = src_start - start
        if src_end > src_start:
            seg[dst_start : dst_start + (src_end - src_start)] = samples[src_start:src_end]
        raw_rms[f] = float(np.sqrt(np.mean(seg * seg)))
        spec = np.abs(np.fft.rfft(seg * hann))
        if np.any(bass_mask):
            raw_bass[f] = float(np.mean(spec[bass_mask]))
        if np.any(mid_mask):
            raw_mid[f] = float(np.mean(spec[mid_mask]))
        if np.any(high_mask):
            raw_high[f] = float(np.mean(spec[high_mask]))

    def _norm(arr: np.ndarray) -> np.ndarray:
        p98 = float(np.percentile(arr, 98)) if np.any(arr > 0) else 1.0
        scale = max(1e-6, p98)
        return np.clip(arr / scale, 0.0, 1.0)

    nb = _norm(raw_bass)
    nm = _norm(raw_mid)
    nh = _norm(raw_high)
    ne = _norm(raw_rms)

    frames = [
        {
            "frame": int(f),
            "t": round(f / fps, 4),
            "energy": round(float(ne[f]), 4),
            "bass": round(float(nb[f]), 4),
            "mid": round(float(nm[f]), 4),
            "high": round(float(nh[f]), 4),
        }
        for f in range(total_frames)
    ]
    return {"fps": fps, "total_frames": total_frames, "frames": frames}


def _detect_onsets(samples: np.ndarray, sr: int, *, duration: float, beats: list[float]) -> list[float]:
    """Compute spectral flux / energy peaks as onset timestamps in seconds."""
    if len(samples) < 512:
        return list(beats)
    hop = max(256, int(0.02 * sr))
    rms = [
        float(np.sqrt(np.mean(samples[i : i + hop] ** 2)))
        for i in range(0, max(1, len(samples) - hop), hop)
    ]
    if len(rms) < 4:
        return list(beats)
    flux = [max(0.0, rms[i] - rms[i - 1]) for i in range(1, len(rms))]
    thresh = float(np.mean(flux) + 1.15 * np.std(flux))
    onsets: list[float] = []
    min_gap_steps = max(1, int(0.12 / (hop / sr)))
    last_idx = -min_gap_steps
    for i, val in enumerate(flux):
        if val > thresh and (i - last_idx) >= min_gap_steps:
            t = round((i + 1) * (hop / sr), 4)
            if 0.0 <= t < duration:
                onsets.append(t)
                last_idx = i
    # Merge detected beats so every musical pulse is also represented cleanly
    merged = sorted({round(x, 4) for x in (*onsets, *beats) if 0.0 <= x < duration})
    return merged


def align_words_to_audio(
    lyrics: str | list[dict[str, Any]],
    *,
    duration: float,
    fps: int,
    beats: list[float],
    onsets: list[float],
) -> dict[str, Any]:
    """Generate word-level and line-level lyric timing aligned to beats/onsets for Stage M5/Acceptance."""
    # Support pre-timed word dictionaries if user passes structured timed lyrics
    if isinstance(lyrics, list):
        words_out: list[dict[str, Any]] = []
        for idx, item in enumerate(lyrics):
            if not isinstance(item, dict):
                continue
            w = str(item.get("word") or item.get("text") or "").strip()
            if not w:
                continue
            st = max(0.0, float(item.get("start") or 0.0))
            en = max(st + 0.15, float(item.get("end") or (st + 0.4)))
            words_out.append({
                "index": len(words_out),
                "word": w,
                "start": round(st, 4),
                "end": round(en, 4),
                "startFrame": int(round(st * fps)),
                "endFrame": int(round(en * fps)),
                "lineIndex": int(item.get("lineIndex") or 0),
                "emphasis": bool(item.get("emphasis", False)),
            })
        return {
            "fps": fps,
            "mode": "explicit_word_timestamps",
            "word_count": len(words_out),
            "words": words_out,
        }

    raw_text = str(lyrics or "").strip()
    if not raw_text:
        return {"fps": fps, "mode": "none", "word_count": 0, "words": []}

    # Check if LRC format `[mm:ss.xx] line text`
    lrc_lines = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.+)", raw_text)
    anchors = sorted({round(x, 4) for x in (*(onsets or []), *(beats or [])) if 0.0 <= x < duration})
    words_out = []

    if lrc_lines:
        parsed: list[tuple[float, str]] = []
        for mm, ss, line_txt in lrc_lines:
            parsed.append((int(mm) * 60.0 + float(ss), line_txt.strip()))
        parsed.sort(key=lambda pair: pair[0])
        for line_idx, (line_start, line_txt) in enumerate(parsed):
            next_start = parsed[line_idx + 1][0] if line_idx + 1 < len(parsed) else duration
            line_end = max(line_start + 0.35, min(duration, next_start))
            tokens = [tok for tok in line_txt.split() if tok]
            if not tokens:
                continue
            step = (line_end - line_start) / len(tokens)
            for wi, tok in enumerate(tokens):
                raw_st = line_start + wi * step
                snapped = snap_timestamp_to_beats(raw_st, anchors, max_snap_s=min(0.18, step * 0.45)) if anchors else raw_st
                st = max(line_start if wi == 0 else words_out[-1]["start"] + 0.08, snapped)
                en = max(st + 0.12, min(duration, line_start + (wi + 1) * step))
                words_out.append({
                    "index": len(words_out),
                    "word": tok,
                    "start": round(st, 4),
                    "end": round(en, 4),
                    "startFrame": int(round(st * fps)),
                    "endFrame": int(round(en * fps)),
                    "lineIndex": line_idx,
                    "emphasis": tok.isupper() and len(tok) >= 2,
                })
        return {"fps": fps, "mode": "lrc_onset_snapped", "word_count": len(words_out), "words": words_out}

    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    all_tokens: list[tuple[int, str]] = []
    for li, ln in enumerate(lines):
        for tok in ln.split():
            if tok:
                all_tokens.append((li, tok))
    if not all_tokens:
        return {"fps": fps, "mode": "none", "word_count": 0, "words": []}

    # Allocate words smoothly across [0.15, duration - 0.35], snapping starts to audio onsets/beats
    span_start = min(0.2, duration * 0.05)
    span_end = max(span_start + 0.5, duration - min(0.4, duration * 0.08))
    weights = [max(2.0, float(len(re.sub(r"[^A-Za-z0-9]", "", tok)) or 2)) for _, tok in all_tokens]
    total_w = sum(weights)
    cursor = span_start
    for idx, ((li, tok), w) in enumerate(zip(all_tokens, weights)):
        slot_dur = max(0.14, (w / total_w) * (span_end - span_start))
        snapped = snap_timestamp_to_beats(cursor, anchors, max_snap_s=min(0.14, slot_dur * 0.4)) if anchors else cursor
        st = max(span_start if idx == 0 else words_out[-1]["start"] + 0.1, snapped)
        en = min(duration, max(st + 0.12, cursor + slot_dur))
        words_out.append({
            "index": idx,
            "word": tok,
            "start": round(st, 4),
            "end": round(en, 4),
            "startFrame": int(round(st * fps)),
            "endFrame": int(round(en * fps)),
            "lineIndex": li,
            "emphasis": (tok.isupper() and len(tok) >= 2) or tok.endswith("!"),
        })
        cursor += slot_dur

    return {"fps": fps, "mode": "onset_beat_aligned", "word_count": len(words_out), "words": words_out}


def build_audio_analysis_bundle(
    *,
    audio_path: str | Path | None = None,
    duration: float = 15.0,
    fps: int = 60,
    lyrics: str | list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build M5 audio/lyrics JSON artifacts ready to write into jobs/{jobId}/src/data/."""
    target_dur = max(1.0, float(duration or 15.0))
    if audio_path is not None:
        apath = Path(audio_path).resolve()
        if not apath.is_file():
            raise FileNotFoundError(f"Audio track not found: {apath}")
        raw = analyze_music_track(file_path=str(apath), target_scenes=6)
        samples, sr = _decode_wav_mono(apath, sample_rate=22050, max_seconds=target_dur + 0.5)
        full_dur = float(raw.get("duration_seconds") or target_dur)
        eff_dur = min(target_dur, full_dur) if full_dur > 0 else target_dur
        base_beats = [float(b) for b in (raw.get("beat_times_sec") or []) if 0.0 <= b]
        base_downbeats = [float(d) for d in (raw.get("downbeats_sec") or []) if 0.0 <= d]
        base_drops = [float(d) for d in (raw.get("drop_times_sec") or []) if 0.0 <= d]
        base_sections = [s for s in (raw.get("sections") or []) if isinstance(s, dict)]

        if 0.1 < full_dur < (target_dur - 0.15):
            cycles = int(math.ceil(target_dur / full_dur))
            if len(samples) > 0 and len(samples) < int(target_dur * sr):
                needed = int(math.ceil(target_dur * sr))
                samples = np.tile(samples, max(1, int(math.ceil(needed / len(samples)))))[:needed]
            beats = sorted({round(b + c * full_dur, 4) for c in range(cycles) for b in base_beats if (b + c * full_dur) < target_dur})
            downbeats = sorted({round(d + c * full_dur, 4) for c in range(cycles) for d in base_downbeats if (d + c * full_dur) < target_dur})
            drops = sorted({round(d + c * full_dur, 4) for c in range(cycles) for d in base_drops if (d + c * full_dur) < target_dur})
            sections = []
            for c in range(cycles):
                for s in base_sections:
                    st = float(s.get("start", 0.0)) + c * full_dur
                    en = min(target_dur, float(s.get("end", full_dur)) + c * full_dur)
                    if st < target_dur - 0.1:
                        sections.append({**s, "start": round(st, 3), "end": round(en, 3)})
        else:
            beats = [round(b, 4) for b in base_beats if b < target_dur]
            downbeats = [round(d, 4) for d in base_downbeats if d < target_dur]
            drops = [round(d, 4) for d in base_drops if d < target_dur]
            sections = [s for s in base_sections if float(s.get("start", 0.0)) < target_dur]
        onsets = _detect_onsets(samples, sr, duration=target_dur, beats=beats)
        energy_data = compute_per_frame_band_energy(samples, sr, duration=target_dur, fps=fps)
        bpm = float(raw.get("bpm") or 120.0)
        confidence = float(raw.get("bpm_confidence") or 0.0)
        loudness = raw.get("loudness") or {}
        track_name = apath.name
    else:
        eff_dur = target_dur
        bpm = 120.0
        confidence = 1.0
        beats = [round(i * 0.5, 4) for i in range(int(target_dur / 0.5))]
        downbeats = [round(b, 4) for i, b in enumerate(beats) if i % 4 == 0]
        onsets = list(beats)
        drops = [downbeats[len(downbeats) // 2]] if len(downbeats) >= 2 else [round(target_dur * 0.5, 4)]
        sections = [
            {"label": "intro", "start": 0.0, "end": round(target_dur * 0.25, 2), "energy_level": 0.45},
            {"label": "build", "start": round(target_dur * 0.25, 2), "end": round(target_dur * 0.55, 2), "energy_level": 0.72},
            {"label": "drop", "start": round(target_dur * 0.55, 2), "end": round(target_dur, 2), "energy_level": 0.95},
        ]
        total_frames = max(1, int(math.ceil(target_dur * fps)))
        energy_data = {
            "fps": fps,
            "total_frames": total_frames,
            "frames": [
                {
                    "frame": f,
                    "t": round(f / fps, 4),
                    "energy": round(0.4 + 0.5 * math.exp(-((f / fps) % 0.5) / 0.14), 4),
                    "bass": round(0.35 + 0.6 * math.exp(-((f / fps) % 0.5) / 0.11), 4),
                    "mid": 0.45,
                    "high": 0.35,
                }
                for f in range(total_frames)
            ],
        }
        loudness = {"lufs_integrated": None, "lra": None}
        track_name = "synthetic_120bpm_grid"

    lyrics_data = align_words_to_audio(
        lyrics or "",
        duration=target_dur,
        fps=fps,
        beats=beats,
        onsets=onsets,
    )

    beats_payload = {
        "track": track_name,
        "bpm": round(bpm, 2),
        "confidence": round(confidence, 3),
        "fps": fps,
        "duration": round(target_dur, 3),
        "source_duration": round(eff_dur, 3),
        "beats": beats,
        "beat_frames": [int(round(b * fps)) for b in beats],
        "downbeats": downbeats,
        "downbeat_frames": [int(round(d * fps)) for d in downbeats],
        "loudness": loudness,
    }
    downbeats_payload = {
        "fps": fps,
        "downbeats": downbeats,
        "downbeat_frames": [int(round(d * fps)) for d in downbeats],
    }
    onsets_payload = {
        "fps": fps,
        "onsets": onsets,
        "onset_frames": [int(round(o * fps)) for o in onsets],
    }
    sections_payload = {
        "drops": drops,
        "drop_frames": [int(round(d * fps)) for d in drops],
        "sections": sections,
    }

    return {
        "beats": beats_payload,
        "downbeats": downbeats_payload,
        "onsets": onsets_payload,
        "sections": sections_payload,
        "energy": energy_data,
        "lyrics": lyrics_data,
    }


def write_audio_data_files(data_dir: Path, bundle: dict[str, Any]) -> list[str]:
    """Write M5 JSON data inputs into jobs/{jobId}/src/data/."""
    data_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for key in ("beats", "downbeats", "onsets", "sections", "energy", "lyrics"):
        target = data_dir / f"{key}.json"
        target.write_text(json.dumps(bundle.get(key, {}), indent=2, ensure_ascii=False), encoding="utf-8")
        written.append(f"src/data/{key}.json")
    return written
