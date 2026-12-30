"""SFX Auto-Placement & Sound Design Engine.

Priority chain for each SFX category (`whoosh`, `riser`, `pop`, `hit`, `subdrop`):
  1. Local licensed SFX library (`DATA_DIR/sfx_library/<category>.wav`)
  2. ElevenLabs Sound Effects API (`ELEVENLABS_API_KEY`) when configured
  3. Crisp deterministic stereo 48kHz procedural WAV synthesis (zero external deps!)
"""

from __future__ import annotations

import math
import os
import random
import struct
import urllib.request
import json
import wave
from pathlib import Path
from typing import Any

from ..config import DATA_DIR

_TRANSITION_TO_SFX = {
    "whippan": "whoosh",
    "whip_pan": "whoosh",
    "maskwipe": "whoosh",
    "mask_wipe": "whoosh",
    "zoomthrough": "riser",
    "zoom_through": "riser",
    "flash": "hit",
    "cut": "pop",
}

_ELEVENLABS_PROMPTS = {
    "whoosh": "clean cinematic fast whip pan whoosh transition sound effect",
    "riser": "subtle cinematic tension riser swell 0.8 seconds",
    "pop": "crisp modern UI typography pop hit sound effect",
    "hit": "tight punchy trailer impact hit sound effect",
    "subdrop": "deep clean 808 sub bass drop cinematic impact",
}


def _write_stereo_wav(path: Path, samples_l: list[float], samples_r: list[float], sr: int = 48000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = min(len(samples_l), len(samples_r))
    buf = bytearray(n * 4)
    for i in range(n):
        l = max(-1.0, min(1.0, samples_l[i]))
        r = max(-1.0, min(1.0, samples_r[i]))
        struct.pack_into("<hh", buf, i * 4, int(l * 32767), int(r * 32767))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(buf)


def _synth_sfx(category: str, out_path: Path, sr: int = 48000) -> Path:
    """Synthesize clean, non-clipping stereo 48kHz sound design assets deterministically."""
    rng = random.Random(42 + sum(ord(c) for c in category))
    two_pi = math.pi * 2.0
    if category == "whoosh":
        dur = 0.38
        n = int(dur * sr)
        l, r = [], []
        lp_l = lp_r = 0.0
        for i in range(n):
            p = i / n
            env = math.sin(math.pi * p) ** 1.6
            cutoff = 0.03 + 0.35 * env
            nl = rng.uniform(-1, 1)
            nr = rng.uniform(-1, 1)
            lp_l += cutoff * (nl - lp_l)
            lp_r += cutoff * (nr - lp_r)
            pan = 0.2 + 0.8 * p
            l.append(lp_l * env * 0.72 * (1.0 - 0.5 * pan))
            r.append(lp_r * env * 0.72 * (0.5 + 0.5 * pan))
    elif category == "riser":
        dur = 0.75
        n = int(dur * sr)
        l, r = [], []
        phase = 0.0
        lp = 0.0
        for i in range(n):
            p = i / n
            env = (p ** 2.2) * (1.0 if p < 0.94 else max(0.0, (1.0 - p) / 0.06))
            freq = 120.0 + 980.0 * (p ** 2.4)
            phase += two_pi * freq / sr
            lp += (0.04 + 0.25 * p) * (rng.uniform(-1, 1) - lp)
            v = (0.45 * math.sin(phase) + 0.35 * lp) * env * 0.65
            l.append(v)
            r.append(v * (0.95 + 0.05 * math.sin(phase * 0.5)))
    elif category == "pop":
        dur = 0.14
        n = int(dur * sr)
        l, r = [], []
        phase = 0.0
        for i in range(n):
            t = i / sr
            freq = 540.0 * math.exp(-t * 28.0) + 140.0
            phase += two_pi * freq / sr
            env = math.exp(-t * 36.0)
            v = math.sin(phase) * env * 0.58
            l.append(v)
            r.append(v)
    elif category == "subdrop":
        dur = 0.90
        n = int(dur * sr)
        l, r = [], []
        phase = 0.0
        for i in range(n):
            t = i / sr
            freq = 115.0 * math.exp(-t * 5.2) + 36.0
            phase += two_pi * freq / sr
            env = min(1.0, t / 0.008) * math.exp(-t * 3.1)
            v = math.sin(phase) * env * 0.78
            l.append(v)
            r.append(v)
    else:  # hit
        dur = 0.32
        n = int(dur * sr)
        l, r = [], []
        phase = 0.0
        for i in range(n):
            t = i / sr
            freq = 180.0 * math.exp(-t * 14.0) + 55.0
            phase += two_pi * freq / sr
            env = math.exp(-t * 12.0)
            noise = rng.uniform(-1, 1) * math.exp(-t * 45.0) * 0.35
            v = (math.sin(phase) * 0.7 + noise) * env * 0.72
            l.append(v)
            r.append(v)
    _write_stereo_wav(out_path, l, r, sr=sr)
    return out_path


def _try_elevenlabs_sfx(category: str, out_path: Path) -> bool:
    api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        return False
    prompt = _ELEVENLABS_PROMPTS.get(category)
    if not prompt:
        return False
    try:
        req = urllib.request.Request(
            "https://api.elevenlabs.io/v1/sound-generation",
            data=json.dumps({"text": prompt, "duration_seconds": 0.9 if category in {"riser", "subdrop"} else 0.5}).encode("utf-8"),
            headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            audio_bytes = resp.read()
        if len(audio_bytes) < 512:
            return False
        tmp_mp3 = out_path.with_suffix(".mp3")
        tmp_mp3.write_bytes(audio_bytes)
        import subprocess

        p = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(tmp_mp3), "-ar", "48000", "-ac", "2", str(out_path)],
            capture_output=True,
            timeout=20,
            check=False,
        )
        tmp_mp3.unlink(missing_ok=True)
        return p.returncode == 0 and out_path.exists()
    except Exception:
        return False


def get_sfx_asset(category: str, *, cache_dir: Path | None = None, allow_elevenlabs: bool = True) -> dict[str, Any]:
    cat = category.lower().strip()
    if cat not in {"whoosh", "riser", "pop", "hit", "subdrop"}:
        cat = "hit"
    lib_file = DATA_DIR / "sfx_library" / f"{cat}.wav"
    if lib_file.exists():
        return {"category": cat, "path": str(lib_file), "source": "licensed_library"}
    target_dir = cache_dir or (DATA_DIR / "sfx_cache")
    target = target_dir / f"{cat}.wav"
    if target.exists() and target.stat().st_size > 100:
        return {"category": cat, "path": str(target), "source": "cache"}
    if allow_elevenlabs and _try_elevenlabs_sfx(cat, target):
        return {"category": cat, "path": str(target), "source": "elevenlabs_api"}
    _synth_sfx(cat, target)
    return {"category": cat, "path": str(target), "source": "procedural_synth"}


def auto_place_sfx_events(shots: list[dict[str, Any]], beats: list[float] | None = None, duration: float = 10.0) -> list[dict[str, Any]]:
    """Map shot transitions, text hits, and beat drops to exact SFX cues."""
    events: list[dict[str, Any]] = []
    for shot in shots:
        end = float(shot.get("end") or 0.0)
        start = float(shot.get("start") or 0.0)
        tr = str(shot.get("transitionOut") or "").lower().strip()
        if tr and end < duration - 0.1:
            cat = _TRANSITION_TO_SFX.get(tr, "whoosh")
            t_cue = max(0.0, end - (0.35 if cat == "riser" else 0.12))
            events.append({"time": round(t_cue, 3), "category": cat, "gain": 0.45, "reason": f"transition:{tr}"})
        if shot.get("textHit") or shot.get("ocrText"):
            events.append({"time": round(start + 0.08, 3), "category": "pop", "gain": 0.28, "reason": "text_hit"})
    if beats:
        # Place clean sub-drops on major downbeats (every 4th beat, max 3)
        for idx, b in enumerate(beats):
            if idx % 4 == 0 and 0.1 < b < duration - 0.4 and len([e for e in events if e["category"] == "subdrop"]) < 3:
                events.append({"time": round(float(b), 3), "category": "subdrop", "gain": 0.36, "reason": f"downbeat:{idx}"})
    events.sort(key=lambda e: e["time"])
    return events[:16]
