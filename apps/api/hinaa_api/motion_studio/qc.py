"""Temporal frame QC, motion-delta verification, and contrast/clipping diagnostics."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..errors import HinaaError


def evaluate_rendered_frames(frames_dir: Path, total_frames: int) -> dict[str, Any]:
    """Inspect sampled rendered JPEG frames for visual contrast, motion evolution, and clipping.

    Raises `HinaaError("RENDER_QC_FAILED", ...)` if frames are completely blank/uniform.
    """
    if total_frames <= 0:
        return {"sampled_frames": 0, "peak_luma_stddev": 0.0, "motion_delta": 0.0, "warnings": []}

    from PIL import Image, ImageChops, ImageStat

    sample_indices = sorted(
        {max(0, min(total_frames - 1, int(total_frames * frac))) for frac in (0.10, 0.35, 0.65, 0.90)}
    )
    samples: list[Image.Image] = []
    peak_stddev = 0.0
    luma_means: list[float] = []
    black_ratios: list[float] = []
    max_lumas: list[int] = []
    visible_ratios: list[float] = []

    for idx in sample_indices:
        fp = frames_dir / f"frame_{idx:05d}.jpg"
        if not fp.is_file():
            continue
        with Image.open(fp) as im:
            rgb = im.convert("RGB")
            rgb.load()
            samples.append(rgb)
            st = ImageStat.Stat(rgb)
            peak_stddev = max(peak_stddev, max(st.stddev))
            gray = rgb.convert("L")
            luma_means.append(float(ImageStat.Stat(gray).mean[0]))
            hist = gray.histogram()
            total_px = max(1, rgb.width * rgb.height)
            black_ratios.append(sum(hist[:8]) / total_px)
            # Track non-black visibility: max grayscale bucket with >0 pixels + % pixels >= 28 luma
            nonzero = [v for v, count in enumerate(hist) if count > 0]
            max_lumas.append(nonzero[-1] if nonzero else 0)
            visible_ratios.append(sum(hist[28:]) / total_px)

    if samples and peak_stddev < 2.0:
        raise HinaaError(
            "RENDER_QC_FAILED",
            "Rendered HTML animation produced blank/solid frames with no visible graphics.",
            422,
            True,
        )

    peak_max_luma = max(max_lumas, default=0)
    max_visible_pct = max(visible_ratios, default=0.0) * 100.0
    avg_luma_mean = (sum(luma_means) / len(luma_means)) if luma_means else 0.0
    if samples and (
        peak_max_luma < 28
        or (max_visible_pct < 0.08 and peak_stddev < 8.0 and avg_luma_mean < 16.0)
    ):
        raise HinaaError(
            "RENDER_QC_FAILED",
            f"Rendered frames are near-black/unvisible (peak_luma={peak_max_luma}, visible_px={max_visible_pct:.2f}%, stddev={peak_stddev:.2f}).",
            422,
            True,
        )

    motion_delta = 0.0
    consecutive_deltas: list[float] = []
    for i in range(1, len(samples)):
        diff = ImageChops.difference(samples[i - 1], samples[i])
        d = sum(ImageStat.Stat(diff).mean) / 3.0
        consecutive_deltas.append(round(d, 3))
    if len(samples) >= 2:
        span_diff = ImageChops.difference(samples[0], samples[-1])
        motion_delta = sum(ImageStat.Stat(span_diff).mean) / 3.0

    qc_warnings: list[str] = []
    if len(samples) >= 2 and motion_delta < 0.15 and max(consecutive_deltas, default=0.0) < 0.15:
        qc_warnings.append("Sampled frames show minimal pixel change across the timeline.")
    avg_black = (sum(black_ratios) / len(black_ratios)) if black_ratios else 0.0
    if avg_black > 0.97:
        qc_warnings.append(f"Average dark-clipped pixels high ({avg_black * 100:.1f}%).")

    return {
        "sampled_frames": len(samples),
        "peak_luma_stddev": round(peak_stddev, 2),
        "motion_delta": round(motion_delta, 2),
        "consecutive_deltas": consecutive_deltas,
        "luma_mean": round(sum(luma_means) / len(luma_means), 2) if luma_means else 0.0,
        "peak_max_luma": int(peak_max_luma),
        "visible_pixel_pct": round(max_visible_pct, 2),
        "clipped_black_pct": round(avg_black * 100.0, 2),
        "warnings": qc_warnings,
    }
