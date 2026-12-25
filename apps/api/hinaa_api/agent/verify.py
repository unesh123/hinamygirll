"""Post-action file verifiers per output modality."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Any


def verify_video(
    path: str,
    expected_duration: float | None = None,
    tolerance: float = 0.15,
) -> dict[str, Any]:
    """Verify rendered video exists, passes ffprobe inspection, and matches duration."""
    ffprobe_bin = shutil.which("ffprobe") or "ffprobe"
    out = subprocess.run(  # noqa: S603
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,avg_frame_rate",
            "-of",
            "json",
            path,
        ],
        capture_output=True,
        text=True,
        check=True, timeout=15,
    ).stdout
    parsed = json.loads(out)
    meta = parsed["format"]
    streams = parsed.get("streams") or []
    assert any(s.get("codec_type") == "video" for s in streams), "no video stream in container"
    dur = float(meta["duration"])
    assert dur > 0, f"invalid video duration: {dur}"
    size = int(meta.get("size") or os.path.getsize(path))

    min_bytes = max(2048, min(100_000, int(round(dur * 4_000))))
    assert size >= min_bytes, f"file too small: {size} bytes (< {min_bytes})"
    if expected_duration is not None:
        assert abs(dur - expected_duration) <= tolerance, (
            f"duration mismatch: got {dur:.2f}s, expected {expected_duration:.2f}s"
        )
    from fractions import Fraction
    stream = next(s for s in streams if s.get("codec_type") == "video")
    fps = float(Fraction(stream.get("avg_frame_rate") or "0"))
    if fps <= 0:
        raise ValueError("Missing video frame rate")
    # A valid container header alone cannot establish playable output.
    sample = subprocess.run(
        [shutil.which("ffmpeg") or "ffmpeg", "-nostdin", "-v", "error", "-xerror",
         "-ss", str(dur / 2), "-i", path, "-map", "0:v:0", "-frames:v", "1",
         "-vf", "scale=64:36", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
        capture_output=True, timeout=20, check=True,
    ).stdout
    if len(sample) != 64 * 36 * 3:
        raise ValueError("No decodable midpoint frame")
    return {"duration": dur, "size": size, "ok": True, "fps": fps,
            "width": stream["width"], "height": stream["height"], "decodedMidpoint": True}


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
