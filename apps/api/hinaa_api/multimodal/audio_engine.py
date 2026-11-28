"""Phase 17: Audio Engine & UI Sound Design Service for HINA.

Provides earcon sound effects, synthetic UI feedback tones (task completion,
human-in-the-loop approval pings, alert notifications), and TTS cache management.
"""
from __future__ import annotations

import logging
import math
import struct
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("hinaa.multimodal.audio_engine")

STANDARD_EARCONS = {
    "task_complete": {
        "description": "Rising high-frequency chime signifying milestone or goal completion",
        "frequencies": [523.25, 659.25, 783.99, 1046.50],  # C5, E5, G5, C6
        "duration_ms": 320,
        "type": "arpeggio",
    },
    "approval_needed": {
        "description": "Double mid-tone ping alerting user to pending dangerous action",
        "frequencies": [440.0, 554.37],  # A4, C#5
        "duration_ms": 250,
        "type": "dual_pulse",
    },
    "error_alert": {
        "description": "Descending low-tone warning indicating failure or permission denial",
        "frequencies": [349.23, 293.66],  # F4, D4
        "duration_ms": 300,
        "type": "descending",
    },
    "sent_message": {
        "description": "Subtle soft pop confirming prompt submission",
        "frequencies": [880.0],  # A5
        "duration_ms": 80,
        "type": "pluck",
    },
    "turn_start": {
        "description": "Gentle swell indicating agent starting autonomous reasoning",
        "frequencies": [440.0, 659.25],
        "duration_ms": 180,
        "type": "swell",
    },
}


def generate_wav_header(sample_rate: int, num_samples: int) -> bytes:
    """Generate 44-byte standard RIFF WAV header for 16-bit mono PCM."""
    byte_rate = sample_rate * 2
    block_align = 2
    data_size = num_samples * 2
    riff_size = 36 + data_size
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        riff_size,
        b"WAVE",
        b"fmt ",
        16,  # Subchunk1Size (16 for PCM)
        1,   # AudioFormat (1 for PCM)
        1,   # NumChannels (mono)
        sample_rate,
        byte_rate,
        block_align,
        16,  # BitsPerSample
        b"data",
        data_size,
    )


def synthesize_earcon_pcm(earcon_name: str, sample_rate: int = 22050) -> bytes:
    """Generate clean synthetic PCM waveform bytes for an earcon."""
    spec = STANDARD_EARCONS.get(earcon_name, STANDARD_EARCONS["task_complete"])
    freqs = spec["frequencies"]
    dur_s = spec["duration_ms"] / 1000.0
    num_samples = int(sample_rate * dur_s)

    samples: list[int] = []
    num_tones = len(freqs)

    for i in range(num_samples):
        t = i / sample_rate
        # Envelope: smooth attack and exponential decay
        envelope = math.exp(-3.5 * (t / dur_s)) * min(1.0, (t / 0.02))

        # Tone synthesis across frequencies
        tone_idx = min(int((t / dur_s) * num_tones), num_tones - 1)
        freq = freqs[tone_idx]
        val = math.sin(2.0 * math.pi * freq * t) * envelope

        # 16-bit signed integer clamp
        int_val = max(-32767, min(32767, int(val * 24000)))
        samples.append(int_val)

    pcm_data = struct.pack(f"<{len(samples)}h", *samples)
    header = generate_wav_header(sample_rate, len(samples))
    return header + pcm_data



def compute_word_timestamps(text: str, total_duration_s: float) -> list[dict[str, Any]]:
    """Synthesize word-level boundary timestamps for lip sync and kinetic captions.
    
    Distributes speech timing weighted by word length and punctuation pauses.
    """
    clean_text = text.strip()
    if not clean_text or total_duration_s <= 0:
        return []

    raw_words = clean_text.split()
    if not raw_words:
        return []

    # Calculate weights based on character count and punctuation pauses
    weights: list[float] = []
    for w in raw_words:
        weight = max(1.0, float(len(w)))
        if w.endswith((".", "!", "?")):
            weight += 2.0
        elif w.endswith((",", ";", ":")):
            weight += 1.0
        weights.append(weight)

    total_weight = sum(weights)
    total_ms = total_duration_s * 1000.0

    results: list[dict[str, Any]] = []
    current_ms = 0.0

    for idx, (word, weight) in enumerate(zip(raw_words, weights)):
        dur = (weight / total_weight) * total_ms
        start_ms = round(current_ms, 1)
        end_ms = round(current_ms + dur, 1)
        if idx == len(raw_words) - 1:
            end_ms = round(total_ms, 1)

        results.append({
            "word": word,
            "start_ms": start_ms,
            "end_ms": end_ms,
            "duration_ms": round(end_ms - start_ms, 1),
        })
        current_ms += dur

    return results


def compute_ducking_envelope(
    voice_intervals: list[tuple[float, float]],
    total_duration_s: float,
    sample_rate_hz: int = 100,
    duck_db: float = -14.0,
    attack_ms: float = 80.0,
    release_ms: float = 350.0,
) -> list[float]:
    """Compute continuous gain multiplier curve for background music sidechain ducking.
    
    Gain is 1.0 (0dB) when voice is silent and drops to 10^(duck_db / 20) when voice is active.
    """
    if total_duration_s <= 0:
        return []

    target_duck_gain = 10.0 ** (duck_db / 20.0)  # ~0.1995 for -14dB
    num_samples = int(total_duration_s * sample_rate_hz)
    if num_samples <= 0:
        return []

    dt = 1.0 / sample_rate_hz
    attack_time_s = max(0.001, attack_ms / 1000.0)
    release_time_s = max(0.001, release_ms / 1000.0)

    envelope: list[float] = []
    current_gain = 1.0

    for i in range(num_samples):
        t = i * dt
        # Is voice currently active in any interval?
        is_voice_active = any(start <= t <= end for start, end in voice_intervals)

        target = target_duck_gain if is_voice_active else 1.0

        if target < current_gain:
            # Attack phase: duck down quickly
            step = (1.0 - target_duck_gain) * (dt / attack_time_s)
            current_gain = max(target, current_gain - step)
        elif target > current_gain:
            # Release phase: recover back to 1.0
            step = (1.0 - target_duck_gain) * (dt / release_time_s)
            current_gain = min(target, current_gain + step)

        envelope.append(round(current_gain, 4))

    return envelope


def mix_voice_and_ducked_bgm(
    voice_pcm: bytes,
    bgm_pcm: bytes,
    ducking_envelope: list[float],
    sample_rate: int = 22050,
) -> bytes:
    """Interleave and mix 16-bit mono voice PCM + ducked BGM PCM with soft limiting."""
    # Strip RIFF headers if present
    def extract_raw(pcm_bytes: bytes) -> bytes:
        if pcm_bytes.startswith(b"RIFF") and len(pcm_bytes) > 44:
            return pcm_bytes[44:]
        return pcm_bytes

    raw_voice = extract_raw(voice_pcm)
    raw_bgm = extract_raw(bgm_pcm)

    num_voice_samples = len(raw_voice) // 2
    num_bgm_samples = len(raw_bgm) // 2
    total_samples = max(num_voice_samples, num_bgm_samples)

    if total_samples == 0:
        return generate_wav_header(sample_rate, 0)

    voice_fmt = f"<{num_voice_samples}h"
    bgm_fmt = f"<{num_bgm_samples}h"

    voice_vals = list(struct.unpack(voice_fmt, raw_voice)) if num_voice_samples > 0 else []
    bgm_vals = list(struct.unpack(bgm_fmt, raw_bgm)) if num_bgm_samples > 0 else []

    mixed_samples: list[int] = []
    env_len = len(ducking_envelope)

    for i in range(total_samples):
        v = voice_vals[i] if i < len(voice_vals) else 0
        b = bgm_vals[i] if i < len(bgm_vals) else 0

        # Gain from envelope
        if env_len > 0:
            env_idx = min(int((i / total_samples) * env_len), env_len - 1)
            duck_factor = ducking_envelope[env_idx]
        else:
            duck_factor = 1.0

        ducked_b = b * duck_factor
        summed = v + ducked_b

        # Soft limit / clamp
        clamped = max(-32767, min(32767, int(summed)))
        mixed_samples.append(clamped)

    pcm_data = struct.pack(f"<{len(mixed_samples)}h", *mixed_samples)
    header = generate_wav_header(sample_rate, len(mixed_samples))
    return header + pcm_data


class AudioEngineManager:
    """Supervises sound design, auditory UI cues, and speech caching."""

    def __init__(self, workspace_root: str = ".") -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.audio_cache_dir = (self.workspace_root / ".hina" / "audio_cache").resolve()
        self.audio_cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._cached_files: dict[str, int] = {}

    def get_earcon_catalog(self) -> dict[str, Any]:
        """Return library of standard sound design earcons."""
        return {
            "earcons": STANDARD_EARCONS,
            "total": len(STANDARD_EARCONS),
        }

    def synthesize_cue(self, earcon_name: str) -> dict[str, Any]:
        """Synthesize and cache a WAV audio cue on disk."""
        with self._lock:
            if earcon_name not in STANDARD_EARCONS:
                earcon_name = "task_complete"

            cue_file = self.audio_cache_dir / f"{earcon_name}.wav"
            if not cue_file.exists():
                wav_bytes = synthesize_earcon_pcm(earcon_name)
                cue_file.write_bytes(wav_bytes)

            size = cue_file.stat().st_size
            self._cached_files[earcon_name] = size
            return {
                "ok": True,
                "earcon": earcon_name,
                "file_path": str(cue_file),
                "url": f"/v1/audio/cue/{earcon_name}.wav",
                "size_bytes": size,
                "metadata": STANDARD_EARCONS[earcon_name],
            }

    def align_transcript_timestamps(self, text: str, duration_s: float) -> list[dict[str, Any]]:
        """Compute phoneme/character-weighted word boundary timestamps."""
        return compute_word_timestamps(text, duration_s)

    def generate_ducked_mix(
        self,
        voice_pcm: bytes,
        bgm_pcm: bytes,
        voice_intervals: list[tuple[float, float]],
        total_duration_s: float,
        duck_db: float = -14.0,
    ) -> bytes:
        """Create sidechain ducked background music mix with voice."""
        env = compute_ducking_envelope(voice_intervals, total_duration_s, duck_db=duck_db)
        return mix_voice_and_ducked_bgm(voice_pcm, bgm_pcm, env)

    def get_cache_status(self) -> dict[str, Any]:
        with self._lock:
            files = list(self.audio_cache_dir.glob("*.wav"))
            total_bytes = sum(f.stat().st_size for f in files)
            return {
                "ok": True,
                "cached_files_count": len(files),
                "total_cache_bytes": total_bytes,
                "cache_directory": str(self.audio_cache_dir),
            }


_global_audio_engine: AudioEngineManager | None = None


def get_audio_engine(workspace_root: str = ".") -> AudioEngineManager:
    global _global_audio_engine
    if _global_audio_engine is None:
        _global_audio_engine = AudioEngineManager(workspace_root=workspace_root)
    return _global_audio_engine
