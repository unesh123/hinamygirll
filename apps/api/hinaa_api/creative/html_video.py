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

Long renders are split across several browsers (HINAA_RENDER_WORKERS, default
half the CPU cores, at most 4). Each records a contiguous run of frames into its
own video segment; the segments are joined without re-encoding and the
soundtrack is muxed once. A page that steps a requestAnimationFrame loop with no
window.hinaSeek is pre-rolled from frame 0, so stateful animations still match.
"""

from __future__ import annotations

import re

import base64
import ipaddress
import json
import os
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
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
  window.requestAnimationFrame = (cb) => { window.__hinaRafUsed = true; rafId += 1; rafCallbacks.set(rafId, cb); return rafId; };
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


LAUNCH_ARGS = ["--disable-gpu", "--disable-dev-shm-usage", "--font-render-hinting=none",
               "--hide-scrollbars", "--force-color-profile=srgb"]
MIN_PARALLEL_FRAMES = 90
MIN_FRAMES_PER_WORKER = 12


def render_workers(total: int) -> int:
    """How many browsers record at once: HINAA_RENDER_WORKERS, else half the cores (max 4)."""
    raw = os.environ.get("HINAA_RENDER_WORKERS", "").strip()
    if raw:
        try:
            wanted = max(1, min(int(raw), 8))
        except ValueError:
            wanted = 1
    else:
        if total < MIN_PARALLEL_FRAMES:
            return 1
        wanted = min(4, (os.cpu_count() or 1) // 2)
    return max(1, min(wanted, total // MIN_FRAMES_PER_WORKER))


def split_frames(total: int, workers: int) -> list[tuple[int, int]]:
    """Contiguous [start, stop) runs covering every frame once."""
    base, extra = divmod(total, workers)
    out, at = [], 0
    for i in range(workers):
        size = base + (1 if i < extra else 0)
        out.append((at, at + size))
        at += size
    return [r for r in out if r[1] > r[0]]


def _video_args(spec: HtmlVideoSpec, threads: str) -> list[str]:
    out_w, out_h = spec.out_size
    return ["-c:v", "libx264", "-preset", "ultrafast" if spec.draft else "veryfast",
            "-crf", "23" if spec.draft else "19", "-threads", threads,
            "-vf", f"scale={out_w}:{out_h}:flags=lanczos,scale=out_range=tv,format=yuv420p",
            "-pix_fmt", "yuv420p", "-r", str(spec.fps)]


def _audio_input(spec: HtmlVideoSpec) -> list[str]:
    return ["-i", spec.audio_path] if spec.audio_path else ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]


class _Recorder:
    """One browser recording frames [start, stop) into `write`, restarting on a crash."""

    def __init__(self, spec: HtmlVideoSpec, page_url: str, errors: list[str]):
        self.spec, self.page_url, self.errors = spec, page_url, errors

    def run(self, start: int, stop: int, write: Callable[[int, bytes], None], should_stop: Callable[[], bool]) -> None:
        from playwright.sync_api import sync_playwright

        spec = self.spec
        width, height = spec.size
        clip = {"x": 0, "y": 0, "width": width, "height": height, "scale": 1}
        executable = os.environ.get("HINAA_RENDER_CHROMIUM_PATH") or None
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=LAUNCH_ARGS, executable_path=executable)
            try:
                page, cdp = self._open(browser, start)
                restarts, n = 0, start
                while n < stop:
                    if should_stop():
                        raise RenderError("Render cancelled.")
                    t = n / spec.fps
                    try:
                        page.evaluate("t => window.__hinaSeek(t)", t)
                        shot = cdp.send("Page.captureScreenshot", {
                            "format": "jpeg", "quality": 85 if spec.draft else 94,
                            "clip": clip, "optimizeForSpeed": True,
                        })
                    except Exception as exc:
                        # Seeking is deterministic, so a crashed page can be reopened
                        # and resume at the same frame.
                        if restarts >= 3 or not any(k in str(exc) for k in ("crashed", "closed", "Unable to capture")):
                            raise RenderError(f"The browser failed at frame {n + 1}: {exc}") from exc
                        restarts += 1
                        spec.warnings.append(f"Browser restarted at frame {n + 1} ({restarts}/3).")
                        try:
                            page.close()
                        except Exception:
                            pass
                        page, cdp = self._open(browser, n)
                        continue
                    write(n, base64.b64decode(shot["data"]))
                    n += 1
                self.errors.extend(page.evaluate("() => window.__hinaErrors || []"))
            finally:
                browser.close()

    def _open(self, browser, first_frame: int):
        spec = self.spec
        width, height = spec.size
        page = browser.new_page(viewport={"width": width, "height": height})
        page.add_init_script(SEEK_SCRIPT)
        if spec.timeline is not None:
            page.add_init_script("window.hinaTimeline = " + json.dumps(spec.timeline) + ";")
        page.on("pageerror", lambda exc: self.errors.append(str(exc)[:300]))
        page.route("**/*", lambda route: route.continue_()
                   if request_allowed(route.request.url, self.page_url) else route.abort())
        page.goto(self.page_url, wait_until="load", timeout=45000)
        page.evaluate("() => document.fonts ? document.fonts.ready.then(() => true) : true")
        if first_frame > 0 and page.evaluate("() => !!window.__hinaRafUsed && typeof window.hinaSeek !== 'function'"):
            # A hand-stepped rAF loop may carry state from frame to frame: walk it there.
            page.evaluate("async ([n, fps]) => { for (let i = 0; i < n; i++) await window.__hinaSeek(i / fps); }",
                          [first_frame, spec.fps])
        return page, page.context.new_cdp_session(page)


def render_html_video(spec: HtmlVideoSpec, out_path: Path, *, poster_path: Optional[Path] = None,
                      progress: Optional[Callable[[float, str], None]] = None,
                      cancel=None, workers: Optional[int] = None) -> dict:
    spec.validate()
    report = progress or (lambda pct, msg: None)
    width, height = spec.size
    out_w, out_h = spec.out_size
    total = round(spec.duration * spec.fps)
    workers = max(1, min(workers, total)) if workers else render_workers(total)
    started = time.monotonic()

    errors: list[str] = []
    blank_at: list[float] = []
    checks = {0, total // 2, max(total - 1, 0)}
    lock = threading.Lock()
    done = [0]
    halt = threading.Event()

    def should_stop() -> bool:
        return halt.is_set() or (cancel is not None and cancel.is_set())

    def inspect(n: int, frame: bytes) -> None:
        if n in checks:
            if _frame_is_blank(frame):
                with lock:
                    blank_at.append(round(n / spec.fps, 2))
            if poster_path is not None and n == total // 2:
                poster_path.write_bytes(frame)
        with lock:
            done[0] += 1
            count = done[0]
        if count % 10 == 0:
            report(5.0 + 88.0 * count / max(total, 1), f"Frame {count}/{total}")

    with tempfile.TemporaryDirectory(prefix="hina_htmlvid_") as tmp_name:
        tmp = Path(tmp_name)
        page_file = tmp / "index.html"
        page_file.write_text(wrap_html(spec.html, width, height, spec.overlay_html or ""), encoding="utf-8")
        recorder = _Recorder(spec, page_file.as_uri(), errors)
        report(2.0, "Loading composition")
        try:
            if workers == 1:
                _render_single(spec, out_path, tmp, total, recorder, inspect, should_stop)
            else:
                _render_parallel(spec, out_path, tmp, total, workers, recorder, inspect, should_stop, halt)
        except BaseException:
            out_path.unlink(missing_ok=True)
            raise

    warnings = list(spec.warnings)
    if blank_at:
        warnings.append(f"Frames at {sorted(blank_at)}s are a single flat colour; check the composition is visible then.")
    if errors:
        warnings.append("JavaScript errors: " + " | ".join(dict.fromkeys(errors))[:800])
    report(100.0, "Done")
    return {
        "path": str(out_path), "duration": spec.duration, "fps": spec.fps, "frames": total,
        "width": out_w, "height": out_h, "warnings": warnings, "workers": workers,
        "renderSeconds": round(time.monotonic() - started, 1),
    }


class _Encoder:
    """An ffmpeg process fed JPEG frames on stdin."""

    def __init__(self, cmd: list[str], log_path: Path):
        self.log_path = log_path
        self._log = open(log_path, "wb")
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self._log)

    def write(self, n: int, frame: bytes) -> None:
        try:
            self.proc.stdin.write(frame)
        except BrokenPipeError as exc:
            code = self.proc.wait(timeout=10)
            raise RenderError(f"ffmpeg stopped early at frame {n + 1} (exit {code}): {self.detail()}") from exc

    def detail(self) -> str:
        return self.log_path.read_text(errors="ignore")[-400:].strip() or "no error output"

    def finish(self) -> None:
        self.proc.stdin.close()
        code = self.proc.wait(timeout=300)
        self._log.close()
        if code != 0:
            raise RenderError("ffmpeg failed: " + self.detail())

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        self._log.close()


def _render_single(spec, out_path, tmp, total, recorder, inspect, should_stop) -> None:
    cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(spec.fps),
           "-c:v", "mjpeg", "-i", "-", *_audio_input(spec), "-map", "0:v", "-map", "1:a",
           *_video_args(spec, "0"), "-c:a", "aac", "-b:a", "192k",
           "-t", f"{spec.duration:.3f}", "-shortest", "-movflags", "+faststart", str(out_path)]
    enc = _Encoder(cmd, tmp / "ffmpeg.log")
    try:
        def write(n: int, frame: bytes) -> None:
            inspect(n, frame)
            enc.write(n, frame)

        recorder.run(0, total, write, should_stop)
        enc.finish()
    except BaseException:
        enc.kill()
        raise


def _render_parallel(spec, out_path, tmp, total, workers, recorder, inspect, should_stop, halt) -> None:
    runs = split_frames(total, workers)
    threads = str(max(1, (os.cpu_count() or 1) // len(runs)))
    segments = [tmp / f"seg_{i:02d}.mp4" for i in range(len(runs))]
    encoders: list[_Encoder] = []
    try:
        for i, seg in enumerate(segments):
            encoders.append(_Encoder([_ffmpeg(), "-y", "-loglevel", "error", "-f", "image2pipe",
                                      "-framerate", str(spec.fps), "-c:v", "mjpeg", "-i", "-",
                                      *_video_args(spec, threads), "-an", str(seg)], tmp / f"ffmpeg_{i:02d}.log"))

        def work(i: int) -> None:
            enc = encoders[i]

            def write(n: int, frame: bytes) -> None:
                inspect(n, frame)
                enc.write(n, frame)

            try:
                recorder.run(*runs[i], write, should_stop)
                enc.finish()
            except BaseException:
                halt.set()  # one failed run stops the others
                raise

        with ThreadPoolExecutor(max_workers=len(runs)) as pool:
            futures = [pool.submit(work, i) for i in range(len(runs))]
            failures = [f.exception() for f in futures if f.exception() is not None]
        if failures:
            first = next((e for e in failures if "cancelled" not in str(e)), failures[0])
            raise first
    except BaseException:
        for enc in encoders:
            enc.kill()
        raise

    listing = tmp / "segments.txt"
    listing.write_text("".join(f"file '{seg.as_posix()}'\n" for seg in segments), encoding="utf-8")
    proc = subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                           *_audio_input(spec), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                           "-c:a", "aac", "-b:a", "192k", "-t", f"{spec.duration:.3f}", "-shortest",
                           "-movflags", "+faststart", str(out_path)],
                          capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise RenderError("Joining the video segments failed: " + proc.stderr.strip()[-400:])


# ---------------------------------------------------------------- instant preview
# The same composition, played live in the browser against its own soundtrack
# before any MP4 exists. The page keeps the real clock for the player and hands
# the composition the same virtual clock the renderer uses, so what plays here
# is what the render will record.
_PREVIEW_HEAD = (
    "<script>window.__hinaRealRaf = window.requestAnimationFrame.bind(window);"
    "window.__hinaRealNow = performance.now.bind(performance);</script>"
)
_PREVIEW_PLAYER = r"""
<div id="hina-preview-bar" style="position:fixed;left:0;right:0;bottom:0;height:96px;z-index:2147483647;
display:flex;align-items:center;gap:24px;padding:0 32px;background:linear-gradient(transparent,rgba(0,0,0,.78));
font:600 32px system-ui,sans-serif;color:#fff">
<button id="hina-play" aria-label="Play" style="width:72px;height:72px;border-radius:50%;border:0;background:#fff;
color:#111;font-size:30px;cursor:pointer">&#9654;</button>
<input id="hina-seek" type="range" min="0" step="0.01" style="flex:1;height:12px;accent-color:#f472b6">
<span id="hina-time" style="min-width:190px;text-align:right">0:00</span>
<span style="font-size:22px;opacity:.75">LIVE PREVIEW</span></div>
<script>(() => {
  const D = __DURATION__, W = __WIDTH__, H = __HEIGHT__, SRC = __AUDIO__;
  const bar = document.getElementById('hina-preview-bar'), btn = document.getElementById('hina-play');
  const range = document.getElementById('hina-seek'), label = document.getElementById('hina-time');
  range.max = D;
  const fit = () => { document.documentElement.style.zoom = Math.min(innerWidth / W, innerHeight / H); };
  addEventListener('resize', fit); fit();
  const audio = SRC ? new Audio(SRC) : null;
  const fmt = (x) => Math.floor(x / 60) + ':' + String(Math.floor(x % 60)).padStart(2, '0');
  let playing = false, t = 0, started = 0;
  async function show(x) {
    t = Math.max(0, Math.min(D, x));
    try { await window.__hinaSeek(t); } catch (e) {}
    range.value = t; label.textContent = fmt(t) + ' / ' + fmt(D);
  }
  // The real clock leads; the soundtrack follows it, so a blocked or muted audio
  // element can never freeze the picture.
  function now() { return (window.__hinaRealNow() - started) / 1000; }
  function tick() {
    if (!playing) return;
    const x = now();
    if (x >= D) { playing = false; btn.innerHTML = '&#8635;'; audio && audio.pause(); show(D); return; }
    if (audio && !audio.paused && Math.abs(audio.currentTime - x) > 0.25) audio.currentTime = x;
    show(x).then(() => window.__hinaRealRaf(tick));
  }
  btn.onclick = () => {
    if (playing) { playing = false; audio && audio.pause(); btn.innerHTML = '&#9654;'; return; }
    if (t >= D - 0.05) t = 0;
    playing = true; btn.innerHTML = '&#10074;&#10074;';
    started = window.__hinaRealNow() - t * 1000;
    if (audio) { audio.currentTime = t; audio.play().catch(() => {}); }
    tick();
  };
  range.oninput = () => {
    const x = +range.value;
    if (audio) audio.currentTime = x;
    started = window.__hinaRealNow() - x * 1000;
    if (!playing) show(x);
  };
  let idle = 0;
  addEventListener('pointermove', () => { bar.style.opacity = 1; clearTimeout(idle); idle = setTimeout(() => { if (playing) bar.style.opacity = 0; }, 2200); });
  window.__hinaPreview = { play: () => btn.click(), get time() { return t; }, get playing() { return playing; } };
  if (document.readyState === 'complete') show(0); else addEventListener('load', () => show(0));
})();</script>
"""


def preview_page(spec: HtmlVideoSpec, audio_data_uri: Optional[str] = None) -> str:
    """A self-contained page that plays the composition live with its soundtrack."""
    spec.validate()
    width, height = spec.size
    player = (_PREVIEW_PLAYER.replace("__DURATION__", json.dumps(round(spec.duration, 3)))
              .replace("__WIDTH__", str(width)).replace("__HEIGHT__", str(height))
              .replace("__AUDIO__", json.dumps(audio_data_uri)))
    page = wrap_html(spec.html, width, height, (spec.overlay_html or "") + player)
    head_scripts = _PREVIEW_HEAD + "<script>" + SEEK_SCRIPT + "</script>"
    if spec.timeline is not None:
        head_scripts += "<script>window.hinaTimeline = " + json.dumps(spec.timeline).replace("<", "\\u003c") + ";</script>"
    head = re.search(r"""<head\b(?:[^>"']|"[^"]*"|'[^']*')*>""", page, re.IGNORECASE)
    at = head.end() if head else 0
    return page[:at] + head_scripts + page[at:]
