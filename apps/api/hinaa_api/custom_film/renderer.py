"""Deterministic Playwright/Chromium HTML+SVG+Canvas/Three.js -> bt709 H.264 MP4 renderer.

Contract for any custom film HTML:
  - Must expose `window.__renderFrame(tSec, durationSec)` which draws the exact scene state
    for timestamp `tSec` synchronously (so rendering is 100% deterministic at any FPS).
  - If the page only uses CSS/GSAP/rAF without `__renderFrame`, the renderer still steps
    time safely, while preferring `__renderFrame`.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np


def _ffprobe_json(path: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe") or "ffprobe"
    proc = subprocess.run(
        [
            ffprobe,
            "-v", "error",
            "-show_entries",
            "format=duration,size,bit_rate:stream=index,codec_type,codec_name,width,height,r_frame_rate,color_space,sample_rate,channels",
            "-of", "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout).strip()}
    try:
        return {"ok": True, **json.loads(proc.stdout)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _is_blank_png(png_bytes: bytes) -> bool:
    """Quick check whether a captured frame is nearly uniform solid color."""
    try:
        import cv2

        arr = cv2.imdecode(np.frombuffer(png_bytes, np.uint8), cv2.IMREAD_COLOR)
        if arr is None:
            return True
        return float(arr.std()) < 2.5
    except Exception:
        return False


def render_html_film_to_mp4(
    html_content: str,
    output_mp4: str | Path,
    *,
    width: int = 540,
    height: int = 960,
    fps: int = 30,
    duration_sec: float = 12.0,
    audio_path: str | Path | None = None,
    crf: int = 16,
) -> dict[str, Any]:
    """Render a self-contained HTML/CSS/SVG/Canvas/Three.js short film to a `bt709` MP4."""
    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-untyped]
    except Exception as exc:
        return {"ok": False, "error": f"Playwright unavailable: {exc}"}

    out = Path(output_mp4)
    out.parent.mkdir(parents=True, exist_ok=True)
    total_frames = max(1, int(round(duration_sec * fps)))
    js_errors: list[str] = []
    blank_frames = 0
    sampled_checks = 0

    with tempfile.TemporaryDirectory(prefix="hina_film_") as tmp:
        tmp_dir = Path(tmp)
        html_path = tmp_dir / "film.html"
        html_path.write_text(html_content, encoding="utf-8")
        silent_mp4 = tmp_dir / "silent.mp4" if audio_path else out

        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
        proc = subprocess.Popen(
            [
                ffmpeg,
                "-v", "error",
                "-y",
                "-f", "image2pipe",
                "-vcodec", "png",
                "-r", str(fps),
                "-i", "-",
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", str(crf),
                "-pix_fmt", "yuv420p",
                "-colorspace", "bt709",
                "-color_primaries", "bt709",
                "-color_trc", "bt709",
                "-color_range", "tv",
                "-movflags", "+faststart",
                str(silent_mp4),
            ],
            stdin=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert proc.stdin is not None

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,
                    args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl"],
                )
                page = browser.new_page(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1,
                )
                page.on("pageerror", lambda e: js_errors.append(str(e)))
                page.on(
                    "console",
                    lambda msg: js_errors.append(msg.text) if msg.type == "error" else None,
                )
                page.goto(html_path.as_uri(), wait_until="load", timeout=30_000)
                try:
                    page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
                except Exception:
                    pass
                has_render_fn = bool(page.evaluate("() => typeof window.__renderFrame === 'function'"))

                check_step = max(1, total_frames // 8)
                for f in range(total_frames):
                    t = f / float(fps)
                    if has_render_fn:
                        page.evaluate(
                            "([t, d]) => { window.__renderFrame(t, d); }",
                            [t, float(duration_sec)],
                        )
                    else:
                        page.wait_for_timeout(int(1000 / max(1, fps)))
                    png_bytes = page.screenshot(type="png")
                    if f % check_step == 0:
                        sampled_checks += 1
                        if _is_blank_png(png_bytes):
                            blank_frames += 1
                    proc.stdin.write(png_bytes)

                browser.close()
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass

        stderr_out = (proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else "").strip()
        rc = proc.wait()
        if rc != 0 or not silent_mp4.exists() or silent_mp4.stat().st_size == 0:
            return {
                "ok": False,
                "error": f"ffmpeg encode failed (rc={rc}): {stderr_out}",
                "js_errors": js_errors[:10],
            }

        # Mux audio if supplied
        audio_attached = False
        if audio_path and Path(audio_path).exists():
            aud = Path(audio_path)
            mux_cmd = [
                ffmpeg,
                "-v", "error",
                "-y",
                "-i", str(silent_mp4),
                "-i", str(aud),
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-c:v", "copy",
                "-c:a", "aac",
                "-b:a", "192k",
                "-shortest",
                "-movflags", "+faststart",
                str(out),
            ]
            mp = subprocess.run(mux_cmd, capture_output=True, text=True, check=False)
            if mp.returncode == 0 and out.exists() and out.stat().st_size > 0:
                audio_attached = True
            else:
                shutil.copy2(silent_mp4, out)
        else:
            if silent_mp4 != out:
                shutil.copy2(silent_mp4, out)

    probe = _ffprobe_json(out)
    sha256 = hashlib.sha256(out.read_bytes()).hexdigest() if out.exists() else None
    all_blank = sampled_checks > 0 and blank_frames == sampled_checks
    ok = bool(out.exists() and probe.get("ok") and not all_blank and not js_errors)

    return {
        "ok": ok,
        "output_path": str(out),
        "width": width,
        "height": height,
        "fps": fps,
        "duration_sec": duration_sec,
        "frames": total_frames,
        "has_render_fn": has_render_fn,
        "audio_attached": audio_attached,
        "blank_samples": blank_frames,
        "sampled_checks": sampled_checks,
        "js_errors": js_errors[:10],
        "size_bytes": out.stat().st_size if out.exists() else 0,
        "sha256": sha256,
        "ffprobe": probe,
    }
