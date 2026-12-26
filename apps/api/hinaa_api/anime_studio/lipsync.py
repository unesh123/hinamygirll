"""Devanagari + English phoneme lip-sync engine ported directly from `talk.py`.

Features:
  - 0.035s audio lead so lips open slightly before the sound hits
  - Bilabial closure pinning (प/फ/ब/भ/म and English p/b/m) so mouths truly shut
  - Bandpass (180-3800 Hz) RMS loudness envelope via ffmpeg (zero librosa requirement)
  - 4-frame full eye blinks every 2-3s, head sway, chin drop, eyebrow lift
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from .face_rig import RIG_H, RIG_W, render_rig_frame

EN_TO_DEVA = {
    "just": "जस्ट",
    "go": "गो",
    "away": "अवे",
    "of": "ऑफ",
    "course": "कोर्स",
    "will": "विल",
    "you": "यू",
    "marry": "मैरी",
    "me": "मी",
    "are": "आर",
    "sure": "शूर",
}

VOWELS = {
    "अ": (0.55, 0.95, 1.4),
    "आ": (1.0, 1.0, 2.4),
    "इ": (0.34, 1.08, 1.3),
    "ई": (0.36, 1.12, 2.2),
    "उ": (0.3, 0.62, 1.3),
    "ऊ": (0.32, 0.58, 2.2),
    "ए": (0.52, 1.08, 2.1),
    "ऐ": (0.68, 1.05, 2.2),
    "ओ": (0.6, 0.68, 2.2),
    "औ": (0.72, 0.78, 2.2),
    "ऑ": (0.75, 0.8, 2.2),
    "ऋ": (0.3, 1.0, 1.3),
}

MATRAS = dict(zip("ािीुूेैोौॉृ", "आइईउऊएऐओऔऑऋ"))

EN_VOWELS = {
    "a": (0.9, 1.0, 2.0),
    "e": (0.5, 1.08, 1.8),
    "i": (0.35, 1.1, 1.5),
    "o": (0.62, 0.66, 2.0),
    "u": (0.32, 0.6, 1.6),
    "y": (0.36, 1.05, 1.4),
}


def phoneme_units(text: str) -> list[tuple[str, float, float, float]]:
    """Convert a Devanagari or English word into `(kind, open, width, dur_weight)` tuples."""
    clean = (text or "").lower().strip("।?,.!'\"()[]{}")
    clean = EN_TO_DEVA.get(clean, clean).replace("\u093c", "")
    deva = [c for c in clean if "\u0900" <= c <= "\u097f"]
    out: list[tuple[str, float, float, float]] = []
    if deva:
        for i, c in enumerate(deva):
            if c in VOWELS:
                out.append(("v",) + VOWELS[c])
            elif c in MATRAS:
                out.append(("v",) + VOWELS[MATRAS[c]])
            elif "\u0915" <= c <= "\u0939" or "\u0958" <= c <= "\u095f":
                if c in "पफबभम":
                    out.append(("c", 0.0, 1.0, 0.85))
                elif c == "व":
                    out.append(("c", 0.13, 0.8, 0.8))
                else:
                    out.append(("c", 0.3, 1.05, 0.6))
                nx = deva[i + 1] if i + 1 < len(deva) else None
                if nx is None:
                    if len(deva) <= 1:
                        out.append(("v",) + VOWELS["अ"])
                elif nx in "ंँः" or "\u0904" <= nx <= "\u0939":
                    out.append(("v",) + VOWELS["अ"])
        return out

    # Fallback Latin grapheme-to-phoneme shapes for arbitrary English dialogue
    for c in clean:
        if c in EN_VOWELS:
            out.append(("v",) + EN_VOWELS[c])
        elif c in "pbm":
            out.append(("c", 0.0, 1.0, 0.85))
        elif c in "fv":
            out.append(("c", 0.14, 0.82, 0.8))
        elif c.isalpha():
            out.append(("c", 0.28, 1.02, 0.55))
    return out


def compute_rms_envelope(
    audio_path: str | Path,
    num_frames: int,
    *,
    fps: int = 30,
) -> np.ndarray:
    """Compute per-frame speech-band (180-3800Hz) RMS energy using ffmpeg."""
    p = Path(audio_path)
    if not p.exists() or num_frames <= 0:
        return np.zeros(max(num_frames, 0), dtype=np.float32)

    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    proc = subprocess.run(
        [
            ffmpeg,
            "-v", "error",
            "-i", str(p),
            "-af", "highpass=f=180,lowpass=f=3800",
            "-ac", "1",
            "-ar", "16000",
            "-f", "f32le",
            "-",
        ],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout:
        return np.zeros(num_frames, dtype=np.float32)

    y = np.frombuffer(proc.stdout, np.float32)
    env = np.zeros(num_frames, dtype=np.float32)
    for i in range(num_frames):
        a = max(0, int((i / fps - 0.03) * 16000))
        b = int((i / fps + 0.045) * 16000)
        if a < len(y) and b > a:
            env[i] = float(np.sqrt(np.mean(y[a:b] ** 2) + 1e-9))
    return env


def build_mouth_track(
    words: list[list[Any] | tuple[Any, ...]],
    speaker: str,
    num_frames: int,
    rms_env: np.ndarray,
    *,
    fps: int = 30,
    lead_sec: float = 0.035,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build `(open_curve, width_curve, bilabial_pin_mask)` arrays across `num_frames`."""
    o = np.zeros(num_frames, dtype=np.float64)
    w = np.ones(num_frames, dtype=np.float64)
    pin = np.zeros(num_frames, dtype=bool)
    ws = [x for x in words if len(x) >= 4 and str(x[3]) == speaker]
    if not ws:
        return o, w, pin

    pk: dict[int, float] = {}
    for x in ws:
        a = max(0, int(float(x[1]) * fps))
        b = min(len(rms_env), int(float(x[2]) * fps) + 1)
        pk[id(x)] = float(rms_env[a:b].max()) if b > a else 0.0
    vals = [p for p in pk.values() if p > 0]
    ref = float(np.percentile(vals, 75)) if vals else 1.0
    if ref <= 1e-9:
        ref = 1.0

    for x in ws:
        u = phoneme_units(str(x[0]))
        if not u:
            continue
        T = sum(q[3] for q in u)
        t = float(x[1])
        D = max(float(x[2]) - float(x[1]), 0.12)
        for kind, op, wd, dw in u:
            t1 = t + D * dw / T
            a = int(round((t - lead_sec) * fps))
            b = max(a + 1, int(round((t1 - lead_sec) * fps)))
            for f in range(max(a, 0), min(b, num_frames)):
                e_val = float(rms_env[f]) if f < len(rms_env) else ref
                g = float(np.clip((e_val / ref) ** 0.5, 0.55, 1.15)) if e_val > 0 else 0.85
                if kind == "v":
                    if not pin[f]:
                        o[f] = op * g
                        w[f] = wd
                else:
                    if op == 0.0:
                        o[f] = 0.0
                        pin[f] = True
                        w[f] = 1.0
                    elif not pin[f]:
                        o[f] = max(op, 0.0)
                        w[f] = wd
            t = t1

    s = np.convolve(np.pad(o, 1, mode="edge"), [0.22, 0.56, 0.22], "valid")
    s[pin] = 0.0
    for x in ws:
        a = max(0, int((float(x[1]) - lead_sec) * fps))
        b = min(num_frames, int((float(x[2]) - lead_sec) * fps) + 2)
        vs = [q[1] for q in phoneme_units(str(x[0])) if q[0] == "v"]
        if not vs or b <= a:
            continue
        m = float(s[a:b].max())
        tg = max(vs) * float(np.clip((pk[id(x)] / ref) ** 0.35, 0.8, 1.12)) if pk[id(x)] > 0 else max(vs)
        if m > 0.05:
            s[a:b] = np.where(pin[a:b], 0.0, np.minimum(s[a:b] * np.clip(tg / m, 1.0, 2.4), 1.12))
    w_smooth = np.convolve(np.pad(w, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
    return s, w_smooth, pin


def render_talking_shot(
    rig: dict[str, Any],
    words: list[list[Any] | tuple[Any, ...]],
    speaker: str,
    start_sec: float,
    end_sec: float,
    total_duration_sec: float,
    audio_path: str | Path,
    out_mp4: str | Path,
    *,
    shout: float = 0.88,
    wild: float = 1.0,
    fps: int = 30,
    seed: int = 7,
) -> dict[str, Any]:
    """Render a lip-synced 1080x1350 H.264 talking shot MP4 with zero ghost mouths."""
    out = Path(out_mp4)
    out.parent.mkdir(parents=True, exist_ok=True)
    N = max(1, int(round(total_duration_sec * fps)) + 6)
    s_idx = max(0, int(round(start_sec * fps)))
    e_idx = min(N, max(s_idx + 1, int(round(end_sec * fps))))
    n_frames = e_idx - s_idx

    env = compute_rms_envelope(audio_path, N, fps=fps)
    O, W, _ = build_mouth_track(words, speaker, N, env, fps=fps)
    O = O * float(shout)
    E = np.convolve(O, np.ones(7) / 7.0, "same")

    rng = np.random.RandomState(seed)
    bk = np.zeros(n_frames, dtype=np.float32)
    t_blink = int(8 + rng.rand() * 18)
    while t_blink < n_frames - 7:
        bk[t_blink : t_blink + 4] = 1.0
        t_blink += int(52 + rng.rand() * 40)

    ph = float(rng.rand() * 6.0)
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    proc = subprocess.Popen(
        [
            ffmpeg,
            "-v", "error",
            "-y",
            "-f", "rawvideo",
            "-pix_fmt", "bgr24",
            "-s", f"{RIG_W}x{RIG_H}",
            "-r", str(fps),
            "-i", "-",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "13",
            "-g", "15",
            "-pix_fmt", "yuv420p",
            "-colorspace", "bt709",
            "-color_primaries", "bt709",
            "-color_trc", "bt709",
            "-color_range", "tv",
            str(out),
        ],
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None
    try:
        for f in range(n_frames):
            g = min(s_idx + f, N - 1)
            tt = g / float(fps)
            sw = (
                5.0 * wild * np.sin(tt * 1.7 + ph) + 3.0 * np.sin(tt * 3.1),
                4.0 * np.sin(tt * 2.3 + ph) + 9.0 * wild * float(E[g]),
                0.007 * np.sin(tt * 1.3 + ph) + 0.008 * wild * np.sin(tt * 4.1) * min(1.0, float(E[g]) * 2.0),
            )
            o_val = float(O[g])
            if o_val < 0.09:
                o_val = 0.0
            frame = render_rig_frame(rig, o_val, float(W[g]), float(bk[f]), sw, 7.0 * float(E[g]))
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
    stderr_out = (proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else "").strip()
    rc = proc.wait()
    if rc != 0 or not out.exists():
        raise RuntimeError(f"ffmpeg talking shot render failed (rc={rc}): {stderr_out}")

    return {
        "ok": True,
        "output_path": str(out),
        "frames": n_frames,
        "open_trace": "".join("." if x < 0.09 else str(min(9, int(x * 10))) for x in O[s_idx:e_idx]),
    }
