"""Render any HTML/CSS/SVG/GSAP/canvas composition to an MP4, frame by frame.

create_motion_video could only fill three fixed layouts, and html_anime_generate
wrote a page that never became a video. This renderer takes whatever animation
the model writes and records it deterministically: before each frame it seeks
every animation on the page to the exact frame time, then screenshots and pipes
the frame into ffmpeg. Wall-clock speed never affects the result, so a slow
machine renders the same video as a fast one.

Seeking covers, with no work from the composition:
- CSS @keyframes animations and transitions, and element.animate() (Web Animations API)
- GSAP (the global timeline is paused and set to t)
- requestAnimationFrame loops, performance.now() and Date.now() (virtual clock)
A composition that draws by hand defines window.hinaSeek = (t) => {...}; it is
awaited every frame with t in seconds. setTimeout/setInterval are NOT virtual.

With a soundtrack, window.hinaTimeline (lines with start/end and word times,
sound-effect cues) exists before the composition's scripts run, so scenes can
be timed to the voice, and a caption layer is drawn on top from the same times.

The page may load fonts, images and libraries over https, but never local files
or private network addresses, so a prompt cannot paint the owner's files or
internal services into a video.
"""

from __future__ import annotations

import re

import base64
import ipaddress
import json
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

ASPECTS = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}
MAX_FRAMES = 3600  # 2 minutes at 30 fps, keeps one render inside the 600 s tool limit
MAX_HTML_CHARS = 400_000

SEEK_SCRIPT = r"""
(() => {
  let T = 0;
  const rafCallbacks = new Map();
  let rafId = 0;
  window.requestAnimationFrame = (cb) => { rafId += 1; rafCallbacks.set(rafId, cb); return rafId; };
  window.cancelAnimationFrame = (id) => { rafCallbacks.delete(id); };
  const origin = Date.now();
  performance.now = () => T * 1000;
  Date.now = () => origin + T * 1000;
  window.__hinaErrors = [];
  window.addEventListener('error', (e) => window.__hinaErrors.push(String(e.message || e)));
  window.__hinaSeek = async (t) => {
    T = t;
    for (const a of document.getAnimations()) {
      try { a.pause(); a.currentTime = t * 1000; } catch (e) {}
    }
    if (window.gsap && window.gsap.globalTimeline) {
      try { window.gsap.globalTimeline.pause(); window.gsap.globalTimeline.time(t, false); } catch (e) {}
    }
    if (typeof window.hinaSeek === 'function') {
      try { await window.hinaSeek(t); } catch (e) { window.__hinaErrors.push('hinaSeek: ' + e); }
    }
    const callbacks = [...rafCallbacks.values()];
    rafCallbacks.clear();
    for (const cb of callbacks) { try { cb(T * 1000); } catch (e) { window.__hinaErrors.push('rAF: ' + e); } }
    if (typeof window.__hinaCaptionTick === 'function') {
      try { window.__hinaCaptionTick(t); } catch (e) { window.__hinaErrors.push('captions: ' + e); }
    }
  };
})();
"""


class RenderError(RuntimeError):
    pass


@dataclass
class HtmlVideoSpec:
    html: str
    duration: float
    fps: int = 30
    aspect: str = "16:9"
    draft: bool = False
    audio_path: Optional[str] = None
    warnings: list[str] = field(default_factory=list)
    timeline: Optional[dict] = None
    overlay_html: Optional[str] = None

    def validate(self) -> None:
        if not self.html or not self.html.strip():
            raise RenderError("The composition HTML is empty.")
        if len(self.html) > MAX_HTML_CHARS:
            raise RenderError(f"The composition is over {MAX_HTML_CHARS} characters.")
        if self.aspect not in ASPECTS:
            raise RenderError("aspect must be one of " + ", ".join(ASPECTS))
        if self.fps not in (24, 25, 30, 60):
            raise RenderError("fps must be 24, 25, 30 or 60.")
        if not 0.5 <= self.duration <= 180:
            raise RenderError("duration must be between 0.5 and 180 seconds.")
        if round(self.duration * self.fps) > MAX_FRAMES:
            raise RenderError(f"{round(self.duration * self.fps)} frames is over the {MAX_FRAMES}-frame limit; lower fps or duration.")

    @property
    def size(self) -> tuple[int, int]:
        return ASPECTS[self.aspect]

    @property
    def out_size(self) -> tuple[int, int]:
        w, h = self.size
        if not self.draft:
            return w, h
        # Draft: two thirds of the size, even dimensions for yuv420p.
        return (w * 2 // 3) // 2 * 2, (h * 2 // 3) // 2 * 2


def wrap_html(html: str, width: int, height: int, overlay: str = "") -> str:
    """Accept a full document or a fragment; pin the stage to the frame size.

    `overlay` (the caption layer) goes last in the body so it paints on top.
    """
    if overlay:
        # Search the original string: lower() can change length (e.g. U+0130), which
        # would shift the index and splice the overlay into the middle of a tag.
        ends = list(re.finditer(r"</body\s*>", html, re.IGNORECASE))
        at = ends[-1].start() if ends else -1
        html = html[:at] + overlay + html[at:] if at >= 0 else html + overlay
    stage_css = (
        f"<style>html,body{{margin:0;padding:0;width:{width}px;height:{height}px;"
        "overflow:hidden;background:#000}</style>"
    )
    if re.search(r"<html", html, re.IGNORECASE):
        head = re.search(r"""<head\b(?:[^>"']|"[^"]*"|'[^']*')*>""", html, re.IGNORECASE)  # on the original: lower() can change length
        if head:
            return html[:head.end()] + stage_css + html[head.end():]
        return stage_css + html
    return f"<!doctype html><html><head><meta charset='utf-8'>{stage_css}</head><body>{html}</body></html>"


_PRIVATE_NAMES = {"localhost", "localhost.localdomain", "0.0.0.0", "metadata.google.internal"}


def request_allowed(url: str, page_url: str) -> bool:
    """Only the page itself, inline data and public http(s) may load."""
    if url == page_url or url.startswith(("data:", "blob:", "about:")):
        return True
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower().strip("[]")
    if not host or host in _PRIVATE_NAMES or host.endswith((".local", ".internal", ".localhost")):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified)


def _ffmpeg() -> str:
    from .registry import creative_registry

    exe, _ = creative_registry.find_ffmpeg()
    if not exe:
        raise RenderError("ffmpeg is not installed, so Hina cannot encode video on this machine.")
    return exe


def _frame_is_blank(jpeg: bytes) -> bool:
    try:
        from io import BytesIO

        from PIL import Image

        image = Image.open(BytesIO(jpeg)).convert("L").resize((64, 36))
        low, high = image.getextrema()
        return high - low < 6
    except Exception:
        return False


def render_html_video(spec: HtmlVideoSpec, out_path: Path, *, poster_path: Optional[Path] = None,
                      progress: Optional[Callable[[float, str], None]] = None,
                      cancel=None) -> dict:
    from playwright.sync_api import sync_playwright

    spec.validate()
    report = progress or (lambda pct, msg: None)
    width, height = spec.size
    out_w, out_h = spec.out_size
    total = round(spec.duration * spec.fps)
    started = time.monotonic()

    cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(spec.fps),
           "-c:v", "mjpeg", "-i", "-"]
    if spec.audio_path:
        cmd += ["-i", spec.audio_path]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    cmd += ["-map", "0:v", "-map", "1:a", "-c:v", "libx264",
            "-preset", "ultrafast" if spec.draft else "veryfast", "-crf", "23" if spec.draft else "19",
            "-threads", "0",
            "-vf", f"scale={out_w}:{out_h}:flags=lanczos,scale=out_range=tv,format=yuv420p",
            "-pix_fmt", "yuv420p", "-r", str(spec.fps), "-c:a", "aac", "-b:a", "192k",
            "-t", f"{spec.duration:.3f}", "-shortest", "-movflags", "+faststart", str(out_path)]

    errors: list[str] = []
    blank_at: list[float] = []
    checks = {0, total // 2, max(total - 1, 0)}
    # --disable-dev-shm-usage: containers ship a tiny /dev/shm and Chromium's
    # renderer crashes on big frames without it.
    launch_args = ["--disable-gpu", "--disable-dev-shm-usage", "--font-render-hinting=none",
                   "--hide-scrollbars", "--force-color-profile=srgb"]
    executable = os.environ.get("HINAA_RENDER_CHROMIUM_PATH") or None

    with tempfile.TemporaryDirectory(prefix="hina_htmlvid_") as tmp:
        page_file = Path(tmp) / "index.html"
        page_file.write_text(wrap_html(spec.html, width, height, spec.overlay_html or ""), encoding="utf-8")
        page_url = page_file.as_uri()
        log_path = Path(tmp) / "ffmpeg.log"
        with open(log_path, "wb") as err_file:
            ff = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_file)
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(args=launch_args, executable_path=executable)
                    try:
                        def open_page():
                            page = browser.new_page(viewport={"width": width, "height": height})
                            page.add_init_script(SEEK_SCRIPT)
                            if spec.timeline is not None:
                                page.add_init_script("window.hinaTimeline = " + json.dumps(spec.timeline) + ";")
                            page.on("pageerror", lambda exc: errors.append(str(exc)[:300]))
                            page.route("**/*", lambda route: route.continue_()
                                       if request_allowed(route.request.url, page_url) else route.abort())
                            page.goto(page_url, wait_until="load", timeout=45000)
                            page.evaluate("() => document.fonts ? document.fonts.ready.then(() => true) : true")
                            return page, page.context.new_cdp_session(page)

                        report(2.0, "Loading composition")
                        page, cdp = open_page()
                        clip = {"x": 0, "y": 0, "width": width, "height": height, "scale": 1}
                        restarts = 0
                        n = 0
                        while n < total:
                            if cancel is not None and cancel.is_set():
                                raise RenderError("Render cancelled.")
                            t = n / spec.fps
                            try:
                                page.evaluate("t => window.__hinaSeek(t)", t)
                                shot = cdp.send("Page.captureScreenshot", {
                                    "format": "jpeg", "quality": 85 if spec.draft else 94,
                                    "clip": clip, "optimizeForSpeed": True,
                                })
                            except Exception as exc:
                                # Seeking is deterministic, so a crashed page can be
                                # reopened and resume at the same frame.
                                if restarts >= 3 or not any(k in str(exc) for k in ("crashed", "closed", "Unable to capture")):
                                    raise RenderError(f"The browser failed at frame {n + 1}/{total}: {exc}") from exc
                                restarts += 1
                                spec.warnings.append(f"Browser restarted at frame {n + 1} ({restarts}/3).")
                                try:
                                    page.close()
                                except Exception:
                                    pass
                                page, cdp = open_page()
                                continue
                            frame = base64.b64decode(shot["data"])
                            if n in checks:
                                if _frame_is_blank(frame):
                                    blank_at.append(round(t, 2))
                                if poster_path is not None and n == total // 2:
                                    poster_path.write_bytes(frame)
                            try:
                                ff.stdin.write(frame)
                            except BrokenPipeError as exc:
                                code = ff.wait(timeout=10)
                                detail = log_path.read_text(errors="ignore")[-400:].strip() or "no error output"
                                raise RenderError(f"ffmpeg stopped early at frame {n + 1}/{total} (exit {code}): {detail}") from exc
                            if n % 10 == 0:
                                report(5.0 + 88.0 * n / max(total, 1), f"Frame {n + 1}/{total}")
                            n += 1
                        errors.extend(page.evaluate("() => window.__hinaErrors || []"))
                    finally:
                        browser.close()
                ff.stdin.close()
                report(95.0, "Encoding")
                if ff.wait(timeout=300) != 0:
                    raise RenderError("ffmpeg failed: " + log_path.read_text(errors="ignore")[-400:])
            except BaseException:
                if ff.poll() is None:
                    ff.kill()
                    ff.wait()
                out_path.unlink(missing_ok=True)
                raise

    warnings = list(spec.warnings)
    if blank_at:
        warnings.append(f"Frames at {blank_at}s are a single flat colour; check the composition is visible then.")
    if errors:
        warnings.append("JavaScript errors: " + " | ".join(dict.fromkeys(errors))[:800])
    report(100.0, "Done")
    return {
        "path": str(out_path), "duration": spec.duration, "fps": spec.fps, "frames": total,
        "width": out_w, "height": out_h, "warnings": warnings,
        "renderSeconds": round(time.monotonic() - started, 1),
    }
