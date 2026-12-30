"""Reference video style analyzer (`reference_analyze`).

Extracts cut timestamps, shot lengths, pacing, motion energy curve, dominant
color palette, brightness polarity, letterbox ratio, and Remotion grade/accent
suggestions from an uploaded or confined reference video using FFmpeg + Pillow.
"""

from __future__ import annotations

import math
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageStat

from ..errors import HinaaError
from ..music.pipeline import resolve_confined_media_path, resolve_media_asset_path
from .extractors import _get_ffmpeg_bin

_SCENE_PTS_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _color_saturation(rgb: tuple[int, int, int]) -> float:
    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    mx, mn = max(r, g, b), min(r, g, b)
    if mx <= 0.0:
        return 0.0
    return (mx - mn) / mx


def _color_luma(rgb: tuple[int, int, int]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _classify_pacing(avg_shot_len: float) -> str:
    if avg_shot_len <= 0.9:
        return "hyper_fast"
    if avg_shot_len <= 1.8:
        return "fast"
    if avg_shot_len <= 3.5:
        return "medium"
    return "slow"


def _suggest_grade(palette_rgb: list[tuple[int, int, int]], mean_luma: float) -> tuple[str, str]:
    """Map dominant reference colors + luminance to the closest Remotion grade and accent hex."""
    accent_candidates = [
        rgb for rgb in palette_rgb if 28 <= _color_luma(rgb) <= 240 and _color_saturation(rgb) >= 0.22
    ]
    accent_rgb = max(accent_candidates, key=_color_saturation) if accent_candidates else (
        max(palette_rgb, key=_color_luma) if palette_rgb else (76, 141, 255)
    )
    accent_hex = _rgb_to_hex(accent_rgb)

    if not palette_rgb:
        return "none", accent_hex

    avg_sat = sum(_color_saturation(c) for c in palette_rgb) / len(palette_rgb)
    if avg_sat < 0.16:
        return "noir", "#e4e4e7"

    ar, ag, ab = accent_rgb
    if ab > ar * 1.25 and ab > ag * 1.05:
        if mean_luma < 75 and _color_saturation(accent_rgb) >= 0.45:
            return "neon", accent_hex
        return "tealOrange", accent_hex
    if ag > ar * 1.15 and ab > ar * 1.15:
        return "tealOrange", accent_hex
    if ar > ab * 1.35 and ag >= ab * 1.05:
        return "warmFilm", accent_hex
    if _color_saturation(accent_rgb) >= 0.5 and mean_luma < 95:
        return "neon", accent_hex
    return "none", accent_hex


def _detect_scene_cuts(video_path: Path, ffmpeg_bin: str, duration: float, threshold: float = 0.28) -> list[float]:
    """Detect shot cuts using FFmpeg scene-change filter."""
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-i",
            str(video_path),
            "-vf",
            f"select='gt(scene,{threshold})',showinfo",
            "-f",
            "null",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        timeout=max(45, int(duration * 2.0)),
    )
    raw_pts = [float(m.group(1)) for m in _SCENE_PTS_RE.finditer(proc.stderr or "")]
    cuts: list[float] = []
    for t in sorted(raw_pts):
        if t < 0.25 or t > max(0.3, duration - 0.2):
            continue
        if not cuts or (t - cuts[-1]) >= 0.25:
            cuts.append(round(t, 3))
    return cuts


def _sample_frames(
    video_path: Path,
    ffmpeg_bin: str,
    out_dir: Path,
    duration: float,
    sample_count: int,
) -> list[tuple[float, Path]]:
    """Extract evenly spaced JPEG thumbnails for palette, motion, polarity, and typography analysis."""
    if duration <= 0.0:
        return []
    count = max(4, min(120, sample_count))
    fps_rate = max(0.2, min(10.0, count / max(0.5, duration)))
    pattern = str(out_dir / "ref_%04d.jpg")
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-i",
            str(video_path),
            "-vf",
            f"fps={fps_rate:.4f},scale=320:-2",
            "-q:v",
            "4",
            "-frames:v",
            str(count),
            pattern,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        timeout=max(45, int(duration * 2.0)),
    )
    files = sorted(out_dir.glob("ref_*.jpg"))
    out: list[tuple[float, Path]] = []
    n = len(files)
    for idx, fp in enumerate(files):
        t = (idx + 0.5) * (duration / max(1, n))
        out.append((round(min(duration, max(0.0, t)), 3), fp))
    return out


def _detect_letterbox(images: list[Image.Image]) -> bool:
    """Return True if top and bottom bands are consistently near-black across sampled frames."""
    if not images:
        return False
    hits = 0
    for im in images:
        gray = im.convert("L")
        w, h = gray.size
        band_h = max(4, int(h * 0.09))
        top = gray.crop((0, 0, w, band_h))
        bot = gray.crop((0, h - band_h, w, h))
        mid = gray.crop((0, band_h, w, h - band_h))
        top_m = ImageStat.Stat(top).mean[0]
        bot_m = ImageStat.Stat(bot).mean[0]
        mid_m = ImageStat.Stat(mid).mean[0]
        if top_m < 14.0 and bot_m < 14.0 and mid_m > top_m + 18.0:
            hits += 1
    return hits >= max(2, int(len(images) * 0.6))


def _resample_curve(values: list[float], target_len: int = 32) -> list[float]:
    if not values:
        return [0.0] * target_len
    if len(values) == 1:
        return [round(values[0], 4)] * target_len
    mx = max(values) or 1.0
    norm = [v / mx for v in values]
    out: list[float] = []
    for i in range(target_len):
        pos = i * (len(norm) - 1) / max(1, target_len - 1)
        lo = int(math.floor(pos))
        hi = min(len(norm) - 1, lo + 1)
        frac = pos - lo
        val = norm[lo] * (1.0 - frac) + norm[hi] * frac
        out.append(round(val, 4))
    return out


def analyze_reference_video(
    *,
    asset_id: str | None = None,
    file_path: str | None = None,
    _verified_path: Path | None = None,
    scene_threshold: float = 0.28,
    sample_count: int = 24,
    tenant_id: str = "default_tenant",
) -> dict[str, Any]:
    """Analyze a reference video and return a structured `ReferenceStyleProfile` dict."""
    target: Path | None = None
    if _verified_path is not None:
        target = _verified_path.resolve()
    elif asset_id:
        target, _ = resolve_media_asset_path(asset_id, tenant_id)
        if not target:
            raise HinaaError("ASSET_NOT_FOUND", f"Reference video asset '{asset_id}' not found.", 404, False)
    elif file_path:
        target = resolve_confined_media_path(file_path, code="BAD_REFERENCE_PATH", label="Reference video")
    else:
        raise HinaaError("MISSING_REFERENCE", "Provide asset_id or file_path.", 400, False)

    if not target.is_file():
        raise HinaaError("ASSET_NOT_FOUND", f"Reference video file missing: {target.name}", 404, False)

    ffmpeg_bin = _get_ffmpeg_bin()
    from .video_inspector import _probe_video_metadata
    meta = _probe_video_metadata(str(target), ffmpeg_bin)
    duration = float(meta.get("duration_seconds") or 0.0)
    if duration <= 0.0:
        raise HinaaError("BAD_REFERENCE_VIDEO", "Could not determine duration of reference video.", 422, False)

    cuts = _detect_scene_cuts(target, ffmpeg_bin, duration, threshold=max(0.1, min(0.8, scene_threshold)))

    palette_counts: dict[tuple[int, int, int], int] = {}
    luma_samples: list[float] = []
    contrast_samples: list[float] = []
    raw_motion: list[float] = []
    peak_motion_times: list[float] = []

    with tempfile.TemporaryDirectory(prefix="hina_ref_analyze_") as td:
        sampled = _sample_frames(target, ffmpeg_bin, Path(td), duration, sample_count=sample_count)
        loaded: list[tuple[float, Image.Image]] = []
        for t, fp in sampled:
            with Image.open(fp) as im:
                rgb = im.convert("RGB")
                rgb.load()
                loaded.append((t, rgb))

        # Palette extraction (quantize evenly spaced frames)
        for _, rgb in loaded[:: max(1, len(loaded) // 8)]:
            q = rgb.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
            pal = q.getpalette() or []
            colors = q.getcolors() or []
            for count, idx in colors:
                base = idx * 3
                if base + 2 >= len(pal):
                    continue
                c_rgb = (int(pal[base]), int(pal[base + 1]), int(pal[base + 2]))
                # Bucket to nearest 16 for clean dominant clustering
                bucket = ((c_rgb[0] // 16) * 16, (c_rgb[1] // 16) * 16, (c_rgb[2] // 16) * 16)
                palette_counts[bucket] = palette_counts.get(bucket, 0) + int(count)

        # Frame-to-frame motion delta & luminance/contrast
        prev_gray: Image.Image | None = None
        for t, rgb in loaded:
            gray = rgb.convert("L")
            st = ImageStat.Stat(gray)
            luma_samples.append(float(st.mean[0]))
            contrast_samples.append(float(st.stddev[0]))
            if prev_gray is not None:
                diff = ImageChops.difference(gray, prev_gray)
                raw_motion.append(float(ImageStat.Stat(diff).mean[0]))
            prev_gray = gray

        # Adaptive fallback cut detection for clean motion-graphics references where scene filter misses cuts
        if not cuts and len(raw_motion) >= 3:
            mean_m = sum(raw_motion) / len(raw_motion)
            thresh = max(12.0, mean_m * 1.9)
            for idx, m_val in enumerate(raw_motion):
                if m_val >= thresh:
                    t = loaded[idx + 1][0]
                    if 0.25 <= t <= duration - 0.2 and (not cuts or t - cuts[-1] >= 0.35):
                        cuts.append(round(t, 3))

        # Top motion peaks
        if raw_motion:
            ranked = sorted(enumerate(raw_motion), key=lambda pair: pair[1], reverse=True)
            for idx, val in ranked:
                if val <= 2.0:
                    continue
                t = loaded[idx + 1][0]
                if all(abs(t - prev) >= 0.6 for prev in peak_motion_times):
                    peak_motion_times.append(round(t, 3))
                if len(peak_motion_times) >= 8:
                    break
            peak_motion_times.sort()

        letterbox = _detect_letterbox([im for _, im in loaded])

    sorted_palette = [rgb for rgb, _ in sorted(palette_counts.items(), key=lambda kv: kv[1], reverse=True)]
    dominant_palette = [_rgb_to_hex(c) for c in sorted_palette[:6]]

    boundaries = [0.0, *cuts, round(duration, 3)]
    shot_lengths = [
        round(boundaries[i + 1] - boundaries[i], 3)
        for i in range(len(boundaries) - 1)
        if boundaries[i + 1] - boundaries[i] > 0.05
    ]
    avg_shot_len = round(sum(shot_lengths) / max(1, len(shot_lengths)), 3) if shot_lengths else round(duration, 3)
    cuts_per_min = round((len(cuts) / max(0.5, duration)) * 60.0, 2)
    pacing = _classify_pacing(avg_shot_len)

    mean_luma = round(sum(luma_samples) / max(1, len(luma_samples)), 2)
    mean_contrast = round(sum(contrast_samples) / max(1, len(contrast_samples)), 2)
    polarity = "dark_bg_light_text" if mean_luma < 115.0 else "light_bg_dark_text"

    suggested_grade, suggested_accent = _suggest_grade(sorted_palette[:6], mean_luma)
    w = int(meta.get("width") or 0)
    h = int(meta.get("height") or 0)
    aspect = "9:16" if (h > w and w > 0) else ("1:1" if (w == h and w > 0) else "16:9")

    # Typography hints inferred deterministically from contrast + pacing + polarity
    typo_style = (
        "bold_kinetic_slam"
        if pacing in {"hyper_fast", "fast"} and mean_contrast >= 45.0
        else ("editorial_clean" if mean_contrast < 45.0 else "cinematic_title")
    )

    return {
        "status": "ok",
        "source_asset_id": asset_id,
        "source_file": target.name,
        "duration_seconds": round(duration, 3),
        "width": w,
        "height": h,
        "fps": meta.get("fps"),
        "aspect": aspect,
        "cut_times_sec": cuts,
        "shot_count": len(shot_lengths),
        "shot_lengths_sec": shot_lengths,
        "avg_shot_length_sec": avg_shot_len,
        "cuts_per_minute": cuts_per_min,
        "pacing": pacing,
        "motion_energy_curve": _resample_curve(raw_motion, target_len=32),
        "peak_motion_times_sec": peak_motion_times,
        "dominant_palette": dominant_palette,
        "suggested_accent": suggested_accent,
        "suggested_grade": suggested_grade,
        "mean_luma": mean_luma,
        "mean_contrast": mean_contrast,
        "polarity": polarity,
        "letterbox": letterbox,
        "typography_style_hint": typo_style,
    }
