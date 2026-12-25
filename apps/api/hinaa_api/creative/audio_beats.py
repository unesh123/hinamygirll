"""Offline audio onset and BPM estimation (WAV + FFmpeg fallback, pure NumPy)."""
from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np


def _decode_wav_mono(wav_bytes: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        sample_rate = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if sample_rate <= 0 or n_frames <= 0:
        raise ValueError("Audio stream is empty.")

    if sample_width == 1:
        samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sample_width == 2:
        samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sample_width == 4:
        samples = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sample_width} bytes.")

    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, int(sample_rate)


def _normalize_bpm(raw_bpm: float, onset_env: np.ndarray, hop_dt: float) -> tuple[float, float]:
    """Fold octave ambiguities cleanly into 60..185 BPM and score periodicity confidence."""
    if raw_bpm <= 0 or onset_env.size < 8:
        return 0.0, 0.0
    env = onset_env - float(np.mean(onset_env))
    denom = float(np.dot(env, env))
    if denom <= 1e-12:
        return round(raw_bpm, 2), 0.0

    candidates = [raw_bpm * mult for mult in (0.5, 1.0, 2.0)]
    best_bpm = raw_bpm
    best_score = -1.0
    for cand in candidates:
        if not (55.0 <= cand <= 195.0):
            continue
        lag = int(round((60.0 / cand) / hop_dt))
        if lag < 2 or lag >= env.size - 2:
            continue
        corr = float(np.dot(env[:-lag], env[lag:]) / denom)
        # Strongly prefer standard musical pulse (85..155 BPM) over half-tempo aliases when periodicity is clear
        if 85.0 <= cand <= 155.0 and corr >= 0.18:
            band_prior = 0.42
        elif 72.0 <= cand <= 170.0:
            band_prior = 0.10
        else:
            band_prior = 0.0
        score = corr + band_prior
        if score > best_score:
            best_score = score
            best_bpm = cand

    conf = max(0.0, min(1.0, best_score))
    return round(best_bpm, 2), round(conf, 3)


def _extract_downbeats(
    beat_times: list[float],
    strengths: list[float],
    bpm: float,
    duration_seconds: float,
) -> list[float]:
    """Identify recurring 4-beat bar accents aligned to the strongest opening transient."""
    if not beat_times:
        return []
    if len(beat_times) <= 3:
        return [beat_times[0]]
    early_window = beat_times[: min(4, len(beat_times))]
    early_strengths = strengths[: len(early_window)]
    phase_idx = int(np.argmax(early_strengths)) if early_strengths else 0
    if bpm > 0:
        bar_sec = (60.0 / bpm) * 4.0
        anchor = beat_times[phase_idx]
        downbeats: list[float] = []
        t = anchor
        while t < duration_seconds - 0.05:
            # Snap cleanly within 120ms to an observed beat if present
            nearest = min(beat_times, key=lambda b: abs(b - t))
            picked = nearest if abs(nearest - t) <= 0.12 else round(t, 3)
            if not downbeats or picked - downbeats[-1] >= bar_sec * 0.6:
                downbeats.append(round(picked, 3))
            t += bar_sec
        return downbeats
    return [beat_times[i] for i in range(phase_idx, len(beat_times), 4)]


def detect_beats_pcm(samples: np.ndarray, sample_rate: int) -> dict[str, Any]:
    """Detect beat onsets, octave-folded BPM, downbeats, and normalized energy curve."""
    if sample_rate <= 0 or samples.size == 0:
        raise ValueError("Cannot detect beats on empty PCM audio.")

    duration_seconds = float(samples.size) / float(sample_rate)
    hop = max(128, int(sample_rate * 0.01))  # 10ms envelope frames
    n_hops = samples.size // hop
    if n_hops < 4:
        return {
            "bpm": 0.0,
            "bpm_confidence": 0.0,
            "beat_times_sec": [],
            "downbeats_sec": [],
            "onset_strengths": [],
            "energy_curve": [],
            "duration_seconds": round(duration_seconds, 3),
        }

    frames = samples[: n_hops * hop].reshape(n_hops, hop)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
    rms_diff = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
    hop_dt = float(hop) / float(sample_rate)

    # Combine broadband RMS delta with spectral flux when clip is long enough for FFT
    onset_env = rms_diff
    if samples.size >= 1024 and n_hops >= 8:
        win = np.hanning(1024).astype(np.float32)
        fft_step = hop
        n_fft_frames = (samples.size - 1024) // fft_step + 1
        if n_fft_frames >= 6:
            stft_in = np.lib.stride_tricks.sliding_window_view(samples, 1024)[::fft_step]
            mag = np.abs(np.fft.rfft(stft_in * win, axis=1))
            log_mag = np.log1p(mag)
            flux = np.maximum(0.0, np.diff(log_mag, axis=0, prepend=log_mag[:1])).mean(axis=1)
            flux[:1] = 0.0
            # Align length onto RMS envelope cleanly
            aligned_flux = np.zeros_like(rms_diff)
            m = min(len(flux), len(aligned_flux))
            aligned_flux[:m] = flux[:m]
            f_peak = max(float(np.max(aligned_flux)), 1e-8)
            r_peak = max(float(np.max(rms_diff)), 1e-8)
            onset_env = (rms_diff / r_peak) * 0.55 + (aligned_flux / f_peak) * 0.45

    # Adaptive local threshold + refractory window (>= 220ms between beats)
    peak_floor = max(
        float(np.mean(onset_env) + 1.35 * np.std(onset_env)),
        float(np.max(onset_env)) * 0.25,
        1e-4,
    )
    min_gap_hops = max(2, int(round(0.22 / hop_dt)))

    beat_indices: list[int] = []
    for idx in range(1, n_hops - 1):
        val = float(onset_env[idx])
        if val < peak_floor:
            continue
        if val >= float(onset_env[idx - 1]) and val >= float(onset_env[idx + 1]):
            if not beat_indices or (idx - beat_indices[-1]) >= min_gap_hops:
                beat_indices.append(idx)
            elif val > float(onset_env[beat_indices[-1]]):
                beat_indices[-1] = idx

    beat_times = [round(i * hop_dt, 3) for i in beat_indices]
    strengths = [round(float(onset_env[i]), 4) for i in beat_indices]

    bpm = 0.0
    bpm_confidence = 0.0
    if len(beat_indices) >= 2:
        intervals = np.diff(np.array(beat_indices, dtype=np.float64) * hop_dt)
        valid = intervals[(intervals >= 0.24) & (intervals <= 1.8)]
        if valid.size > 0:
            median_ibi = float(np.median(valid))
            if median_ibi > 0:
                raw_bpm = 60.0 / median_ibi
                bpm, bpm_confidence = _normalize_bpm(raw_bpm, onset_env, hop_dt)

    # Downsampled 10 Hz energy envelope normalized cleanly to [0, 1]
    step_10hz = max(1, int(round(0.1 / hop_dt)))
    binned = [float(np.mean(rms[i : i + step_10hz])) for i in range(0, len(rms), step_10hz)][:900]
    e_peak = max(binned) if binned else 1.0
    energy_curve = [round(v / max(1e-8, e_peak), 3) for v in binned]

    downbeats = _extract_downbeats(beat_times, strengths, bpm, duration_seconds)
    return {
        "bpm": bpm,
        "bpm_confidence": bpm_confidence,
        "beat_times_sec": beat_times,
        "downbeats_sec": downbeats,
        "onset_strengths": strengths,
        "energy_curve": energy_curve,
        "duration_seconds": round(duration_seconds, 3),
    }


def detect_beats_wav(wav_bytes: bytes) -> dict[str, Any]:
    """Detect beats directly from in-memory WAV bytes."""
    samples, sr = _decode_wav_mono(wav_bytes)
    return detect_beats_pcm(samples, sr)


def detect_beats_file(audio_path: str | Path) -> dict[str, Any]:
    """Detect beats from WAV directly or any audio/video file via FFmpeg PCM conversion."""
    path = Path(audio_path)
    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {path}")
    if path.suffix.lower() == ".wav":
        return detect_beats_wav(path.read_bytes())
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is required to decode non-WAV audio files.")
    with tempfile.TemporaryDirectory(prefix="hinaa-beats-") as tmp:
        out_wav = Path(tmp) / "mono.wav"
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "22050",
                "-f",
                "wav",
                str(out_wav),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        return detect_beats_wav(out_wav.read_bytes())


__all__ = [
    "detect_beats_file",
    "detect_beats_pcm",
    "detect_beats_wav",
]
