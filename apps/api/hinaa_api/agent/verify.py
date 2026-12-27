"""Post-action file verifiers per output modality."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from fractions import Fraction
from typing import Any


def _sample_frame_stats(ffmpeg_bin: str, path: str, timestamp: float) -> tuple[bool, float]:
    """Decode one frame as 64x36 RGB24 and return (decoded, max_channel_spatial_std).

    Computing variance per RGB channel across pixels ensures any spatially uniform
    solid frame (black, white, red, blue, etc.) yields ~0.0 instead of false variance
    from R/G/B byte interleaving.
    """
    proc = subprocess.run(  # noqa: S603
        [
            ffmpeg_bin,
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-ss",
            f"{max(0.0, timestamp):.3f}",
            "-i",
            path,
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-vf",
            "scale=64:36",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        capture_output=True,
        timeout=20,
        check=True,
    )
    sample = proc.stdout
    expected = 64 * 36 * 3
    if len(sample) != expected:
        return False, 0.0
    pixel_count = 64 * 36
    channel_stds: list[float] = []
    for ch in range(3):
        vals = sample[ch::3]
        mean = sum(vals) / pixel_count
        var = sum((v - mean) ** 2 for v in vals) / pixel_count
        channel_stds.append(var ** 0.5)
    return True, max(channel_stds)


def verify_video(
    path: str,
    expected_duration: float | None = None,
    tolerance: float = 0.15,
    *,
    require_audio: bool = False,
    check_blank: bool = True,
    blank_std_threshold: float = 2.5,
) -> dict[str, Any]:
    """Verify rendered video exists, passes ffprobe inspection, matches duration,
    decodes start/midpoint/end frames, and detects silent or solid/blank exports."""
    ffprobe_bin = shutil.which("ffprobe") or "ffprobe"
    ffmpeg_bin = shutil.which("ffmpeg") or "ffmpeg"
    out = subprocess.run(  # noqa: S603
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,avg_frame_rate,color_space,sample_rate",
            "-of",
            "json",
            path,
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    ).stdout
    parsed = json.loads(out)
    meta = parsed["format"]
    streams = parsed.get("streams") or []
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    assert v_streams, "no video stream in container"
    dur = float(meta["duration"])
    assert dur > 0, f"invalid video duration: {dur}"
    size = int(meta.get("size") or os.path.getsize(path))

    min_bytes = max(2048, min(100_000, int(round(dur * 4_000))))
    assert size >= min_bytes, f"file too small: {size} bytes (< {min_bytes})"
    if expected_duration is not None:
        assert abs(dur - expected_duration) <= tolerance, (
            f"duration mismatch: got {dur:.2f}s, expected {expected_duration:.2f}s"
        )
    stream = v_streams[0]
    fps = float(Fraction(stream.get("avg_frame_rate") or "0"))
    if fps <= 0:
        raise ValueError("Missing video frame rate")

    has_audio = bool(a_streams)
    audio_codec = a_streams[0].get("codec_name") if has_audio else None
    sample_rate_hz = int(a_streams[0]["sample_rate"]) if has_audio and a_streams[0].get("sample_rate") else None
    color_space = stream.get("color_space")

    if require_audio and not has_audio:
        raise ValueError("Video is missing required audio stream")

    # Probe start, midpoint, and near-end frames so container-only or solid-black renders fail honestly.
    probe_times = [min(0.1, dur * 0.1), dur / 2.0, max(0.0, dur - 0.15)]
    if dur < 0.35:
        probe_times = [dur / 2.0]
    frame_stds: list[float] = []
    for ts in probe_times:
        decoded, std = _sample_frame_stats(ffmpeg_bin, path, ts)
        if not decoded:
            raise ValueError(f"No decodable frame at {ts:.2f}s")
        frame_stds.append(round(std, 2))

    blank_frames = sum(1 for std in frame_stds if std < blank_std_threshold)
    if check_blank and blank_frames == len(frame_stds):
        raise ValueError(
            f"All {len(frame_stds)} sampled frames appear blank/solid (pixel std {frame_stds} < {blank_std_threshold})"
        )

    return {
        "duration": dur,
        "size": size,
        "ok": True,
        "fps": fps,
        "width": stream["width"],
        "height": stream["height"],
        "codec": stream.get("codec_name"),
        "color_space": color_space,
        "has_audio": has_audio,
        "audio_codec": audio_codec,
        "sample_rate_hz": sample_rate_hz,
        "decodedMidpoint": True,
        "sampled_frames": len(frame_stds),
        "frame_stds": frame_stds,
        "blank_frame_count": blank_frames,
    }


def verify_audio(path: str, min_duration: float = 0.1) -> dict[str, Any]:
    """Verify audio file exists, contains an audio stream, and meets minimum duration."""
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(f"Audio file not found: {path}")
    size = os.path.getsize(path)
    if size <= 128:
        raise ValueError(f"Audio file too small: {size} bytes")
    ffprobe_bin = shutil.which("ffprobe") or "ffprobe"
    out = subprocess.run(  # noqa: S603
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,sample_rate,channels",
            "-of",
            "json",
            path,
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    ).stdout
    parsed = json.loads(out)
    a_streams = [s for s in (parsed.get("streams") or []) if s.get("codec_type") == "audio"]
    if not a_streams:
        raise ValueError("No audio stream found in file")
    dur = float((parsed.get("format") or {}).get("duration") or 0.0)
    if dur < min_duration:
        raise ValueError(f"Audio duration too short: {dur:.2f}s (< {min_duration:.2f}s)")
    a = a_streams[0]
    return {
        "ok": True,
        "duration": dur,
        "size": size,
        "codec": a.get("codec_name"),
        "sample_rate_hz": int(a["sample_rate"]) if a.get("sample_rate") else None,
        "channels": int(a["channels"]) if a.get("channels") else None,
    }


def verify_html(path: str, min_bytes: int = 80) -> dict[str, Any]:
    """Verify generated HTML file is readable UTF-8, non-empty, and has balanced <script> tags."""
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(f"HTML file not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    size = len(html.encode("utf-8"))
    if size < min_bytes:
        raise ValueError(f"HTML file too small: {size} bytes (< {min_bytes})")
    lower = html.lower()
    if "<html" not in lower and "<!doctype html" not in lower:
        raise ValueError("Missing <html> or <!doctype html> root declaration")
    open_scripts = len(re.findall(r"<script\b[^>]*>", lower))
    close_scripts = len(re.findall(r"</script\s*>", lower))
    if open_scripts != close_scripts:
        raise ValueError(f"Unbalanced <script> tags: {open_scripts} open vs {close_scripts} close")
    has_body = "<body" in lower
    if not has_body:
        raise ValueError("Missing <body> element in HTML document")
    return {
        "ok": True,
        "size": size,
        "script_tags": open_scripts,
        "has_canvas": "<canvas" in lower,
        "has_svg": "<svg" in lower,
    }


def verify_image(path: str) -> dict[str, Any]:
    """Verify generated image decodes cleanly via Pillow and meets minimum pixel size."""
    from PIL import Image

    with Image.open(path) as im:
        im.verify()
    with Image.open(path) as im:
        w, h = im.size
    assert w >= 512 and h >= 512, f"undersized: {w}x{h}"
    return {"width": w, "height": h, "ok": True}


def verify_pdf(path: str) -> dict[str, Any]:
    """Verify generated PDF header and minimum size."""
    with open(path, "rb") as f:
        head = f.read(5)
    assert head == b"%PDF-", "not a valid PDF"
    assert os.path.getsize(path) > 5_000, "PDF suspiciously small"
    return {"ok": True}
