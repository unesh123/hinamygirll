"""Mux rendered PNG frames + reference audio -> H.264 MP4, then validate before declaring SHIPPED."""

from __future__ import annotations

import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path


def _run(cmd: list[str], timeout: int = 3600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _probe(path: str, *extra: str) -> dict:
    p = _run(["ffprobe", "-v", "error", *extra, "-of", "json", path], 600)
    if p.returncode:
        raise RuntimeError(f"ffprobe failed: {p.stderr[:400]}")
    return json.loads(p.stdout)


def has_audio(path: str) -> bool:
    return any(s.get("codec_type") == "audio" for s in _probe(path, "-show_streams").get("streams", []))


def moov_before_mdat(path: str) -> bool:
    size_total = os.path.getsize(path)
    with open(path, "rb") as f:
        pos = 0
        while pos + 8 <= size_total:
            f.seek(pos)
            size, typ = struct.unpack(">I4s", f.read(8))
            if size == 1:
                size = struct.unpack(">Q", f.read(8))[0]
            elif size == 0:
                size = size_total - pos
            if typ == b"moov":
                return True
            if typ == b"mdat":
                return False
            if size < 8:
                return False
            pos += size
    return False


def mux(frames_dir: str, audio_src: str | None, out: str, fps: float, duration: float) -> list[str]:
    n = round(duration * fps)
    frames = sorted(Path(frames_dir).glob("frame_*.png"))
    if len(frames) != n:
        return [f"frame count {len(frames)} != expected {n} ({duration}s @ {fps})"]
    audio = audio_src if audio_src and has_audio(audio_src) else None
    exact_t = f"{n / fps:.6f}"
    cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i", f"{frames_dir}/frame_%05d.png"]
    if audio:
        cmd += ["-i", audio]
    cmd += ["-map", "0:v:0"] + (["-map", "1:a:0"] if audio else [])
    cmd += [
        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2:out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,format=yuv420p",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-profile:v", "high", "-level:v", "4.1",
        "-pix_fmt", "yuv420p", "-r", str(fps), "-g", str(round(fps * 2)),
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
    ]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-af", "apad"]
    cmd += ["-t", exact_t, "-movflags", "+faststart", out]
    p = _run(cmd)
    return [] if p.returncode == 0 else [f"ffmpeg mux failed: {p.stderr[-800:]}"]


def validate(
    out: str,
    fps: float,
    duration: float,
    expect_audio: bool,
    width: int = 1080,
    height: int = 1920,
    max_black_ratio: float = 0.10,
    max_freeze_sec: float = 3.0,
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    n = round(duration * fps)
    info = _probe(out, "-count_frames", "-show_streams", "-show_format")
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    if not v:
        return ["no video stream"], warnings
    if v.get("codec_name") != "h264":
        errors.append(f"codec {v.get('codec_name')} != h264")
    if v.get("pix_fmt") != "yuv420p":
        errors.append(f"pix_fmt {v.get('pix_fmt')} != yuv420p")
    if (int(v["width"]), int(v["height"])) != (width, height):
        errors.append(f"size {v['width']}x{v['height']} != {width}x{height}")
    frames = int(v.get("nb_read_frames") or 0)
    if frames != n:
        errors.append(f"encoded frames {frames} != expected {n}")
    vdur = frames / fps
    if expect_audio:
        if not a:
            errors.append("audio stream missing")
        else:
            adur = float(a.get("duration") or info["format"]["duration"])
            if abs(adur - vdur) > 1 / fps + 0.03:
                errors.append(f"audio {adur:.3f}s vs video {vdur:.3f}s mismatch")
    if not moov_before_mdat(out):
        errors.append("moov atom not before mdat (faststart missing)")

    p = _run(["ffmpeg", "-v", "info", "-i", out, "-vf", "blackdetect=d=0.25:pix_th=0.06,freezedetect=n=-60dB:d=1.5", "-an", "-f", "null", "-"])
    black = sum(float(x) for x in re.findall(r"black_duration:\s*([\d.]+)", p.stderr))
    freeze = [float(x) for x in re.findall(r"freeze_duration:\s*([\d.]+)", p.stderr)]
    if black > max_black_ratio * vdur:
        errors.append(f"blank/black frames {black:.2f}s > {max_black_ratio:.0%} of duration")
    if black >= vdur - 0.05:
        errors.append("entire video is black")
    if freeze and max(freeze) > max_freeze_sec:
        warnings.append(f"frozen segment {max(freeze):.2f}s (ok only if blueprint has a hold)")
    return errors, warnings


def ship(frames_dir: str, audio_src: str | None, out: str, fps: float, duration: float, **kw) -> dict:
    errors = mux(frames_dir, audio_src, out, fps, duration)
    warnings: list[str] = []
    if not errors:
        errors, warnings = validate(out, fps, duration, expect_audio=bool(audio_src and has_audio(audio_src)), **kw)
    return {"ok": not errors, "out": out if not errors else None, "errors": errors, "warnings": warnings}


if __name__ == "__main__":
    fd, audio, out, fps, dur = sys.argv[1:6]
    print(json.dumps(ship(fd, audio if audio != "-" else None, out, float(fps), float(dur))))
