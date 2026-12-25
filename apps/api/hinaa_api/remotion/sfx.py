"""Phase 4 Procedural & Licensed SFX Library and Event-Synced Cue Placer."""

from __future__ import annotations

import io
import math
import random
import shutil
import wave
from pathlib import Path
from typing import Any

import numpy as np

from ..config import DATA_DIR
from ..runtime_paths import project_root

SFX_SAMPLE_RATE = 48000
_SUPPORTED_SFX_EXTS = (".wav", ".mp3", ".ogg", ".m4a", ".flac")

# Visual event kind -> [(sfx_prefix, offset_sec, gain)]
CUE_MAP: dict[str, list[tuple[str, float, float]]] = {
    "slash": [("whoosh", -0.04, 0.72), ("hit", 0.06, 0.92)],
    "impact": [("hit", 0.0, 0.95), ("sub", 0.0, 0.68)],
    "whip": [("whoosh", -0.05, 0.68)],
    "text_slam": [("hit", 0.0, 0.56)],
    "riser": [("riser", -1.6, 0.55)],
    "glitch": [("glitch", 0.0, 0.50)],
}


def sfx_library_dir() -> Path:
    d = DATA_DIR / "sfx"
    d.mkdir(parents=True, exist_ok=True)
    return d


def user_sfx_dir() -> Path:
    return (project_root() / "assets" / "sfx").resolve()


def _write_stereo_wav(path: Path, stereo: np.ndarray, sr: int = SFX_SAMPLE_RATE) -> None:
    clipped = np.clip(stereo, -0.98, 0.98)
    int16 = (clipped * 32767.0).astype("<i2").reshape(-1)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(int16.tobytes())
    path.write_bytes(buf.getvalue())


def _synth_whoosh(seed: int, dur: float = 0.44) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(dur * SFX_SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SFX_SAMPLE_RATE
    noise = rng.standard_normal(n).astype(np.float32)
    # Smooth two-stage lowpass/bandpass effect via rolling difference + sine air sweep
    smooth = np.convolve(noise, np.ones(11, dtype=np.float32) / 11.0, mode="same")
    env = np.sin(math.pi * (t / dur)) ** 1.6
    sweep_f = 180.0 + 950.0 * np.sin(math.pi * (t / dur))
    phase = np.cumsum(2.0 * math.pi * sweep_f / SFX_SAMPLE_RATE)
    air = np.sin(phase).astype(np.float32) * 0.25 + smooth * 0.72
    sig_l = air * env * 0.75
    sig_r = np.roll(air, 9) * env * 0.75
    return np.stack([sig_l, sig_r], axis=1)


def _synth_hit(seed: int, pitch: float = 165.0, dur: float = 0.36) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(dur * SFX_SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SFX_SAMPLE_RATE
    crack = rng.standard_normal(n).astype(np.float32) * np.exp(-t * 48.0) * 0.65
    f = pitch * np.exp(-t * 14.0) + 42.0
    body = np.sin(np.cumsum(2.0 * math.pi * f / SFX_SAMPLE_RATE)).astype(np.float32) * np.exp(-t * 12.0) * 0.85
    hit = np.tanh((crack + body) * 1.4) * 0.85
    return np.stack([hit, np.roll(hit, 4)], axis=1)


def _synth_sub(seed: int, dur: float = 0.78) -> np.ndarray:
    n = int(dur * SFX_SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SFX_SAMPLE_RATE
    f = 34.0 + 70.0 * np.exp(-t * 9.0)
    phase = np.cumsum(2.0 * math.pi * f / SFX_SAMPLE_RATE)
    env = np.minimum(1.0, t / 0.008) * np.exp(-t * 4.2)
    sub = np.tanh(np.sin(phase).astype(np.float32) * 1.3) * env * 0.88
    return np.stack([sub, sub], axis=1)


def _synth_riser(seed: int, dur: float = 1.65) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(dur * SFX_SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SFX_SAMPLE_RATE
    p = t / dur
    freq = 160.0 + 1480.0 * (p ** 2.2)
    phase = np.cumsum(2.0 * math.pi * freq / SFX_SAMPLE_RATE)
    noise = rng.standard_normal(n).astype(np.float32)
    hp = np.concatenate([np.zeros(1, dtype=np.float32), np.diff(noise)])
    env = (p ** 1.7) * np.minimum(1.0, (dur - t) / 0.04)
    sig = (np.sin(phase).astype(np.float32) * 0.55 + hp * 0.32) * env * 0.65
    return np.stack([sig, np.roll(sig, 6)], axis=1)


def _synth_glitch(seed: int, dur: float = 0.30) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(dur * SFX_SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SFX_SAMPLE_RATE
    gate = ((np.floor(t * 36.0) % 2) == 0).astype(np.float32)
    f = 620.0 + 980.0 * ((np.floor(t * 24.0) * 17 % 7) / 7.0)
    fm = np.sin(2.0 * math.pi * f * t + 3.0 * np.sin(2.0 * math.pi * 190.0 * t)).astype(np.float32)
    burst = rng.standard_normal(n).astype(np.float32) * 0.25
    env = np.minimum(1.0, t / 0.005) * np.exp(-t * 5.0) * gate
    sig = np.tanh((fm * 0.65 + burst) * env * 1.3) * 0.72
    return np.stack([sig, np.roll(sig, 14)], axis=1)


def ensure_default_sfx_library(target_dir: Path | None = None) -> Path:
    """Create procedural royalty-free WAV SFX assets if missing in DATA_DIR/sfx."""
    sfx_dir = target_dir or sfx_library_dir()
    sfx_dir.mkdir(parents=True, exist_ok=True)
    specs = {
        "whoosh_01.wav": lambda: _synth_whoosh(101),
        "whoosh_02.wav": lambda: _synth_whoosh(102, 0.36),
        "hit_01.wav": lambda: _synth_hit(201, 165.0),
        "hit_02.wav": lambda: _synth_hit(202, 220.0, 0.28),
        "sub_01.wav": lambda: _synth_sub(301),
        "riser_01.wav": lambda: _synth_riser(401),
        "glitch_01.wav": lambda: _synth_glitch(501),
    }
    for fname, builder in specs.items():
        fpath = sfx_dir / fname
        if not fpath.is_file() or fpath.stat().st_size < 128:
            _write_stereo_wav(fpath, builder())
    return sfx_dir


def _list_user_sfx_for_prefix(prefix: str, custom_dir: Path | None = None) -> list[Path]:
    root = custom_dir if custom_dir is not None else user_sfx_dir()
    if not root.is_dir():
        return []
    found: list[Path] = []
    sub = root / prefix
    if sub.is_dir():
        for ext in _SUPPORTED_SFX_EXTS:
            found.extend(sorted(sub.glob(f"*{ext}")))
    for ext in _SUPPORTED_SFX_EXTS:
        found.extend(sorted(root.glob(f"{prefix}_*{ext}")))
        exact = root / f"{prefix}{ext}"
        if exact.is_file():
            found.append(exact)
    # Deduplicate preserving deterministic sort order
    dedup = {p.resolve(): p for p in found if p.is_file() and p.stat().st_size >= 64}
    return sorted(dedup.values(), key=lambda p: str(p).lower())


def list_sfx_catalog(target_dir: Path | None = None, *, custom_dir: Path | None = None) -> dict[str, Any]:
    sfx_dir = ensure_default_sfx_library(target_dir)
    catalog: dict[str, Any] = {}
    user_packs: dict[str, list[str]] = {}
    procedural: dict[str, list[str]] = {}
    for prefix in ("whoosh", "hit", "sub", "riser", "glitch"):
        u_files = [p.name for p in _list_user_sfx_for_prefix(prefix, custom_dir)]
        p_files = sorted(p.name for p in sfx_dir.glob(f"{prefix}_*.wav"))
        user_packs[prefix] = u_files
        procedural[prefix] = p_files
        catalog[prefix] = u_files if u_files else p_files
    catalog["user_packs"] = user_packs
    catalog["procedural"] = procedural
    catalog["user_pack_active"] = any(bool(v) for v in user_packs.values())
    return catalog


def _pick_sfx_path(
    prefix: str,
    sfx_dir: Path,
    rng: random.Random,
    *,
    custom_dir: Path | None = None,
) -> tuple[Path, str]:
    user_files = _list_user_sfx_for_prefix(prefix, custom_dir)
    if user_files:
        return rng.choice(user_files), "user_pack"
    files = sorted(sfx_dir.glob(f"{prefix}_*.wav"))
    if not files:
        ensure_default_sfx_library(sfx_dir)
        files = sorted(sfx_dir.glob(f"{prefix}_*.wav"))
    if not files:
        raise FileNotFoundError(f"No SFX WAV files found for prefix '{prefix}' in {sfx_dir}")
    return rng.choice(files), "procedural"


def summarize_sfx_sources(cues: list[dict[str, Any]]) -> str:
    sources = {str(c.get("_source") or c.get("source") or "procedural") for c in cues if isinstance(c, dict)}
    sources.discard("")
    if not sources:
        return "none"
    if sources == {"user_pack"}:
        return "user_pack"
    if "user_pack" in sources and "procedural" in sources:
        return "mixed"
    return "procedural"


def place_sfx(
    events: list[dict[str, Any]],
    *,
    duration_seconds: float | None = None,
    stage_dir: Path | None = None,
    rel_prefix: str = "sfx",
    seed: int = 42,
    custom_sfx_dir: Path | None = None,
    out_meta: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Map visual events `[{'t': float, 'kind': str}, ...]` to timed Remotion SFX cues
    `[{'t': float, 'file': str, 'gain': float}, ...]`.
    Prefers user-supplied SFX files under `assets/sfx/` when present, falling back cleanly
    to generated procedural WAVs per category.
    When `stage_dir` is provided, copies referenced SFX files cleanly into `stage_dir`.
    """
    sfx_dir = ensure_default_sfx_library()
    rng = random.Random(seed)
    cues: list[dict[str, Any]] = []
    copied: dict[str, str] = {}
    used_sources: set[str] = set()
    user_files_used: set[str] = set()
    proc_files_used: set[str] = set()

    if stage_dir is not None:
        stage_dir.mkdir(parents=True, exist_ok=True)

    for ev in events:
        kind = str(ev.get("kind") or "").strip().lower()
        t_raw = float(ev.get("t") or 0.0)
        for prefix, offset, gain in CUE_MAP.get(kind, ()):
            cue_t = round(max(0.0, t_raw + offset), 3)
            if duration_seconds is not None and cue_t >= max(0.2, duration_seconds - 0.1):
                continue
            src_audio, src_origin = _pick_sfx_path(prefix, sfx_dir, rng, custom_dir=custom_sfx_dir)
            used_sources.add(src_origin)
            if src_origin == "user_pack":
                user_files_used.add(src_audio.name)
            else:
                proc_files_used.add(src_audio.name)
            stage_key = f"{src_origin}:{src_audio.resolve()}"
            out_name = f"user_{src_audio.name}" if src_origin == "user_pack" else src_audio.name
            if stage_dir is not None:
                if stage_key not in copied:
                    shutil.copy2(src_audio, stage_dir / out_name)
                    copied[stage_key] = f"{rel_prefix.rstrip('/')}/{out_name}"
                rel_file = copied[stage_key]
            else:
                rel_file = f"{rel_prefix.rstrip('/')}/{out_name}"
            cues.append({"t": cue_t, "file": rel_file, "gain": gain})

    if out_meta is not None:
        if not used_sources:
            src_kind = "none"
        elif used_sources == {"user_pack"}:
            src_kind = "user_pack"
        elif "user_pack" in used_sources:
            src_kind = "mixed"
        else:
            src_kind = "procedural"
        out_meta["sfx_source"] = src_kind
        out_meta["user_files"] = sorted(user_files_used)
        out_meta["procedural_files"] = sorted(proc_files_used)

    return sorted(cues, key=lambda c: c["t"])
