"""Reference-Aware Side-by-Side Frame Compare & Vision-Critic Diff Module.

Extracts matched timestamp frames from the reference video AND HINA's rendered MP4,
stitches a labeled side-by-side contact sheet PNG (`REF | RENDER`), computes objective
per-pair metrics (luminance delta, RGB palette distance, edge density delta), and
prepares a structured vision-critic prompt for the Fix loop & Best-of-N ranking.
"""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any


def _run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _probe_duration(path: Path) -> float:
    p = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)], 30)
    if p.returncode != 0:
        return 0.0
    try:
        return float((json.loads(p.stdout).get("format") or {}).get("duration") or 0.0)
    except Exception:
        return 0.0


def _image_metrics(path: Path) -> dict[str, Any]:
    from PIL import Image, ImageFilter  # type: ignore

    with Image.open(path) as im:
        rgb = im.convert("RGB").resize((96, 96))
        px = list(rgb.getdata())
        mean_r = sum(p[0] for p in px) / len(px)
        mean_g = sum(p[1] for p in px) / len(px)
        mean_b = sum(p[2] for p in px) / len(px)
        luma = 0.2126 * mean_r + 0.7152 * mean_g + 0.0722 * mean_b
        # Edge density proxy via FIND_EDGES
        edges = list(rgb.convert("L").filter(ImageFilter.FIND_EDGES).getdata())
        edge_mean = sum(edges) / len(edges)
        return {
            "meanRgb": [round(mean_r, 1), round(mean_g, 1), round(mean_b, 1)],
            "meanLuma": round(luma, 1),
            "edgeDensity": round(edge_mean, 1),
        }


def build_ref_compare(
    reference_mp4: str | Path,
    render_mp4: str | Path,
    *,
    out_sheet_png: str | Path,
    num_pairs: int = 4,
    pair_width: int = 270,
) -> dict[str, Any]:
    """Extract matched timestamp pairs, compute diffs, and write a labeled REF | RENDER contact sheet PNG."""
    from PIL import Image, ImageDraw  # type: ignore

    ref = Path(reference_mp4).resolve()
    ren = Path(render_mp4).resolve()
    sheet_path = Path(out_sheet_png).resolve()
    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    if not ref.exists() or not ren.exists():
        raise FileNotFoundError("Both reference_mp4 and render_mp4 must exist.")

    dur = min(_probe_duration(ref), _probe_duration(ren))
    if dur <= 0.1:
        raise RuntimeError("Could not determine valid video duration for comparison.")

    timestamps = [round(((i + 0.5) / num_pairs) * dur, 2) for i in range(num_pairs)]
    pairs: list[dict[str, Any]] = []
    rows: list[Image.Image] = []

    with tempfile.TemporaryDirectory(prefix="hina_cmp_") as td:
        tmp = Path(td)
        for i, t in enumerate(timestamps):
            rf = tmp / f"ref_{i}.png"
            rn = tmp / f"ren_{i}.png"
            for src, dst in ((ref, rf), (ren, rn)):
                _run(
                    [
                        "ffmpeg", "-y", "-v", "error",
                        "-ss", f"{t:.3f}", "-i", str(src),
                        "-frames:v", "1",
                        "-vf", f"scale={pair_width}:-2",
                        str(dst),
                    ],
                    timeout=30,
                )
            if not rf.exists() or not rn.exists():
                continue
            rm = _image_metrics(rf)
            nm = _image_metrics(rn)
            color_dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(rm["meanRgb"], nm["meanRgb"])))
            luma_diff = abs(rm["meanLuma"] - nm["meanLuma"])
            edge_diff = abs(rm["edgeDensity"] - nm["edgeDensity"])
            # 0..10 similarity score (higher = closer visual match to reference)
            sim = max(0.0, min(10.0, 10.0 - (color_dist / 45.0) - (luma_diff / 40.0) - (edge_diff / 35.0)))
            dead_frame = nm["edgeDensity"] < 2.2 and nm["meanLuma"] < 40.0
            pairs.append(
                {
                    "t": t,
                    "ref": rm,
                    "render": nm,
                    "colorDist": round(color_dist, 1),
                    "lumaDiff": round(luma_diff, 1),
                    "edgeDiff": round(edge_diff, 1),
                    "similarityScore": round(sim, 2),
                    "deadFrame": dead_frame,
                }
            )
            with Image.open(rf) as ir, Image.open(rn) as in_:
                ir = ir.convert("RGB")
                in_ = in_.convert("RGB")
                h = max(ir.height, in_.height)
                gap = 8
                header = 26
                row_im = Image.new("RGB", (pair_width * 2 + gap * 3, h + header + 8), (12, 13, 18))
                row_im.paste(ir, (gap, header))
                row_im.paste(in_, (pair_width + gap * 2, header))
                draw = ImageDraw.Draw(row_im)
                draw.text((gap + 4, 6), f"REF  t={t:.2f}s  luma={rm['meanLuma']:.0f}", fill=(220, 224, 232))
                draw.text(
                    (pair_width + gap * 2 + 4, 6),
                    f"RENDER  t={t:.2f}s  sim={sim:.1f}/10" + ("  [DEAD!]" if dead_frame else ""),
                    fill=(255, 110, 90) if dead_frame else (120, 235, 175),
                )
                rows.append(row_im)

    if not rows:
        raise RuntimeError("No matched frames could be extracted for comparison.")

    sheet_w = max(r.width for r in rows)
    sheet_h = sum(r.height for r in rows)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (8, 9, 13))
    y = 0
    for r in rows:
        sheet.paste(r, (0, y))
        y += r.height
    sheet.save(sheet_path)

    avg_sim = round(sum(p["similarityScore"] for p in pairs) / len(pairs), 2)
    dead_times = [p["t"] for p in pairs if p["deadFrame"]]
    critic_prompt = (
        "Compare each REF (left) vs RENDER (right) pair at identical timestamps. "
        "Score 0-10 on: timing, typography, motion, color, overall. "
        "List concrete visual fixes for anything worse than the reference (especially dead/empty frames, missing footage/audio vibe, weak contrast, wrong palette). "
        "Return strict JSON: {\"timing\":N,\"typography\":N,\"motion\":N,\"color\":N,\"overall\":N,\"diffs\":[{\"t\":N,\"issue\":\"...\",\"fix\":\"...\"}]}.\n"
        f"Objective metrics: avgSimilarity={avg_sim}/10, deadFrames={dead_times}, pairs={json.dumps(pairs)}"
    )
    return {
        "sheetPng": str(sheet_path),
        "avgSimilarity": avg_sim,
        "deadFrames": dead_times,
        "pairs": pairs,
        "criticPrompt": critic_prompt,
    }
