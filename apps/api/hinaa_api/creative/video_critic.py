"""Quality checks for make_video: repair the plan before rendering, measure the file after.

No model is involved. Before the render it gives on-screen text time to be read
and fixes colours that cannot be read on their background. After the render it
samples the MP4 for blank frames and stretches where nothing moves. The score is
100 minus the penalties, so runs can be compared.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .scenes import VideoPlan, theme_for

READ_WPS = 3.4        # words a viewer reads per second as they animate in
MIN_SCENE = 1.2
HOOK_MAX_WORDS = 14
CROWDED_ITEMS = 6
DEAD_SECONDS = 1.5


@dataclass
class Review:
    score: int = 100
    issues: list[dict] = field(default_factory=list)
    fixes: list[str] = field(default_factory=list)

    def add(self, code: str, penalty: int, message: str) -> None:
        self.issues.append({"code": code, "penalty": penalty, "message": message})
        self.score = max(0, self.score - penalty)

    def as_dict(self) -> dict:
        return {"score": self.score, "issues": self.issues, "fixesApplied": self.fixes}


def _words(text) -> int:
    return len(re.findall(r"\S+", str(text or "")))


def _item_text(item) -> str:
    return str(item.get("label") or item.get("text") or "") if isinstance(item, dict) else str(item)


def scene_words(scene) -> int:
    """Words on screen in a scene (the voiceover is timed by the voice, not counted here)."""
    parts = [scene.title, scene.subtitle, scene.text, scene.label, scene.author, scene.cta]
    parts += [_item_text(i) for i in scene.items]
    for side in (scene.left, scene.right):
        if isinstance(side, dict):
            parts.append(side.get("title"))
            parts += [_item_text(i) for i in side.get("items") or []]
    return sum(_words(p) for p in parts)


def _luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def prepare(plan: VideoPlan) -> tuple[VideoPlan, Review]:
    """Repair the plan before rendering; report what cannot be repaired."""
    review = Review()
    plan = plan.model_copy(deep=True)

    for i, scene in enumerate(plan.scenes):
        if scene.say:
            continue  # voiced scenes last as long as the line
        need = max(MIN_SCENE, round(scene_words(scene) / READ_WPS + 0.6, 1))
        if scene.type == "stat":
            need = max(need, 2.4)
        if scene.seconds < need:
            review.fixes.append(f"Scene {i + 1}: {scene.seconds}s was too short to read; now {need}s.")
            scene.seconds = need

    theme = theme_for(plan)
    colours = dict(plan.colors or {})
    dark_bg = _luminance(theme["bg1"]) < 0.4
    if contrast(theme["fg"], theme["bg1"]) < 4.5:
        if "fg" in colours:
            colours["fg"] = "#ffffff" if dark_bg else "#111111"
            review.fixes.append(f"Text colour was hard to read on the background; now {colours['fg']}.")
        else:
            review.add("contrast", 10, "Text and background colours are hard to read together.")
    if contrast(theme["a"], theme["bg1"]) < 3 and "a" in colours:
        colours["a"] = "#ffffff" if dark_bg else "#111111"
        review.fixes.append(f"Accent colour was unreadable on the background; now {colours['a']}.")
    if colours != dict(plan.colors or {}):
        plan.colors = colours

    first = plan.scenes[0]
    hook = _words(first.say or first.title or first.text)
    if hook > HOOK_MAX_WORDS:
        review.add("hook", 8, f"The opening line has {hook} words; a hook lands best under {HOOK_MAX_WORDS}.")
    for i, scene in enumerate(plan.scenes):
        if scene.type in ("list", "icons", "steps") and len(scene.items) > CROWDED_ITEMS:
            review.add("crowded", 4, f"Scene {i + 1} has {len(scene.items)} items; 3-5 read better.")
        if scene.type in ("list", "icons", "steps", "chart") and not scene.items:
            review.add("empty", 10, f"Scene {i + 1} ({scene.type}) has no items, so it shows only a title.")
    return plan, review


def _gray_frames(video: Path, ffmpeg: str, fps: float = 4.0, size=(64, 36)) -> list[bytes]:
    w, h = size
    proc = subprocess.run([ffmpeg, "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale={w}:{h},format=gray",
                           "-f", "rawvideo", "-"], capture_output=True, timeout=180)
    if proc.returncode != 0:
        return []
    raw, step = proc.stdout, w * h
    return [raw[i:i + step] for i in range(0, len(raw) - step + 1, step)]


def inspect_video(video: Path, ffmpeg: str, review: Review, fps: float = 4.0) -> Review:
    """Blank frames and dead (motionless) stretches, measured on the real file."""
    frames = _gray_frames(video, ffmpeg, fps)
    if not frames:
        review.add("unchecked", 0, "The finished video could not be sampled.")
        return review
    blank = [round(i / fps, 2) for i, f in enumerate(frames) if max(f) - min(f) < 8]
    if blank:
        review.add("blank", min(20, 4 * len(blank)), f"Flat single-colour frames at {blank[:6]}s.")
    run, worst, at = 0, 0, 0.0
    for i in range(1, len(frames)):
        a, b = frames[i - 1], frames[i]
        diff = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
        run = run + 1 if diff < 0.6 else 0
        if run > worst:
            worst, at = run, (i - run) / fps
    if worst / fps >= DEAD_SECONDS:
        review.add("static", 8, f"Nothing moves for {worst / fps:.1f}s from {at:.1f}s.")
    return review
