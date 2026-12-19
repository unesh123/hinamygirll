"""Critic for reels: fix what can be fixed before rendering, measure the rest after.

No model is involved. Before the render it repairs the spec (scenes too short to
read, unreadable colours, every cut the same). After the render it samples the
MP4 and reports blank frames and stretches with no motion. The score is 100
minus the penalties, so it can be compared run to run.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .spec import ReelSpec

READ_WPS = 3.4        # words a viewer reads per second as they animate in
MIN_SCENE = 1.2
HOOK_MAX_WORDS = 9
DEAD_SECONDS = 1.5
TRANSITIONS = ("whip", "zoom", "glitch", "wipe", "fade")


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


def _words(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


def _scene_words(scene) -> int:
    parts = [scene.text, scene.subtitle, scene.label, scene.leftText, scene.rightText, *scene.items]
    return sum(_words(p or "") for p in parts)


def _luminance(hex_colour: str) -> float:
    rgb = [int(hex_colour.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def prepare(spec: ReelSpec, *, voiced: bool = False) -> tuple[ReelSpec, Review]:
    """Repair the spec before rendering; report what could not be repaired."""
    review = Review()
    spec = spec.model_copy(deep=True)

    for i, scene in enumerate(spec.scenes):
        need = max(MIN_SCENE, round(_scene_words(scene) / READ_WPS + 0.6, 1))
        if scene.type == "stat":
            need = max(need, 2.4)
        if scene.line is None and scene.duration < need:
            review.fixes.append(f"Scene {i + 1}: {scene.duration}s was too short to read; now {need}s.")
            scene.duration = need

    transitions = [s.transition for s in spec.scenes[1:]]
    if len(transitions) >= 2 and len(set(transitions)) == 1:
        for i, scene in enumerate(spec.scenes[1:], start=1):
            scene.transition = TRANSITIONS[(i - 1) % len(TRANSITIONS)]
        review.fixes.append("Every cut was the same; transitions now vary.")

    theme = spec.resolved_theme()
    if contrast(theme["text"], theme["bg"][0]) < 4.5:
        review.add("contrast", 10, "Text and background colours are hard to read together.")
    if contrast(theme["accent"], theme["bg"][0]) < 3:
        better = "#ffffff" if _luminance(theme["bg"][0]) < 0.4 else "#111111"
        spec.accent = better
        review.fixes.append(f"Accent colour was unreadable on the background; now {better}.")

    first = spec.scenes[0]
    if _words(first.text) > HOOK_MAX_WORDS:
        review.add("hook", 8, f"The opening line has {_words(first.text)} words; a hook lands best under {HOOK_MAX_WORDS}.")
    if not voiced and spec.duration > 60:
        review.add("length", 5, f"{spec.duration}s is long for a reel; 15-35 s keeps people watching.")
    for i, scene in enumerate(spec.scenes):
        if scene.type == "bullets" and len(scene.items) > 4:
            review.add("crowded", 4, f"Scene {i + 1} has {len(scene.items)} points; 3-4 read better.")
        if scene.type == "image" and not (scene.image or "").startswith("https://"):
            review.add("image", 10, f"Scene {i + 1} needs an https image URL.")
    return spec, review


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
