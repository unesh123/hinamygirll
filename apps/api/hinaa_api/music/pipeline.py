"""Phase 3 Music Pipeline: vectorized DSP composition, beat/drop/section/LUFS analysis, extraction, and ducked mastering."""

from __future__ import annotations

import asyncio
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import httpx
import numpy as np

from ..creative import CreativeOperation, MediaType, creative_asset_manager
from ..creative.audio_beats import detect_beats_file, detect_beats_pcm
from ..errors import HinaaError
from ..motion_studio.audio_track import (
    align_lyrics_to_audio,
    analyze as analyze_beat_grid,
    measure_ebur128_loudness,
)
from ..runtime_paths import project_root

SAMPLE_RATE = 44100


@dataclass(frozen=True)
class MusicPresetSpec:
    id: str
    label: str
    bpm: float
    key: str
    root_midi: int
    scale_intervals: tuple[int, ...]
    chords: tuple[tuple[int, ...], ...]
    timbre: str  # "pulse", "piano", "strings", "bass", "lofi", "phonk", "ambient"
    kick_gain: float
    snare_gain: float
    hat_gain: float
    bass_gain: float
    pad_gain: float
    lead_gain: float
    description: str


MUSIC_PRESETS: dict[str, MusicPresetSpec] = {
    "kinetic_pulse": MusicPresetSpec(
        id="kinetic_pulse",
        label="Kinetic Pulse",
        bpm=124.0,
        key="A minor",
        root_midi=57,
        scale_intervals=(0, 2, 3, 5, 7, 8, 10),
        chords=((0, 3, 7, 12), (-4, 0, 3, 7), (-2, 2, 5, 10), (-5, -1, 2, 7)),
        timbre="pulse",
        kick_gain=0.46,
        snare_gain=0.22,
        hat_gain=0.14,
        bass_gain=0.34,
        pad_gain=0.24,
        lead_gain=0.26,
        description="Modern energetic 124 BPM motion beat with crisp punch, wide triad chords, and sparkle arps.",
    ),
    "melodic_piano": MusicPresetSpec(
        id="melodic_piano",
        label="Melodic Piano",
        bpm=92.0,
        key="C major",
        root_midi=60,
        scale_intervals=(0, 2, 4, 5, 7, 9, 11),
        chords=((0, 4, 7, 11), (-3, 0, 4, 7), (-7, -3, 0, 4), (-5, -1, 2, 7)),
        timbre="piano",
        kick_gain=0.16,
        snare_gain=0.06,
        hat_gain=0.04,
        bass_gain=0.22,
        pad_gain=0.20,
        lead_gain=0.42,
        description="Warm expressive 92 BPM acoustic-style piano harmonics over gentle low pad.",
    ),
    "cinematic_strings": MusicPresetSpec(
        id="cinematic_strings",
        label="Cinematic Strings",
        bpm=84.0,
        key="D minor",
        root_midi=62,
        scale_intervals=(0, 2, 3, 5, 7, 8, 10),
        chords=((0, 3, 7, 12), (-4, 0, 3, 8), (-2, 2, 5, 10), (-5, -1, 2, 7)),
        timbre="strings",
        kick_gain=0.24,
        snare_gain=0.04,
        hat_gain=0.02,
        bass_gain=0.34,
        pad_gain=0.42,
        lead_gain=0.24,
        description="Lush 84 BPM orchestral string swells with deep sub timpani pulse and trailer risers.",
    ),
    "cyber_bass": MusicPresetSpec(
        id="cyber_bass",
        label="Cyber Bass",
        bpm=128.0,
        key="E minor",
        root_midi=52,
        scale_intervals=(0, 2, 3, 5, 7, 8, 10),
        chords=((0, 7, 12), (-2, 5, 10), (-4, 3, 8), (-5, 2, 7)),
        timbre="bass",
        kick_gain=0.50,
        snare_gain=0.26,
        hat_gain=0.16,
        bass_gain=0.44,
        pad_gain=0.22,
        lead_gain=0.24,
        description="Driving 128 BPM cyberpunk synth bass, gated fifths, and tight electro drums.",
    ),
    "lofi_chill": MusicPresetSpec(
        id="lofi_chill",
        label="Lo-Fi Chill",
        bpm=80.0,
        key="F major",
        root_midi=53,
        scale_intervals=(0, 2, 4, 5, 7, 9, 11),
        chords=((0, 4, 7, 11), (2, 5, 9, 12), (-3, 0, 4, 7), (-5, -1, 2, 5)),
        timbre="lofi",
        kick_gain=0.30,
        snare_gain=0.16,
        hat_gain=0.07,
        bass_gain=0.28,
        pad_gain=0.26,
        lead_gain=0.32,
        description="Warm 80 BPM chill electric piano seventh chords with soft dusty boom-bap groove.",
    ),
    "phonk_drift": MusicPresetSpec(
        id="phonk_drift",
        label="Phonk Drift",
        bpm=136.0,
        key="G minor",
        root_midi=55,
        scale_intervals=(0, 2, 3, 5, 7, 8, 10),
        chords=((0, 3, 7), (1, 5, 8), (-2, 2, 5), (0, 3, 7)),
        timbre="phonk",
        kick_gain=0.52,
        snare_gain=0.28,
        hat_gain=0.20,
        bass_gain=0.46,
        pad_gain=0.14,
        lead_gain=0.34,
        description="High-energy 136 BPM drift beat with metallic FM cowbell melody and heavy 808 sub.",
    ),
    "minimal_clean": MusicPresetSpec(
        id="minimal_clean",
        label="Minimal Clean",
        bpm=108.0,
        key="G major",
        root_midi=55,
        scale_intervals=(0, 2, 4, 5, 7, 9, 11),
        chords=((0, 4, 7, 14), (-3, 0, 4, 11), (-5, -1, 2, 7), (2, 5, 9, 12)),
        timbre="ambient",
        kick_gain=0.18,
        snare_gain=0.04,
        hat_gain=0.06,
        bass_gain=0.20,
        pad_gain=0.34,
        lead_gain=0.24,
        description="Airy 108 BPM minimal product underscore with soft plucks and spacious harmonic bed.",
    ),
}

_PRESET_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("phonk_drift", ("phonk", "drift", "anime edit", "katana", "hardstyle", "aggressive", "808")),
    ("cyber_bass", ("cyber", "synthwave", "neon", "tech", "future", "edm", "bass", "gaming")),
    ("cinematic_strings", ("cinematic", "epic", "orchestral", "trailer", "strings", "dramatic", "hans")),
    ("melodic_piano", ("piano", "emotional", "acoustic", "story", "ballad", "melodic")),
    ("lofi_chill", ("lofi", "lo-fi", "chill", "study", "warm", "cozy", "vibe")),
    ("minimal_clean", ("minimal", "clean", "corporate", "product", "ambient", "subtle", "podcast")),
    ("kinetic_pulse", ("kinetic", "pulse", "upbeat", "fast", "promo", "hype", "ad", "commercial")),
)

_NOTE_OFFSETS = {
    "c": 0, "c#": 1, "db": 1, "d": 2, "d#": 3, "eb": 3,
    "e": 4, "f": 5, "f#": 6, "gb": 6, "g": 7, "g#": 8,
    "ab": 8, "a": 9, "a#": 10, "bb": 10, "b": 11,
}


def _midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _allowed_media_roots() -> tuple[Path, ...]:
    from ..config import DATA_DIR

    roots = [
        Path(os.path.realpath(str(project_root()))),
        Path(os.path.realpath(str(DATA_DIR))),
        Path(os.path.realpath(str(creative_asset_manager.storage_root))),
        Path(os.path.realpath(os.path.abspath(tempfile.gettempdir()))),
    ]
    return tuple(roots)


def resolve_confined_media_path(raw: str, *, code: str = "BAD_MEDIA_PATH", label: str = "Media") -> Path:
    if not raw or not str(raw).strip():
        raise HinaaError(code, f"{label} path cannot be empty.", 400, False)
    raw_path = Path(raw)
    if not raw_path.is_absolute():
        cand = (project_root() / raw_path).resolve()
    else:
        cand = Path(os.path.realpath(os.path.abspath(str(raw_path))))
    allowed = _allowed_media_roots()
    if not any(cand == r or r in cand.parents for r in allowed):
        raise HinaaError(
            code,
            f"{label} path must reside inside the workspace, data, or asset storage directory.",
            403,
            False,
        )
    if not cand.exists() or not cand.is_file():
        raise HinaaError(code, f"{label} file not found: {raw}", 404, False)
    return cand


def resolve_preset_for_prompt(prompt: str, preset: str | None = None) -> str:
    if preset and preset.strip().lower() in MUSIC_PRESETS:
        return preset.strip().lower()
    low = (prompt or "").strip().lower()
    if low:
        for preset_id, kws in _PRESET_KEYWORDS:
            if any(kw in low for kw in kws):
                return preset_id
    return "kinetic_pulse"


def _parse_bpm_from_prompt(prompt: str) -> float | None:
    if not prompt:
        return None
    m = re.search(r"\b(\d{2,3})\s*bpm\b", prompt, re.IGNORECASE)
    if m:
        val = float(m.group(1))
        if 55.0 <= val <= 190.0:
            return val
    return None


def _parse_key_transpose(key: str | None, default_root_midi: int) -> int:
    if not key:
        return 0
    m = re.match(r"^\s*([A-Ga-g][#b]?)", key)
    if not m:
        return 0
    note = m.group(1).lower()
    target_pc = _NOTE_OFFSETS.get(note)
    if target_pc is None:
        return 0
    base_pc = default_root_midi % 12
    diff = target_pc - base_pc
    if diff > 6:
        diff -= 12
    elif diff < -6:
        diff += 12
    return diff


def get_music_capabilities() -> dict[str, Any]:
    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    el_key = bool(os.environ.get("ELEVENLABS_API_KEY", "").strip())
    return {
        "local_dsp": {
            "available": True,
            "engine": "hina_dsp_v1",
            "sample_rate": SAMPLE_RATE,
            "formats": ["mp3", "wav"] if ffmpeg_path else ["wav"],
            "loudnorm_available": bool(ffmpeg_path),
            "sidechain_ducking_available": bool(ffmpeg_path),
            "presets": [
                {
                    "id": spec.id,
                    "label": spec.label,
                    "bpm": spec.bpm,
                    "key": spec.key,
                    "timbre": spec.timbre,
                    "description": spec.description,
                }
                for spec in MUSIC_PRESETS.values()
            ],
        },
        "external_providers": {
            "elevenlabs_sound_gen": {
                "configured": el_key,
                "max_duration_seconds": 22.0,
                "note": (
                    "Ready via ELEVENLABS_API_KEY."
                    if el_key
                    else "Not configured. Set ELEVENLABS_API_KEY in apps/api/.env.local to enable ElevenLabs SFX/music generation."
                ),
            }
        },
        "tools": {
            "ffmpeg": bool(ffmpeg_path),
            "ffprobe": bool(ffprobe_path),
            "beat_detection": True,
            "video_audio_extraction": bool(ffmpeg_path),
        },
    }


def _pcm_to_wav_bytes(stereo: np.ndarray, sample_rate: int = SAMPLE_RATE) -> bytes:
    clipped = np.clip(stereo, -0.99, 0.99)
    int16 = (clipped * 32767.0).astype("<i2")
    interleaved = int16.reshape(-1)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(interleaved.tobytes())
    return buf.getvalue()


def synthesize_music_pcm(
    *,
    preset: str = "kinetic_pulse",
    duration_seconds: float = 15.0,
    bpm: float | None = None,
    key: str | None = None,
    seed: int | None = None,
    prompt: str = "",
) -> tuple[np.ndarray, int, dict[str, Any]]:
    """Compose a musical stereo 44.1 kHz track with macro-sections, chords, bass, arps, and drums."""
    spec_id = resolve_preset_for_prompt(prompt, preset if preset in MUSIC_PRESETS else None)
    spec = MUSIC_PRESETS[spec_id]
    dur = max(1.0, min(90.0, float(duration_seconds)))
    eff_bpm = float(bpm or _parse_bpm_from_prompt(prompt) or spec.bpm)
    eff_bpm = max(60.0, min(185.0, eff_bpm))
    transpose = _parse_key_transpose(key, spec.root_midi)
    rng = np.random.default_rng(seed if seed is not None else 42)

    n_samples = int(round(dur * SAMPLE_RATE))
    t = np.arange(n_samples, dtype=np.float32) / float(SAMPLE_RATE)
    two_pi = np.float32(2.0 * math.pi)
    beat_sec = 60.0 / eff_bpm
    bar_sec = beat_sec * 4.0

    # Section envelopes along timeline (supports intro -> buildup -> drop -> outro on tracks >= 6s)
    frac = t / float(dur)
    if dur >= 7.0:
        intro_end = min(0.22, (bar_sec * 1.5) / dur)
        drop_start = min(0.38, max(intro_end + 0.08, (bar_sec * 2.5) / dur))
        outro_start = max(drop_start + 0.25, 0.80)
        kick_gate = np.where(frac < intro_end * 0.6, 0.56, np.where(frac < drop_start, 0.72, np.where(frac > outro_start, 0.52, 1.0))).astype(np.float32)
        drum_gate = np.where(frac < drop_start, 0.42, np.where(frac > outro_start, 0.30, 1.0)).astype(np.float32)
        pad_gate = np.where(frac < drop_start, 0.65, np.where(frac > outro_start, 0.55, 1.0)).astype(np.float32)
        lead_gate = np.where(frac < intro_end, 0.35, np.where(frac < drop_start, 0.58, np.where(frac > outro_start, 0.45, 1.0))).astype(np.float32)
        riser_win = np.clip((frac - intro_end) / max(0.05, drop_start - intro_end), 0.0, 1.0)
        riser_mask = ((frac >= intro_end) & (frac < drop_start)).astype(np.float32)
        planned_drop_sec = round(drop_start * dur, 3)
    else:
        kick_gate = np.ones_like(t)
        drum_gate = np.ones_like(t)
        pad_gate = np.ones_like(t)
        lead_gate = np.ones_like(t)
        riser_win = np.zeros_like(t)
        riser_mask = np.zeros_like(t)
        planned_drop_sec = None

    # Bar & beat grids
    beat_phase = (t / beat_sec).astype(np.float32)
    beat_idx = np.floor(beat_phase).astype(np.int32)
    bt = (t - beat_idx * beat_sec).astype(np.float32)
    bar_idx = (beat_idx // 4) % len(spec.chords)

    # 1. Chord Pad + Warm Stereo Chorus
    pad_l = np.zeros(n_samples, dtype=np.float32)
    pad_r = np.zeros(n_samples, dtype=np.float32)
    bass_sig = np.zeros(n_samples, dtype=np.float32)
    chord_freqs_arr = np.zeros((n_samples, len(spec.chords[0])), dtype=np.float32)
    root_freqs_arr = np.zeros(n_samples, dtype=np.float32)
    for ci, chord in enumerate(spec.chords):
        mask = bar_idx == ci
        if not np.any(mask):
            continue
        root_freqs_arr[mask] = _midi_to_hz(spec.root_midi - 12 + transpose + chord[0])
        for vi, semi in enumerate(chord):
            chord_freqs_arr[mask, vi] = _midi_to_hz(spec.root_midi + transpose + semi)

    vib = np.sin(two_pi * 0.45 * t) * 0.0025
    for vi in range(len(spec.chords[0])):
        f = chord_freqs_arr[:, vi]
        phase = np.cumsum(two_pi * f * (1.0 + vib) / SAMPLE_RATE, dtype=np.float64).astype(np.float32)
        detune = np.cumsum(two_pi * (f * 1.0035) / SAMPLE_RATE, dtype=np.float64).astype(np.float32)
        if spec.timbre in ("strings", "ambient", "piano"):
            voice_l = np.sin(phase) * 0.72 + np.sin(phase * 2.0) * 0.22
            voice_r = np.sin(detune) * 0.72 + np.sin(detune * 2.0) * 0.22
        else:
            # Softened saw/triangle pad
            voice_l = (np.sin(phase) * 0.65 + np.sin(phase * 2.0) * 0.25 + np.sin(phase * 3.0) * 0.10)
            voice_r = (np.sin(detune) * 0.65 + np.sin(detune * 2.0) * 0.25 + np.sin(detune * 3.0) * 0.10)
        pan = 0.25 + 0.5 * (vi / max(1, len(spec.chords[0]) - 1))
        pad_l += voice_l * (1.0 - pan * 0.35)
        pad_r += voice_r * (0.65 + pan * 0.35)
    norm_chord = 1.0 / max(1, len(spec.chords[0]))
    # Duck pad softly on beats 1..4 so beat transients stay punchy
    beat_pump = (1.0 - 0.35 * np.exp(-bt * 12.0)).astype(np.float32)
    pad_l *= norm_chord * spec.pad_gain * pad_gate * beat_pump
    pad_r *= norm_chord * spec.pad_gain * pad_gate * beat_pump

    # 2. Sub / Synth Bass (offbeat groove for electronic, sustained anchor for strings/piano)
    bass_phase = np.cumsum(two_pi * root_freqs_arr / SAMPLE_RATE, dtype=np.float64).astype(np.float32)
    if spec.timbre in ("bass", "pulse", "phonk"):
        sub_step_dt = beat_sec / 2.0
        st = (t % sub_step_dt).astype(np.float32)
        bass_env = np.exp(-st * 6.5).astype(np.float32)
        bass_sig = (np.sin(bass_phase) * 0.75 + np.sin(bass_phase * 2.0) * 0.25) * bass_env
    else:
        bar_t = (t % bar_sec).astype(np.float32)
        bass_env = (np.minimum(1.0, bar_t / 0.04) * np.exp(-bar_t * 1.1)).astype(np.float32)
        bass_sig = np.sin(bass_phase) * bass_env
    bass_sig *= spec.bass_gain * drum_gate

    # 3. Expressive Lead / Arp / Piano / FM Cowbell
    step_sec = beat_sec / 2.0
    step_idx = np.floor(t / step_sec).astype(np.int32)
    nt = (t - step_idx * step_sec).astype(np.float32)
    arp_freqs = np.zeros(n_samples, dtype=np.float32)
    order = (0, 2, 1, 3 % len(spec.chords[0]), 2, 1, 0, 2)
    octave_flip = np.where((step_idx % 8) == 7, 2.0, 1.0).astype(np.float32)
    for si in range(8):
        smask = (step_idx % 8) == si
        if np.any(smask):
            note_slot = order[si] % len(spec.chords[0])
            arp_freqs[smask] = chord_freqs_arr[smask, note_slot] * octave_flip[smask] * (2.0 if spec.timbre == "piano" else 1.0)
    lead_phase = np.cumsum(two_pi * arp_freqs / SAMPLE_RATE, dtype=np.float64).astype(np.float32)
    if spec.timbre == "phonk":
        # Classic FM cowbell-style metallic lead
        mod = np.sin(lead_phase * 1.48) * 1.9 * np.exp(-nt * 10.0)
        lead_wave = np.sin(lead_phase + mod) * np.minimum(1.0, nt / 0.005) * np.exp(-nt * 5.2)
    elif spec.timbre in ("piano", "lofi"):
        lead_wave = (
            np.sin(lead_phase) * 0.65
            + np.sin(lead_phase * 2.0) * 0.25 * np.exp(-nt * 5.0)
            + np.sin(lead_phase * 3.0) * 0.10 * np.exp(-nt * 8.0)
        ) * np.minimum(1.0, nt / 0.012) * np.exp(-nt * 3.2)
    else:
        lead_wave = (
            np.sin(lead_phase) * 0.68 + np.sin(lead_phase * 2.0) * 0.24
        ) * np.minimum(1.0, nt / 0.018) * np.exp(-nt * 4.0)
    pan_sweep = 0.5 + 0.22 * np.sin(t * 1.4)
    lead_l = lead_wave * spec.lead_gain * lead_gate * (1.0 - pan_sweep * 0.32)
    lead_r = lead_wave * spec.lead_gain * lead_gate * (0.68 + pan_sweep * 0.32)

    # 4. Crisp Beat-Locked Kick, Snare & Hi-Hat (ensures exact BPM & downbeat detectability)
    kick_env = np.exp(-bt * 13.5).astype(np.float32)
    kick_freq = (44.0 + 82.0 * np.exp(-bt * 26.0)).astype(np.float32)
    accent = np.where((beat_idx % 4) == 0, 1.15, 0.90).astype(np.float32)
    kick = np.sin(two_pi * kick_freq * bt) * kick_env * accent * spec.kick_gain * kick_gate

    noise = rng.standard_normal(n_samples).astype(np.float32)
    snare_mask = ((beat_idx % 4) == 1) | ((beat_idx % 4) == 3)
    snare_env = np.where(snare_mask, np.exp(-bt * 18.0), 0.0).astype(np.float32)
    snare_body = np.sin(two_pi * 185.0 * bt) * np.exp(-bt * 24.0) * snare_mask
    snare = (noise * 0.65 * snare_env + snare_body * 0.35 * snare_env) * spec.snare_gain * drum_gate

    hat_dt = beat_sec / 4.0
    ht = (t % hat_dt).astype(np.float32)
    hat_idx = np.floor(t / hat_dt).astype(np.int32)
    hat_accent = np.where((hat_idx % 4) == 2, 1.0, 0.55).astype(np.float32)
    # High-passed difference of white noise for crisp metallic hi-hat
    hp_noise = np.concatenate([np.zeros(1, dtype=np.float32), np.diff(noise)])
    hat = hp_noise * np.exp(-ht * 55.0) * hat_accent * spec.hat_gain * drum_gate

    # 5. Pre-drop sweep riser
    riser_freq = 220.0 + 1320.0 * (riser_win ** 2)
    riser_phase = np.cumsum(two_pi * riser_freq / SAMPLE_RATE, dtype=np.float64).astype(np.float32)
    riser = (np.sin(riser_phase) * 0.45 + hp_noise * 0.35) * (riser_win ** 1.6) * riser_mask * 0.14

    # Combine & Soft-Clip Master Bus
    fade_in = np.minimum(1.0, t / 0.14).astype(np.float32)
    fade_out = np.minimum(1.0, np.maximum(0.0, (dur - t) / 0.42)).astype(np.float32)
    master_env = fade_in * fade_out

    mix_l = np.tanh((kick + snare + bass_sig + pad_l + lead_l + hat * 0.92 + riser) * 0.92) * master_env
    mix_r = np.tanh((kick + snare * 0.95 + bass_sig + pad_r + lead_r - hat * 0.92 + riser) * 0.92) * master_env
    stereo = np.stack([mix_l, mix_r], axis=1)

    meta = {
        "preset": spec.id,
        "label": spec.label,
        "bpm": round(eff_bpm, 2),
        "key": key or spec.key,
        "duration_seconds": round(dur, 3),
        "sample_rate": SAMPLE_RATE,
        "planned_drop_sec": planned_drop_sec,
    }
    return stereo, SAMPLE_RATE, meta


def _apply_loudnorm_and_encode(
    wav_bytes: bytes,
    out_path: Path,
    *,
    output_format: Literal["mp3", "wav"],
    normalize_lufs: bool,
    target_lufs: float = -14.0,
) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        if output_format == "wav":
            out_path.write_bytes(wav_bytes)
            return out_path
        raise HinaaError("FFMPEG_MISSING", "FFmpeg is required to encode MP3/mastered audio.", 500, True)

    with tempfile.TemporaryDirectory(prefix="hina_music_") as td:
        in_wav = Path(td) / "raw.wav"
        in_wav.write_bytes(wav_bytes)
        cmd = [ffmpeg, "-y", "-i", str(in_wav)]
        if normalize_lufs:
            cmd.extend(["-af", f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11"])
        if output_format == "mp3":
            cmd.extend(["-codec:a", "libmp3lame", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2"])
        else:
            cmd.extend(["-codec:a", "pcm_s16le", "-ar", str(SAMPLE_RATE), "-ac", "2"])
        cmd.append(str(out_path))
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not out_path.is_file() or out_path.stat().st_size < 128:
            raise HinaaError("AUDIO_ENCODE_FAILED", f"FFmpeg audio master failed: {proc.stderr[-300:]}", 502, True)
    return out_path


def _compute_energy_sections(samples: np.ndarray, sample_rate: int, duration: float, beat_times: list[float]) -> dict[str, Any]:
    """Compute compact 0.25s energy envelope, detect drops, and label intro/buildup/drop/outro sections."""
    if samples.size == 0 or duration <= 0.0:
        return {"energy_curve": [], "drop_times_sec": [], "sections": []}
    hop = max(1, int(sample_rate * 0.25))
    n_hops = max(1, len(samples) // hop)
    trimmed = samples[: n_hops * hop].reshape(n_hops, hop)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-12)
    peak = float(np.max(rms)) if rms.size else 1.0
    norm = (rms / max(peak, 1e-6)).tolist()

    # Downsample to <= 40 bars for UI sparklines
    target_bars = min(40, len(norm))
    if target_bars <= 1:
        compact_curve = [round(norm[0], 3)] if norm else []
    else:
        buckets = np.array_split(np.array(norm, dtype=np.float32), target_bars)
        compact_curve = [round(float(np.mean(b)), 3) for b in buckets]

    drops: list[float] = []
    if len(norm) >= 12:
        win = max(2, min(6, len(norm) // 8))
        best_idx = -1
        best_jump = 0.14
        for idx in range(win, len(norm) - win):
            pre = float(np.mean(norm[idx - win : idx]))
            post = float(np.mean(norm[idx : idx + win]))
            jump = post - pre
            if post >= 0.48 and jump >= best_jump:
                best_jump = jump
                best_idx = idx
        if best_idx > 0:
            raw_drop = best_idx * 0.25
            if beat_times:
                nearest = min(beat_times, key=lambda b: abs(b - raw_drop))
                raw_drop = nearest if abs(nearest - raw_drop) <= 0.4 else raw_drop
            drops.append(round(float(raw_drop), 3))

    def _avg_between(t0: float, t1: float) -> tuple[float, float]:
        i0 = max(0, min(len(norm) - 1, int(t0 / 0.25)))
        i1 = max(i0 + 1, min(len(norm), int(math.ceil(t1 / 0.25))))
        seg = norm[i0:i1]
        return (round(float(np.mean(seg)), 3), round(float(np.max(seg)), 3)) if seg else (0.0, 0.0)

    sections: list[dict[str, Any]] = []
    if duration >= 6.0 and drops:
        drop_t = drops[0]
        intro_t = round(max(0.5, min(drop_t * 0.55, drop_t - 1.0)), 2)
        outro_t = round(max(drop_t + 1.5, duration * 0.78), 2)
        spans = [
            ("intro", 0.0, intro_t),
            ("buildup", intro_t, drop_t),
            ("drop", drop_t, min(duration, outro_t)),
            ("outro", min(duration, outro_t), round(duration, 2)),
        ]
    elif duration >= 4.0:
        t1 = round(duration * 0.25, 2)
        t2 = round(duration * 0.80, 2)
        spans = [("intro", 0.0, t1), ("main", t1, t2), ("outro", t2, round(duration, 2))]
    else:
        spans = [("main", 0.0, round(duration, 2))]

    for label, s0, s1 in spans:
        if s1 - s0 >= 0.2:
            avg_e, peak_e = _avg_between(s0, s1)
            sections.append({"label": label, "start_sec": s0, "end_sec": s1, "avg_energy": avg_e, "peak_energy": peak_e})

    return {"energy_curve": compact_curve, "drop_times_sec": drops, "sections": sections}


def _beatmap_path(asset_id: str, tenant_id: str = "default_tenant") -> Path | None:
    asset_path = creative_asset_manager.get_asset_path(asset_id, tenant_id)
    if not asset_path:
        return None
    return asset_path.with_name(f"{asset_id}.beatmap.json")


def get_beatmap_for_asset(asset_id: str, tenant_id: str = "default_tenant") -> dict[str, Any] | None:
    p = _beatmap_path(asset_id, tenant_id)
    if p and p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def _save_beatmap_for_asset(asset_id: str, tenant_id: str, payload: dict[str, Any]) -> str | None:
    p = _beatmap_path(asset_id, tenant_id)
    if not p:
        return None
    p.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return str(p)


def extract_audio_from_media(
    media_path: str | Path,
    out_wav: str | Path | None = None,
    *,
    start_seconds: float = 0.0,
    duration_seconds: float | None = None,
) -> Path:
    """Extract stereo 44.1kHz PCM WAV from video or audio media using FFmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise HinaaError("FFMPEG_MISSING", "FFmpeg is required to extract audio from media.", 500, True)
    src = Path(media_path)
    if not src.is_file():
        raise HinaaError("MEDIA_NOT_FOUND", f"Media file not found: {src}", 404, False)

    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "json", str(src)],
            capture_output=True, text=True, timeout=20,
        )
        if probe.returncode == 0:
            streams = (json.loads(probe.stdout or "{}").get("streams") or [])
            if not streams:
                raise HinaaError("NO_AUDIO_STREAM", f"File '{src.name}' contains no audio track.", 422, False)

    target = Path(out_wav) if out_wav else src.with_suffix(".extracted.wav")
    cmd = [ffmpeg, "-y"]
    if start_seconds > 0:
        cmd.extend(["-ss", f"{float(start_seconds):.3f}"])
    cmd.extend(["-i", str(src), "-vn", "-acodec", "pcm_s16le", "-ar", str(SAMPLE_RATE), "-ac", "2"])
    if duration_seconds is not None and duration_seconds > 0:
        cmd.extend(["-t", f"{float(duration_seconds):.3f}"])
    cmd.append(str(target))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if proc.returncode != 0 or not target.is_file() or target.stat().st_size < 64:
        raise HinaaError("AUDIO_EXTRACT_FAILED", f"Could not extract audio: {proc.stderr[-300:]}", 422, False)
    return target


def _decode_pcm_mono_for_sections(path: Path) -> tuple[np.ndarray, int]:
    ffmpeg = shutil.which("ffmpeg")
    if path.suffix.lower() == ".wav" and not ffmpeg:
        with wave.open(str(path), "rb") as wf:
            ch, sw, sr, nf = wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getnframes()
            raw = wf.readframes(nf)
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0 if sw == 2 else np.zeros(0, dtype=np.float32)
        if ch > 1 and arr.size:
            arr = arr.reshape(-1, ch).mean(axis=1)
        return arr, int(sr)
    if not ffmpeg:
        raise HinaaError("FFMPEG_MISSING", "FFmpeg is required to decode non-WAV audio.", 500, True)
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"],
        capture_output=True, timeout=60,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise HinaaError("AUDIO_DECODE_FAILED", f"Failed to decode audio from {path.name}", 422, False)
    samples = np.frombuffer(proc.stdout, dtype="<i2").astype(np.float32) / 32768.0
    return samples, 16000


def resolve_media_asset_path(
    asset_id: str,
    tenant_id: str = "default_tenant",
) -> tuple[Path | None, dict[str, Any] | None]:
    """Resolve an uploaded chat media asset (`asset_store`) or generated creative asset (`creative_asset_manager`)."""
    clean_id = (asset_id or "").strip()
    if not clean_id:
        return None, None
    c_path = creative_asset_manager.get_asset_path(clean_id, tenant_id)
    if c_path and c_path.is_file():
        meta = creative_asset_manager.get_asset_metadata(clean_id, tenant_id)
        return c_path, meta
    try:
        from ..media.asset_store import get_asset_store

        store = get_asset_store()
        s_path = store.get_file_path(clean_id)
        if s_path and s_path.is_file():
            ref = store.get_asset(clean_id)
            meta_dict = ref.model_dump() if ref else None
            return s_path, meta_dict
    except Exception:
        pass
    return None, None


def analyze_music_track(
    *,
    asset_id: str | None = None,
    file_path: str | Path | None = None,
    target_scenes: int = 4,
    extract_video_audio_asset: bool = False,
    tenant_id: str = "default_tenant",
    user_id: str = "default_user",
    extra_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze beats, BPM, downbeats, drops, energy sections, cut suggestions, and EBU R128 loudness."""
    resolved_path: Path | None = None
    asset_meta = None
    if asset_id:
        resolved_path, raw_meta = resolve_media_asset_path(asset_id, tenant_id)
        if isinstance(raw_meta, dict):
            asset_meta = None
        else:
            asset_meta = raw_meta
        if not resolved_path:
            raise HinaaError("ASSET_NOT_FOUND", f"Audio/media asset '{asset_id}' not found.", 404, False)
    elif file_path is not None:
        resolved_path = resolve_confined_media_path(str(file_path), code="BAD_MEDIA_PATH", label="Audio/video")
    else:
        raise HinaaError("MISSING_MEDIA_SOURCE", "Provide asset_id or file_path to analyze audio.", 400, False)

    is_video = resolved_path.suffix.lower() in (".mp4", ".webm", ".mov", ".mkv")
    extracted_asset = None
    temp_dir: tempfile.TemporaryDirectory[str] | None = None
    analysis_path = resolved_path

    try:
        if is_video:
            temp_dir = tempfile.TemporaryDirectory(prefix="hina_extract_")
            wav_tmp = Path(temp_dir.name) / f"{resolved_path.stem}.wav"
            analysis_path = extract_audio_from_media(resolved_path, wav_tmp)
            if extract_video_audio_asset:
                extracted_asset = creative_asset_manager.store_asset(
                    analysis_path.read_bytes(),
                    f"{resolved_path.stem}_extracted.wav",
                    operation=CreativeOperation.AUDIO_EXTRACT,
                    provider="ffmpeg_extract",
                    model_version="pcm_s16le",
                    tenant_id=tenant_id,
                    user_id=user_id,
                    parent_asset_id=asset_id,
                )
        raw_beats = detect_beats_file(analysis_path)
        grid = analyze_beat_grid(analysis_path, target_scenes=max(1, min(8, int(target_scenes))))
        samples, sr = _decode_pcm_mono_for_sections(analysis_path)
        duration = float(raw_beats.get("duration_seconds") or grid.duration_seconds or (len(samples) / max(1, sr)))
        section_info = _compute_energy_sections(samples, sr, duration, list(grid.beats))
        loudness = measure_ebur128_loudness(analysis_path)
    finally:
        if temp_dir is not None:
            temp_dir.cleanup()

    result: dict[str, Any] = {
        "asset_id": extracted_asset.asset_id if extracted_asset else asset_id,
        "source_path": str(resolved_path),
        "extracted_audio_asset_id": extracted_asset.asset_id if extracted_asset else None,
        "extracted_audio_download_url": (
            f"/v1/creative/assets/{extracted_asset.asset_id}/download" if extracted_asset else None
        ),
        "duration_seconds": round(duration, 3),
        "bpm": round(float(grid.bpm), 2),
        "bpm_confidence": round(float(grid.confidence), 3),
        "beat_times_sec": list(grid.beats),
        "downbeats_sec": list(grid.downbeats),
        "cut_timestamps_sec": list(grid.cut_timestamps),
        "scene_durations_sec": list(grid.scene_durations),
        "cut_mode": grid.cut_mode,
        "drop_times_sec": section_info["drop_times_sec"],
        "sections": section_info["sections"],
        "energy_curve": section_info["energy_curve"],
        "loudness": loudness,
    }
    if extra_meta:
        for k, v in extra_meta.items():
            result.setdefault(k, v)

    persist_id = extracted_asset.asset_id if extracted_asset else asset_id
    if persist_id:
        bm_path = _save_beatmap_for_asset(persist_id, tenant_id, result)
        result["beatmap_path"] = bm_path
    return result


async def _generate_elevenlabs_sound(prompt: str, duration_seconds: float) -> bytes:
    api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        raise HinaaError(
            "MUSIC_PROVIDER_UNAVAILABLE",
            "ELEVENLABS_API_KEY is not configured. Use provider='local_dsp' or add ELEVENLABS_API_KEY in settings/.env.local.",
            503,
            False,
        )
    capped = max(1.0, min(22.0, float(duration_seconds)))
    async with httpx.AsyncClient(timeout=90.0) as client:
        resp = await client.post(
            "https://api.elevenlabs.io/v1/sound-generation",
            headers={"xi-api-key": api_key, "Content-Type": "application/json"},
            json={"text": prompt, "duration_seconds": capped, "prompt_influence": 0.4},
        )
    if resp.status_code >= 400:
        raise HinaaError(
            "MUSIC_PROVIDER_ERROR",
            f"ElevenLabs Sound Generation failed with HTTP {resp.status_code}: {resp.text[:240]}",
            resp.status_code,
            resp.status_code >= 500,
        )
    return resp.content


async def generate_music_track(
    *,
    prompt: str = "",
    preset: str = "kinetic_pulse",
    duration_seconds: float = 15.0,
    bpm: float | None = None,
    key: str | None = None,
    seed: int | None = None,
    output_format: Literal["mp3", "wav"] = "mp3",
    normalize_lufs: bool = True,
    target_lufs: float = -14.0,
    provider: Literal["auto", "local_dsp", "elevenlabs"] = "auto",
    title: str | None = None,
    tenant_id: str = "default_tenant",
    user_id: str = "default_user",
) -> dict[str, Any]:
    """Generate a beat-accurate mastered soundtrack asset and sidecar beatmap."""
    dur = max(1.0, min(90.0, float(duration_seconds)))
    slug_base = re.sub(r"[^a-zA-Z0-9_-]+", "_", (title or preset or "track")).strip("_")[:40] or "track"
    chosen_provider = (provider or "auto").strip().lower()

    if chosen_provider == "elevenlabs":
        raw_audio = await _generate_elevenlabs_sound(prompt or preset, dur)
        ext = ".mp3"
        if output_format == "wav" or normalize_lufs:
            with tempfile.TemporaryDirectory(prefix="hina_el_") as td:
                src_p = Path(td) / "el_raw.mp3"
                src_p.write_bytes(raw_audio)
                out_p = Path(td) / f"{slug_base}.{output_format}"
                ffmpeg = shutil.which("ffmpeg")
                if not ffmpeg:
                    raise HinaaError("FFMPEG_MISSING", "FFmpeg is required to transcode ElevenLabs audio.", 500, True)
                af = ["-af", f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11"] if normalize_lufs else []
                codec = ["-codec:a", "libmp3lame", "-b:a", "192k"] if output_format == "mp3" else ["-codec:a", "pcm_s16le"]
                subprocess.run([ffmpeg, "-y", "-i", str(src_p), *af, *codec, str(out_p)], check=True, capture_output=True)
                final_bytes = out_p.read_bytes()
                ext = f".{output_format}"
        else:
            final_bytes = raw_audio
        meta_info = {"preset": preset, "label": title or prompt[:48] or "ElevenLabs Audio", "key": key or "auto"}
        prov_name = "elevenlabs_sound_gen"
        model_ver = "eleven_sound_v1"
    else:
        stereo, sr, synth_meta = await asyncio.to_thread(
            synthesize_music_pcm,
            preset=preset,
            duration_seconds=dur,
            bpm=bpm,
            key=key,
            seed=seed,
            prompt=prompt,
        )
        wav_bytes = _pcm_to_wav_bytes(stereo, sr)
        resolved_fmt: Literal["mp3", "wav"] = output_format if (shutil.which("ffmpeg") or output_format == "wav") else "wav"
        ext = f".{resolved_fmt}"
        with tempfile.TemporaryDirectory(prefix="hina_master_") as td:
            out_p = Path(td) / f"{slug_base}{ext}"
            await asyncio.to_thread(
                _apply_loudnorm_and_encode,
                wav_bytes,
                out_p,
                output_format=resolved_fmt,
                normalize_lufs=normalize_lufs,
                target_lufs=target_lufs,
            )
            final_bytes = out_p.read_bytes()
        meta_info = synth_meta
        prov_name = "local_dsp"
        model_ver = f"hina_dsp_v1:{synth_meta['preset']}"

    filename = f"{slug_base}{ext}"
    asset = creative_asset_manager.store_asset(
        final_bytes,
        filename=filename,
        operation=CreativeOperation.MUSIC_GENERATE,
        provider=prov_name,
        model_version=model_ver,
        tenant_id=tenant_id,
        user_id=user_id,
        prompt=prompt or meta_info.get("label"),
        seed=seed,
        duration_seconds=round(dur, 3),
    )

    analysis = await asyncio.to_thread(
        analyze_music_track,
        asset_id=asset.asset_id,
        tenant_id=tenant_id,
        user_id=user_id,
        extra_meta={
            "title": title or meta_info.get("label") or filename,
            "preset": meta_info.get("preset", preset),
            "key": meta_info.get("key", key or "C major"),
            "target_bpm": meta_info.get("bpm"),
            "provider": prov_name,
            "model": model_ver,
            "normalized_lufs": normalize_lufs,
            "target_lufs": target_lufs if normalize_lufs else None,
        },
    )

    return {
        **analysis,
        "asset_id": asset.asset_id,
        "filename": asset.filename,
        "mime_type": asset.mime_type,
        "file_size_bytes": asset.file_size_bytes,
        "download_url": f"/v1/creative/assets/{asset.asset_id}/download",
        "stream_url": f"/v1/creative/assets/{asset.asset_id}/download",
        "provider": prov_name,
        "model": model_ver,
        "title": title or meta_info.get("label") or asset.filename,
        "preset": meta_info.get("preset", preset),
        "key": meta_info.get("key", key or "C major"),
    }


def prepare_soundtrack(
    *,
    music_asset_id: str | None = None,
    music_path: str | Path | None = None,
    voiceover_asset_id: str | None = None,
    voiceover_path: str | Path | None = None,
    start_seconds: float = 0.0,
    duration_seconds: float | None = None,
    fade_in_sec: float = 0.35,
    fade_out_sec: float = 1.2,
    music_gain_db: float = 0.0,
    ducking_db: float = -10.0,
    target_lufs: float = -14.0,
    output_format: Literal["mp3", "wav"] = "mp3",
    lyrics: list[str] | None = None,
    tenant_id: str = "default_tenant",
    user_id: str = "default_user",
) -> dict[str, Any]:
    """Trim, fade, sidechain-duck over voiceover, EBU R128 master, and align optional lyrics."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise HinaaError("FFMPEG_MISSING", "FFmpeg is required for soundtrack mastering & ducking.", 500, True)

    if music_asset_id:
        src_music, _ = resolve_media_asset_path(music_asset_id, tenant_id)
        if not src_music:
            raise HinaaError("ASSET_NOT_FOUND", f"Music asset '{music_asset_id}' not found.", 404, False)
    elif music_path is not None:
        src_music = resolve_confined_media_path(str(music_path), code="BAD_MUSIC_PATH", label="Music")
    else:
        raise HinaaError("MISSING_MUSIC_SOURCE", "Provide music_asset_id or music_path.", 400, False)

    src_vo: Path | None = None
    if voiceover_asset_id:
        src_vo, _ = resolve_media_asset_path(voiceover_asset_id, tenant_id)
        if not src_vo:
            raise HinaaError("ASSET_NOT_FOUND", f"Voiceover asset '{voiceover_asset_id}' not found.", 404, False)
    elif voiceover_path is not None:
        src_vo = resolve_confined_media_path(str(voiceover_path), code="BAD_VOICEOVER_PATH", label="Voiceover")

    with tempfile.TemporaryDirectory(prefix="hina_prep_") as td:
        td_path = Path(td)
        # Step 1: Extract & trim music to stereo 44.1kHz WAV
        music_wav = td_path / "music_trimmed.wav"
        extract_audio_from_media(
            src_music,
            music_wav,
            start_seconds=max(0.0, float(start_seconds)),
            duration_seconds=duration_seconds,
        )
        with wave.open(str(music_wav), "rb") as wf:
            actual_dur = round(wf.getnframes() / float(max(1, wf.getframerate())), 3)
        if actual_dur < 0.2:
            raise HinaaError("AUDIO_TOO_SHORT", "Trimmed soundtrack is shorter than 0.2s.", 422, False)

        # Apply fade-in / fade-out & music gain
        gain_lin = 10.0 ** (float(music_gain_db) / 20.0)
        filters: list[str] = [f"volume={gain_lin:.4f}"]
        fin = max(0.0, min(actual_dur * 0.4, float(fade_in_sec)))
        fout = max(0.0, min(actual_dur * 0.5, float(fade_out_sec)))
        if fin > 0.01:
            filters.append(f"afade=t=in:st=0:d={fin:.3f}")
        if fout > 0.01:
            filters.append(f"afade=t=out:st={max(0.0, actual_dur - fout):.3f}:d={fout:.3f}")

        faded_music = td_path / "music_faded.wav"
        subprocess.run(
            [ffmpeg, "-y", "-i", str(music_wav), "-af", ",".join(filters), "-acodec", "pcm_s16le", "-ar", str(SAMPLE_RATE), "-ac", "2", str(faded_music)],
            check=True, capture_output=True, text=True, timeout=60,
        )

        out_ext = f".{output_format}"
        out_file = td_path / f"mastered{out_ext}"
        codec_args = ["-codec:a", "libmp3lame", "-b:a", "192k"] if output_format == "mp3" else ["-codec:a", "pcm_s16le"]

        if src_vo is not None:
            vo_wav = td_path / "voiceover.wav"
            extract_audio_from_media(src_vo, vo_wav)
            # Ratio scales meaningfully with requested ducking_db (negative dB => deeper compression)
            duck_mag = max(2.0, min(20.0, abs(float(ducking_db))))
            ratio = round(max(2.0, min(14.0, duck_mag / 1.5)), 2)
            filter_complex = (
                f"[1:a]apad=whole_dur={actual_dur:.3f},atrim=0:{actual_dur:.3f},asplit=2[vo_sc][vo_mix];"
                f"[0:a][vo_sc]sidechaincompress=threshold=0.025:ratio={ratio}:attack=25:release=350:makeup=1[bgm_ducked];"
                f"[bgm_ducked][vo_mix]amix=inputs=2:duration=first:normalize=0,"
                f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[out]"
            )
            proc = subprocess.run(
                [ffmpeg, "-y", "-i", str(faded_music), "-i", str(vo_wav), "-filter_complex", filter_complex, "-map", "[out]", "-ar", str(SAMPLE_RATE), "-ac", "2", *codec_args, str(out_file)],
                capture_output=True, text=True, timeout=90,
            )
        else:
            proc = subprocess.run(
                [ffmpeg, "-y", "-i", str(faded_music), "-af", f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11", "-ar", str(SAMPLE_RATE), "-ac", "2", *codec_args, str(out_file)],
                capture_output=True, text=True, timeout=90,
            )

        if proc.returncode != 0 or not out_file.is_file():
            raise HinaaError("SOUNDTRACK_MASTER_FAILED", f"FFmpeg mastering failed: {proc.stderr[-300:]}", 502, True)
        master_bytes = out_file.read_bytes()

    asset = creative_asset_manager.store_asset(
        master_bytes,
        filename=f"{src_music.stem}_mastered{out_ext}",
        operation=CreativeOperation.AUDIO_MASTER,
        provider="ffmpeg_master",
        model_version="sidechain_ebur128" if src_vo else "ebur128",
        tenant_id=tenant_id,
        user_id=user_id,
        parent_asset_id=music_asset_id,
        duration_seconds=actual_dur,
    )

    lyric_alignment = None
    if lyrics:
        out_path = creative_asset_manager.get_asset_path(asset.asset_id, tenant_id)
        if out_path:
            lyric_alignment = align_lyrics_to_audio(lyrics, audio_path=out_path, total_duration=actual_dur)

    analysis = analyze_music_track(
        asset_id=asset.asset_id,
        tenant_id=tenant_id,
        user_id=user_id,
        extra_meta={
            "title": f"{src_music.stem} (Mastered)",
            "voiceover_ducked": bool(src_vo),
            "target_lufs": target_lufs,
            "lyric_alignment": lyric_alignment,
        },
    )

    return {
        **analysis,
        "asset_id": asset.asset_id,
        "filename": asset.filename,
        "mime_type": asset.mime_type,
        "file_size_bytes": asset.file_size_bytes,
        "download_url": f"/v1/creative/assets/{asset.asset_id}/download",
        "stream_url": f"/v1/creative/assets/{asset.asset_id}/download",
        "voiceover_ducked": bool(src_vo),
        "lyric_alignment": lyric_alignment,
    }


def list_music_tracks(
    *,
    tenant_id: str = "default_tenant",
    user_id: str | None = None,
    limit: int = 30,
) -> list[dict[str, Any]]:
    assets = creative_asset_manager.list_assets(
        tenant_id=tenant_id,
        user_id=user_id,
        limit=limit,
        media_type=MediaType.AUDIO,
    )
    items: list[dict[str, Any]] = []
    for meta in assets:
        bm = get_beatmap_for_asset(meta.asset_id, tenant_id) or {}
        items.append({
            "asset_id": meta.asset_id,
            "title": bm.get("title") or meta.prompt or meta.filename,
            "filename": meta.filename,
            "mime_type": meta.mime_type,
            "duration_seconds": bm.get("duration_seconds") or meta.duration_seconds,
            "file_size_bytes": meta.file_size_bytes,
            "created_at": meta.created_at,
            "provider": meta.provider,
            "model": meta.model_version,
            "preset": bm.get("preset"),
            "key": bm.get("key"),
            "bpm": bm.get("bpm"),
            "bpm_confidence": bm.get("bpm_confidence"),
            "beat_times_sec": bm.get("beat_times_sec") or [],
            "downbeats_sec": bm.get("downbeats_sec") or [],
            "drop_times_sec": bm.get("drop_times_sec") or [],
            "sections": bm.get("sections") or [],
            "energy_curve": bm.get("energy_curve") or [],
            "loudness": bm.get("loudness"),
            "download_url": f"/v1/creative/assets/{meta.asset_id}/download",
            "stream_url": f"/v1/creative/assets/{meta.asset_id}/download",
        })
    return items
