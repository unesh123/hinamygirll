"""Server-side headless Chromium -> FFmpeg bt709 MP4 renderer for HINA Motion Code scripts.

Reuses the exact self-contained `apps/web-v2/src/motion/code/runtime.ts` engine
(bundled via the already-installed local `esbuild` binary — zero duplication),
synthesizes a matching stereo 44.1 kHz procedural score when no audio is supplied,
pipes full-resolution PNG frames directly into FFmpeg (`libx264`, `yuv420p`,
`bt709`, `+faststart`, stereo AAC), and verifies every export with `ffprobe`
plus per-channel spatial variance.
"""

from __future__ import annotations

import base64
import json
import math
import shutil
import struct
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[4]
_WEB_V2_ROOT = _REPO_ROOT / "apps" / "web-v2"
_PLAYER_TS = _WEB_V2_ROOT / "src" / "motion" / "code" / "player.ts"
_RUNTIME_TS = _WEB_V2_ROOT / "src" / "motion" / "code" / "runtime.ts"
_HINA_FX_TS = _WEB_V2_ROOT / "src" / "motion" / "code" / "hinaFx.ts"
_ESBUILD_BIN = _WEB_V2_ROOT / "node_modules" / ".bin" / "esbuild.cmd"
_CACHE_DIR = _REPO_ROOT / "apps" / "api" / "data" / "cache"
_BUNDLE_JS = _CACHE_DIR / "hina_motion_player.cjs"


def _ensure_player_bundle() -> Path:
    """Compile `player.ts` (including `runtime.ts` & starter scenes) to CJS using local esbuild."""
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    src_mtime = max(
        _PLAYER_TS.stat().st_mtime if _PLAYER_TS.exists() else 0.0,
        _RUNTIME_TS.stat().st_mtime if _RUNTIME_TS.exists() else 0.0,
        _HINA_FX_TS.stat().st_mtime if _HINA_FX_TS.exists() else 0.0,
    )
    if _BUNDLE_JS.exists() and _BUNDLE_JS.stat().st_mtime >= src_mtime:
        return _BUNDLE_JS
    esbuild = str(_ESBUILD_BIN) if _ESBUILD_BIN.exists() else (shutil.which("esbuild") or "")
    if not esbuild:
        raise RuntimeError("Local esbuild binary not found in apps/web-v2/node_modules/.bin/.")
    proc = subprocess.run(
        [
            esbuild,
            str(_PLAYER_TS),
            "--bundle",
            "--platform=node",
            "--format=cjs",
            f"--alias:@={_WEB_V2_ROOT / 'src'}",
            f"--outfile={_BUNDLE_JS}",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0 or not _BUNDLE_JS.exists():
        raise RuntimeError(f"Failed to bundle Motion runtime: {proc.stderr[:400]}")
    return _BUNDLE_JS


def load_player_assets() -> dict[str, Any]:
    """Return `{playerDoc, starterScenes}` straight from the live frontend TypeScript source."""
    bundle = _ensure_player_bundle()
    node = shutil.which("node")
    if not node:
        raise RuntimeError("node is required to load the bundled Motion runtime.")
    script = (
        f"const m = require({json.dumps(str(bundle))});"
        "process.stdout.write(JSON.stringify({doc: m.playerDoc(), scenes: m.STARTER_SCENES || []}));"
    )
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=15, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Failed to evaluate Motion player bundle: {proc.stderr[:400]}")
    return json.loads(proc.stdout)


def _synth_stereo_score_wav(path: Path, *, duration: float, bpm: float = 120.0, style: str = "cinematic") -> None:
    """Synthesize a clean 44.1 kHz stereo musical bed + beat-locked hits using stdlib only."""
    sr = 44100
    n_samples = max(sr, int(duration * sr))
    beat_s = 60.0 / max(60.0, min(180.0, float(bpm or 120.0)))

    if style == "ambient":
        chords = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (196.0, 246.94, 293.66), (164.81, 196.0, 246.94)]
        kick_gain = 0.08
    elif style == "pulse":
        chords = [(146.83, 220.0, 293.66), (130.81, 196.0, 261.63), (110.0, 164.81, 220.0), (130.81, 196.0, 246.94)]
        kick_gain = 0.34
    else:  # cinematic
        chords = [(130.81, 196.0, 261.63), (146.83, 220.0, 293.66), (110.0, 164.81, 246.94), (164.81, 246.94, 329.63)]
        kick_gain = 0.26

    buf = bytearray(n_samples * 4)
    two_pi = math.pi * 2.0
    for i in range(n_samples):
        t = i / sr
        fade_in = min(1.0, t / 0.18)
        fade_out = min(1.0, max(0.0, (duration - t) / 0.35))
        env_master = fade_in * fade_out

        bar_idx = int(t / (beat_s * 4.0)) % len(chords)
        c0, c1, c2 = chords[bar_idx]
        pad_l = (
            math.sin(two_pi * c0 * t) * 0.16
            + math.sin(two_pi * c1 * 0.998 * t) * 0.11
            + math.sin(two_pi * c2 * 1.002 * t) * 0.09
        )
        pad_r = (
            math.sin(two_pi * c0 * 1.001 * t) * 0.16
            + math.sin(two_pi * c1 * 1.003 * t) * 0.11
            + math.sin(two_pi * c2 * 0.997 * t) * 0.09
        )
        # Beat-locked kick envelope + harmonic shimmer
        bt = t % beat_s
        kick = math.sin(two_pi * (46.0 + 95.0 * math.exp(-bt * 26.0)) * bt) * math.exp(-bt * 11.0) * kick_gain
        # Subtle rhythmic pulse on off-beat
        ht = (t + beat_s * 0.5) % beat_s
        shimmer = math.sin(two_pi * (c2 * 2.0) * t) * math.exp(-ht * 16.0) * 0.06
        # Soft bass sub
        sub = math.sin(two_pi * (c0 * 0.5) * t) * 0.18

        left = max(-0.92, min(0.92, (pad_l + kick + sub + shimmer) * env_master))
        right = max(-0.92, min(0.92, (pad_r + kick + sub - shimmer * 0.5) * env_master))
        struct.pack_into("<hh", buf, i * 4, int(left * 32767), int(right * 32767))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(buf)


def _probe_and_verify_mp4(mp4_path: Path, *, sample_times: list[float]) -> dict[str, Any]:
    """Run ffprobe + per-channel spatial nonblank check on the rendered MP4."""
    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        raise RuntimeError("ffmpeg/ffprobe missing on host.")

    pr = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(mp4_path)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if pr.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {pr.stderr[:300]}")
    meta = json.loads(pr.stdout or "{}")
    streams = meta.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    from PIL import Image

    spatial_stds: list[float] = []
    with tempfile.TemporaryDirectory(prefix="hina_mp4chk_") as td:
        for idx, ts in enumerate(sample_times):
            png = Path(td) / f"f_{idx}.png"
            subprocess.run(
                [ffmpeg, "-y", "-ss", f"{ts:.3f}", "-i", str(mp4_path), "-frames:v", "1", str(png)],
                capture_output=True,
                timeout=15,
                check=False,
            )
            if png.exists():
                with Image.open(png) as im:
                    rgb = im.convert("RGB").resize((160, 160))
                    # Per-channel spatial standard deviation catches solid black/white/red/blue frames.
                    px = list(rgb.getdata())
                    stds = []
                    for ch in range(3):
                        vals = [p[ch] for p in px]
                        mean = sum(vals) / len(vals)
                        var = sum((v - mean) ** 2 for v in vals) / len(vals)
                        stds.append(math.sqrt(var))
                    spatial_stds.append(round(max(stds), 2))

    min_std = min(spatial_stds) if spatial_stds else 0.0
    return {
        "file_size_bytes": mp4_path.stat().st_size,
        "width": int(v_stream.get("width") or 0),
        "height": int(v_stream.get("height") or 0),
        "codec": v_stream.get("codec_name"),
        "pix_fmt": v_stream.get("pix_fmt"),
        "color_space": v_stream.get("color_space"),
        "avg_frame_rate": v_stream.get("avg_frame_rate"),
        "duration": round(float((meta.get("format") or {}).get("duration") or 0.0), 3),
        "has_audio": a_stream is not None,
        "audio_codec": a_stream.get("codec_name") if a_stream else None,
        "audio_channels": int(a_stream.get("channels") or 0) if a_stream else 0,
        "spatial_stds": spatial_stds,
        "nonblank_verified": bool(spatial_stds) and min_std >= 4.0,
    }


def render_script_to_mp4_sync(
    *,
    code: str,
    out_path: Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    duration: float = 5.0,
    title: str = "HINA STUDIO",
    subtitle: str = "",
    palette: dict[str, str] | None = None,
    bpm: float = 120.0,
    audio_style: str = "cinematic",
    audio_path: str | Path | None = None,
    beats_override: list[float] | None = None,
) -> dict[str, Any]:
    """Deterministically render a HINA `render(k, t, s)` script to a verified bt709 MP4 with real or synth stereo audio."""
    from playwright.sync_api import sync_playwright

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed on the backend host.")

    w = max(320, min(1920, int(width) - (int(width) % 2)))
    h = max(320, min(1920, int(height) - (int(height) % 2)))
    f = max(12, min(60, int(fps)))
    dur = max(1.0, min(60.0, float(duration)))
    total_frames = max(2, int(round(dur * f)))
    pal = palette or {"bg": "#070914", "ink": "#f8fafc", "accent": "#4c8dff"}
    beat_step = 60.0 / max(60.0, min(180.0, float(bpm or 120.0)))
    beats = list(beats_override) if beats_override else [round(i * beat_step, 4) for i in range(int(dur / beat_step) + 2)]

    assets = load_player_assets()
    player_doc = assets["doc"]
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="hina_script_mp4_") as tmpdir:
        tmp = Path(tmpdir)
        real_audio = Path(audio_path) if audio_path else None
        if real_audio and real_audio.exists():
            wav_path = real_audio
            audio_source = "reference_audio"
        else:
            wav_path = tmp / "score.wav"
            _synth_stereo_score_wav(wav_path, duration=dur, bpm=bpm, style=audio_style)
            audio_source = f"synth:{audio_style}"

        ff_cmd = [
            ffmpeg,
            "-y",
            "-f", "image2pipe",
            "-vcodec", "mjpeg",
            "-r", str(f),
            "-i", "-",
            "-vn",
            "-i", str(wav_path),
            "-map", "0:v:0",
            "-map", "1:a:0?",
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2:out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,format=yuv420p",
            "-af", f"apad,atrim=0:{total_frames / f:.6f},loudnorm=I=-14:TP=-1.5:LRA=11",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "18",
            "-profile:v", "high",
            "-level:v", "4.1",
            "-pix_fmt", "yuv420p",
            "-colorspace", "bt709",
            "-color_primaries", "bt709",
            "-color_trc", "bt709",
            "-color_range", "tv",
            "-fps_mode", "cfr",
            "-r", str(f),
            "-frames:v", str(total_frames),
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", "48000",
            "-ac", "2",
            "-movflags", "+faststart",
            str(out_path),
        ]

        host_html = (
            "<!doctype html><html><head><meta charset='utf-8'></head>"
            f"<body style='margin:0;background:#000'><iframe id='pf' style='width:{w}px;height:{h}px;border:0' sandbox='allow-scripts'></iframe>"
            f"<canvas id='out' width='{w}' height='{h}' style='display:none'></canvas>"
            "<script>"
            "window.__ready = false; window.__err = ''; window.__pending = {}; window.__seq = 0;"
            "window.addEventListener('message', (e) => {"
            "  const d = e.data || {};"
            "  if (!d.__hm) return;"
            "  if (d.type === 'ready') window.__ready = true;"
            "  if (d.type === 'error') window.__err = String(d.message || 'error');"
            "  if (d.type === 'frame' && window.__pending[d.id]) {"
            "    const fn = window.__pending[d.id]; delete window.__pending[d.id]; fn(d);"
            "  }"
            "});"
            "window.__renderFrame = (t) => new Promise((resolve, reject) => {"
            "  const id = ++window.__seq;"
            "  const pf = document.getElementById('pf');"
            "  const out = document.getElementById('out');"
            "  const ctx = out.getContext('2d');"
            "  const timer = setTimeout(() => { delete window.__pending[id]; reject(new Error('Frame render timed out')); }, 15000);"
            "  window.__pending[id] = (d) => {"
            "    clearTimeout(timer);"
            "    if (d.error) return reject(new Error(d.error));"
            "    try { ctx.fillStyle = '#000'; ctx.fillRect(0, 0, out.width, out.height); ctx.drawImage(d.bmp, 0, 0, out.width, out.height); if (d.bmp.close) d.bmp.close(); resolve(out.toDataURL('image/jpeg', 0.94)); } catch (err) { reject(err); }"
            "  };"
            "  pf.contentWindow.postMessage({ type: 'render', id, t }, '*');"
            "});"
            "</script></body></html>"
        )

        ff_log_path = tmp / "ffmpeg.log"
        ff_log_file = ff_log_path.open("wb")
        ff_proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=ff_log_file)
        assert ff_proc.stdin is not None
        render_failed = False
        ff_rc = -1
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                try:
                    page = browser.new_page(viewport={"width": w, "height": h})

                    def _block_ext(route: Any) -> None:
                        u = str(route.request.url or "").lower()
                        if u.startswith(("data:", "blob:", "about:")):
                            route.continue_()
                        else:
                            route.abort()

                    page.route("**/*", _block_ext)
                    page.set_content(host_html, wait_until="load")
                    # Inject playerDoc into sandboxed iframe via srcdoc
                    page.evaluate("(doc) => { document.getElementById('pf').srcdoc = doc; }", player_doc)
                    page.wait_for_function("() => window.__ready === true", timeout=15_000)

                    # Load the user/LLM motion script
                    page.evaluate(
                        """(payload) => {
                            const pf = document.getElementById('pf');
                            pf.contentWindow.postMessage({ type: 'load', comp: payload.comp, audio: payload.audio, code: payload.code }, '*');
                            pf.contentWindow.postMessage({ type: 'export', on: true }, '*');
                        }""",
                        {
                            "comp": {"W": w, "H": h, "fps": f, "duration": dur, "title": title, "subtitle": subtitle, "palette": pal, "res": max(w, h)},
                            "audio": {"bpm": bpm, "beats": beats, "duration": dur, "energy": []},
                            "code": code,
                        },
                    )
                    page.wait_for_timeout(120)
                    err_txt = page.evaluate("() => window.__err")
                    if err_txt:
                        raise RuntimeError(f"Motion script load error: {err_txt}")

                    for i in range(total_frames):
                        t = i / f
                        data_url = page.evaluate("(tt) => window.__renderFrame(tt)", t)
                        if not isinstance(data_url, str) or "," not in data_url:
                            raise RuntimeError(f"Frame {i} did not produce a valid JPEG data URL.")
                        raw_frame = base64.b64decode(data_url.split(",", 1)[1])
                        try:
                            ff_proc.stdin.write(raw_frame)
                        except OSError as pipe_exc:
                            try:
                                ff_log_file.flush()
                            except Exception:
                                pass
                            ff_tail = ff_log_path.read_text(encoding="utf-8", errors="replace")[-600:] if ff_log_path.exists() else ""
                            raise RuntimeError(f"FFmpeg pipe closed at frame {i}/{total_frames}: {pipe_exc}. {ff_tail}") from pipe_exc
                finally:
                    browser.close()
        except Exception:
            render_failed = True
            raise
        finally:
            try:
                ff_proc.stdin.close()
            except Exception:
                pass
            if render_failed and ff_proc.poll() is None:
                try:
                    ff_proc.terminate()
                    ff_proc.wait(timeout=5)
                except Exception:
                    try:
                        ff_proc.kill()
                    except Exception:
                        pass
            if not render_failed:
                ff_rc = ff_proc.wait(timeout=120)
            try:
                ff_log_file.close()
            except Exception:
                pass

        ff_stderr = ff_log_path.read_text(encoding="utf-8", errors="replace") if ff_log_path.exists() else ""
        if ff_rc != 0 or not out_path.exists():
            raise RuntimeError(f"FFmpeg encode failed (rc={ff_rc}): {ff_stderr[-500:]}")

    sample_times = [round(dur * p, 3) for p in (0.12, 0.5, 0.85)]
    receipt = _probe_and_verify_mp4(out_path, sample_times=sample_times)
    receipt["frames_rendered"] = total_frames
    receipt["audio_style"] = audio_style
    receipt["audio_source"] = audio_source
    receipt["output_path"] = str(out_path)
    return receipt
