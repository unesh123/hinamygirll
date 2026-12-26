"""Vertical 1080x1920 @ 30fps compositor matching the Radha-Krishna handoff layout.

Layout spec:
  - Canvas: 1080x1920 black background
  - Inner picture window: 1080x1350 starting at y=285
  - Slow zoom alternating in (1.0 -> 1.07) and out (1.07 -> 1.0) per shot
  - Floating pink petals drifting down deterministically
  - Optional white ring flash + impact flash, screen shake, neon pink heart
  - Devanagari/English captions in Mukta-Bold.ttf (82px, thick #1a0f1f outline,
    speaker colors: r=#ff9be0, k=#ffd83d, s/other=#ffffff), 1-3 words popping as spoken
  - Optional white title above picture ONLY when explicitly requested
"""

from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

CANVAS_W = 1080
CANVAS_H = 1920
PIC_Y = 285
PIC_W = 1080
PIC_H = 1350

DEFAULT_FONT_PATH = Path(__file__).resolve().parent / "assets" / "Mukta-Bold.ttf"

SPEAKER_COLORS: dict[str, tuple[int, int, int, int]] = {
    "r": (255, 155, 224, 255),  # #ff9be0 Radha pink
    "k": (255, 216, 61, 255),   # #ffd83d Krishna yellow
    "s": (255, 255, 255, 255),  # #ffffff Singer / narrator white
}


def group_caption_words(words: list[list[Any] | tuple[Any, ...]]) -> list[list[list[Any]]]:
    """Group words into 1-3 word bursts by speaker, gap <0.4s, max 19 chars (from `build.mjs`)."""
    groups: list[list[list[Any]]] = []
    for raw in words:
        if len(raw) >= 5 and raw[4]:
            continue
        w = [str(raw[0]), float(raw[1]), float(raw[2]), str(raw[3])]
        g = groups[-1] if groups else None
        last = g[-1] if g else None
        joined_len = len(" ".join(x[0] for x in g) + " " + w[0]) if g else 0
        if (
            g is not None
            and last is not None
            and last[3] == w[3]
            and len(g) < 3
            and (w[1] - last[2]) < 0.4
            and not last[0].endswith(("।", "?", ",", "."))
            and joined_len <= 19
        ):
            g.append(w)
        else:
            groups.append([w])

    i = 1
    while i < len(groups):
        g = groups[i]
        q = groups[i - 1]
        if (
            len(g) == 1
            and q[0][3] == g[0][3]
            and (g[0][1] - q[-1][2]) < 0.4
            and not q[-1][0].endswith(("।", "?", ",", "."))
        ):
            if len(q) == 2 and len(" ".join(x[0] for x in q + g)) <= 20:
                q.append(g[0])
                groups.pop(i)
                continue
            elif len(q) >= 2:
                g.insert(0, q.pop())
        i += 1
    return groups


def _make_petal_sprites(seed: int = 23, count: int = 14, dur: float = 20.0) -> list[dict[str, Any]]:
    state = seed
    def rnd() -> float:
        nonlocal state
        state = (state * 16807) % 2147483647
        return state / 2147483647.0

    petals = []
    for _ in range(count):
        x = rnd() * 1060.0
        sz = 14.0 + rnd() * 24.0
        sp = 5.0 + rnd() * 4.0
        dx = -160.0 + rnd() * 320.0
        phase = rnd() * sp
        petals.append({"x": x, "sz": sz, "h": max(8.0, sz * 0.62), "sp": sp, "dx": dx, "phase": phase})
    return petals


def _draw_petals(canvas_bgr: np.ndarray, petals: list[dict[str, Any]], t: float) -> None:
    overlay = canvas_bgr.copy()
    for p in petals:
        pr = ((t + p["phase"]) % p["sp"]) / p["sp"]
        cx = int(p["x"] + p["dx"] * pr)
        cy = int(PIC_Y - 40 + 1460.0 * pr)
        if cy < PIC_Y - 30 or cy > PIC_Y + PIC_H + 30:
            continue
        ang = pr * 360.0
        axes = (max(4, int(p["sz"] * 0.55)), max(3, int(p["h"] * 0.5)))
        cv2.ellipse(overlay, (cx, cy), axes, ang, 0, 360, (196, 159, 255), -1, cv2.LINE_AA)
    cv2.addWeighted(overlay, 0.55, canvas_bgr, 0.45, 0, canvas_bgr)


def _draw_ring_flash(pic_bgr: np.ndarray, t: float, ring_times: list[float]) -> None:
    for rt in ring_times:
        dt = t - (rt - 0.08)
        if 0.0 <= dt <= 0.6:
            p = dt / 0.6
            ease = 1.0 - (1.0 - p) ** 2
            radius = int(100 + 820 * ease)
            alpha = max(0.0, 1.0 - p)
            ring = pic_bgr.copy()
            cv2.circle(ring, (PIC_W // 2, 600), radius, (255, 255, 255), max(4, int(18 * (1.0 - p * 0.4))), cv2.LINE_AA)
            cv2.addWeighted(ring, alpha * 0.85, pic_bgr, 1.0 - alpha * 0.85, 0, pic_bgr)
        wf = t - rt
        if 0.0 <= wf <= 0.35:
            wa = 0.75 * (1.0 - wf / 0.35)
            pic_bgr[:] = (pic_bgr.astype(np.float32) * (1.0 - wa) + 255.0 * wa).clip(0, 255).astype(np.uint8)


def _draw_neon_heart(pic_bgr: np.ndarray, t: float, heart_start: float | None) -> None:
    if heart_start is None or t < heart_start:
        return
    progress = min(1.0, (t - heart_start) / 0.9)
    # Parametric heart path sampled cleanly inside left=140, top=150, w=800, h=736
    pts = []
    steps = max(4, int(120 * progress))
    for i in range(steps + 1):
        u = (i / 120.0) * 2.0 * math.pi
        hx = 16.0 * (math.sin(u) ** 3)
        hy = -(13.0 * math.cos(u) - 5.0 * math.cos(2 * u) - 2.0 * math.cos(3 * u) - math.cos(4 * u))
        px = int(540 + hx * 20.5)
        py = int(515 + hy * 20.5)
        pts.append([px, py])
    arr = np.array(pts, dtype=np.int32).reshape((-1, 1, 2))
    glow = pic_bgr.copy()
    cv2.polylines(glow, [arr], False, (214, 43, 255), 22, cv2.LINE_AA)
    cv2.addWeighted(glow, 0.35, pic_bgr, 0.65, 0, pic_bgr)
    cv2.polylines(pic_bgr, [arr], False, (228, 90, 255), 10, cv2.LINE_AA)


def _load_font(font_path: Path | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    fp = font_path or DEFAULT_FONT_PATH
    if fp.exists():
        return ImageFont.truetype(str(fp), size=size)
    return ImageFont.load_default()


def _render_caption_overlay(
    pic_bgr: np.ndarray,
    active_group: list[list[Any]],
    t: float,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> np.ndarray:
    visible = [w for w in active_group if t >= w[1]]
    if not visible:
        return pic_bgr
    text_str = " ".join(w[0] for w in visible)
    color = SPEAKER_COLORS.get(visible[0][3], (255, 255, 255, 255))
    img = Image.fromarray(cv2.cvtColor(pic_bgr, cv2.COLOR_BGR2RGB)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), text_str, font=font, stroke_width=10)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = (PIC_W - tw) // 2
    ty = 1060 - th // 2

    # Pop scale on newest word
    dt = max(0.0, t - visible[-1][1])
    if dt < 0.12:
        # Subtle upward pop bounce
        ty -= int((1.0 - dt / 0.12) * 14)

    draw.text(
        (tx, ty),
        text_str,
        font=font,
        fill=color,
        stroke_width=10,
        stroke_fill=(26, 15, 31, 255),  # #1a0f1f thick outline
    )
    return cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2BGR)


def _apply_zoom(frame: np.ndarray, scale: float) -> np.ndarray:
    if abs(scale - 1.0) < 1e-4:
        return frame
    nw = int(round(PIC_W * scale))
    nh = int(round(PIC_H * scale))
    big = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
    x0 = (nw - PIC_W) // 2
    y0 = int(round((nh - PIC_H) * 0.45))
    return big[y0 : y0 + PIC_H, x0 : x0 + PIC_W]


def compose_vertical_reel(
    shots: list[dict[str, Any]],
    words: list[list[Any] | tuple[Any, ...]],
    duration_sec: float,
    out_video_only_mp4: str | Path,
    *,
    fps: int = 30,
    title: str | None = None,
    ring_times: list[float] | None = None,
    shake_times: list[float] | None = None,
    heart_time: float | None = None,
    petals_enabled: bool = True,
    font_path: Path | None = None,
) -> dict[str, Any]:
    """Composite `shots` (each with `video_path`, `start`, `end`) into 1080x1920 @ 30fps MP4."""
    out = Path(out_video_only_mp4)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not shots:
        raise ValueError("compose_vertical_reel requires at least one shot.")

    groups = group_caption_words(words)
    group_spans: list[tuple[float, float, list[list[Any]]]] = []
    for i, g in enumerate(groups):
        s = g[0][1]
        nx = groups[i + 1][0][1] if i + 1 < len(groups) else duration_sec
        e = min(nx, g[-1][2] + 0.45)
        group_spans.append((s, e, g))

    font = _load_font(font_path, size=82)
    title_font = _load_font(font_path, size=74) if title else None
    petals = _make_petal_sprites(seed=23, count=14, dur=duration_sec) if petals_enabled else []
    rings = ring_times or []
    shakes = shake_times or []

    # Try Chromium HarfBuzz shaping first for razor-sharp Devanagari conjuncts (fallback: PIL)
    chromium_overlays: dict[tuple[int, int], np.ndarray] = {}
    caption_engine = "pil-fallback"
    top_bar = np.zeros((PIC_Y, CANVAS_W, 3), dtype=np.uint8)
    try:
        from .chromium_captions import composite_bgra_strip, render_caption_overlays_chromium

        c_res = render_caption_overlays_chromium(groups, title=title, font_path=font_path)
        if c_res.get("ok"):
            chromium_overlays = c_res.get("overlays", {})
            caption_engine = "chromium-harfbuzz"
            if title and c_res.get("title_bar") is not None:
                top_bar = c_res["title_bar"]
    except Exception:
        chromium_overlays = {}

    # Open VideoCapture readers lazily per shot
    caps = [cv2.VideoCapture(str(s["video_path"])) for s in shots]
    total_frames = max(1, int(round(duration_sec * fps)))

    # Fallback PIL white title strip above picture (only if Chromium did not render it)
    if title and title_font is not None and caption_engine != "chromium-harfbuzz":
        bar_img = Image.fromarray(top_bar).convert("RGBA")
        bd = ImageDraw.Draw(bar_img)
        tb = bd.textbbox((0, 0), title, font=title_font)
        bx = (CANVAS_W - (tb[2] - tb[0])) // 2
        by = (PIC_Y - (tb[3] - tb[1])) // 2
        bd.text((bx, by), title, font=title_font, fill=(255, 255, 255, 255))
        top_bar = cv2.cvtColor(np.array(bar_img.convert("RGB")), cv2.COLOR_RGB2BGR)

    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    proc = subprocess.Popen(
        [
            ffmpeg,
            "-v", "error",
            "-y",
            "-f", "rawvideo",
            "-pix_fmt", "bgr24",
            "-s", f"{CANVAS_W}x{CANVAS_H}",
            "-r", str(fps),
            "-i", "-",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "16",
            "-pix_fmt", "yuv420p",
            "-colorspace", "bt709",
            "-color_primaries", "bt709",
            "-color_trc", "bt709",
            "-color_range", "tv",
            str(out),
        ],
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None
    last_good = np.zeros((PIC_H, PIC_W, 3), dtype=np.uint8)
    active_idx = 0
    shot_frames_read = [0] * len(shots)

    try:
        for f in range(total_frames):
            t = f / float(fps)
            while active_idx + 1 < len(shots) and t >= float(shots[active_idx]["end"]):
                active_idx += 1
            sh = shots[active_idx]
            cap = caps[active_idx]
            ok, raw = cap.read()
            if ok and raw is not None:
                if raw.shape[1] != PIC_W or raw.shape[0] != PIC_H:
                    raw = cv2.resize(raw, (PIC_W, PIC_H), interpolation=cv2.INTER_LANCZOS4)
                last_good = raw
                shot_frames_read[active_idx] += 1
            pic = last_good.copy()

            # Alternating slow zoom (in on even shots, out on odd shots)
            sdur = max(0.05, float(sh["end"]) - float(sh["start"]))
            p = max(0.0, min(1.0, (t - float(sh["start"])) / sdur))
            scale = (1.0 + 0.07 * p) if (active_idx % 2 == 0) else (1.07 - 0.07 * p)
            if shakes:
                scale *= 1.035
            pic = _apply_zoom(pic, scale)

            # Impact ring flash + neon heart
            if rings:
                _draw_ring_flash(pic, t, rings)
            if heart_time is not None:
                _draw_neon_heart(pic, t, heart_time)

            # Devanagari / English captions (Chromium HarfBuzz preferred, PIL fallback)
            for gi, (gs, ge, gw) in enumerate(group_spans):
                if gs <= t < ge:
                    vis_count = sum(1 for w in gw if t >= w[1])
                    if vis_count > 0:
                        strip = chromium_overlays.get((gi, vis_count))
                        if strip is not None:
                            dt = max(0.0, t - gw[vis_count - 1][1])
                            pop_offset = int((1.0 - dt / 0.12) * 14) if dt < 0.12 else 0
                            pic = composite_bgra_strip(pic, strip, top_y=995 - pop_offset)
                        else:
                            pic = _render_caption_overlay(pic, gw, t, font)
                    break

            # Assemble 1080x1920 vertical frame (black bars top & bottom, pic at y=285)
            canvas = np.zeros((CANVAS_H, CANVAS_W, 3), dtype=np.uint8)
            canvas[0:PIC_Y, :] = top_bar

            ox, oy = 0, 0
            for st in shakes:
                q = int(round((t - st) * fps))
                if 0 <= q < 7:
                    ox = (-1 if q % 2 else 1) * (16 - q * 2)
                    oy = (q % 3 - 1) * (10 - q)
                    break
            if ox or oy:
                M = np.float32([[1, 0, ox], [0, 1, oy]])
                pic = cv2.warpAffine(pic, M, (PIC_W, PIC_H), borderMode=cv2.BORDER_REPLICATE)

            canvas[PIC_Y : PIC_Y + PIC_H, :] = pic
            if petals:
                _draw_petals(canvas, petals, t)

            proc.stdin.write(canvas.tobytes())
    finally:
        proc.stdin.close()
        for cap in caps:
            cap.release()

    stderr_out = (proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else "").strip()
    rc = proc.wait()
    if rc != 0 or not out.exists():
        raise RuntimeError(f"ffmpeg vertical compose failed (rc={rc}): {stderr_out}")

    return {
        "ok": True,
        "output_path": str(out),
        "width": CANVAS_W,
        "height": CANVAS_H,
        "pic_y": PIC_Y,
        "pic_height": PIC_H,
        "fps": fps,
        "total_frames": total_frames,
        "caption_groups": len(groups),
        "caption_engine": caption_engine,
        "shot_frames_read": shot_frames_read,
    }
