"""ReelSpec: a short, typed description of a reel that compiles to a motion-kit page.

The model fills in scenes (about 1 KB) instead of writing a whole HTML animation
(about 20 KB). Layout, timing, transitions, text fitting and frame-exact motion
belong to the kit, so a small model cannot push text off screen or forget the
seek contract, and the reply is roughly ten times fewer output tokens.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..html_video import ASPECTS

SceneType = Literal["title", "kinetic", "bullets", "stat", "quote", "split", "image", "outro"]
Transition = Literal["cut", "whip", "zoom", "fade", "wipe", "glitch"]
Effect = Literal["pop", "rise", "type", "slide"]

THEMES: dict[str, dict] = {
    "neon": {"bg": ["#07060f", "#3b1d8f", "#0e7490"], "text": "#f5f3ff", "accent": "#22d3ee",
             "fontHead": "'Space Grotesk'", "fontBody": "'Inter'", "grain": 0.10, "particles": True},
    "sunset": {"bg": ["#1a0b12", "#9d174d", "#ea580c"], "text": "#fff7ed", "accent": "#fbbf24",
               "fontHead": "'Poppins'", "fontBody": "'Inter'", "grain": 0.08, "particles": True},
    "clean": {"bg": ["#f8fafc", "#dbeafe", "#fce7f3"], "text": "#0f172a", "accent": "#2563eb",
              "fontHead": "'Inter'", "fontBody": "'Inter'", "grain": 0.0, "particles": False},
    "mono": {"bg": ["#0a0a0a", "#262626", "#171717"], "text": "#fafafa", "accent": "#facc15",
             "fontHead": "'Bebas Neue'", "fontBody": "'Inter'", "grain": 0.12, "particles": False},
    "nepal": {"bg": ["#0b1026", "#1e3a8a", "#b91c1c"], "text": "#ffffff", "accent": "#f43f5e",
              "fontHead": "'Poppins'", "fontBody": "'Inter'", "grain": 0.08, "particles": True},
}
FONT_FAMILIES = {
    "'Space Grotesk'": "Space+Grotesk:wght@500;700",
    "'Inter'": "Inter:wght@400;600;800",
    "'Poppins'": "Poppins:wght@600;800",
    "'Bebas Neue'": "Bebas+Neue",
}
DEVANAGARI_FONT = "Noto+Sans+Devanagari:wght@500;800"


class Scene(BaseModel):
    model_config = {"extra": "ignore"}
    type: SceneType = "kinetic"
    text: str = Field(default="", max_length=240)
    duration: float = Field(default=3.0, ge=0.6, le=30)
    line: Optional[int] = Field(default=None, ge=0, description="Start when this voiceover line starts")
    transition: Transition = "whip"
    effect: Optional[Effect] = None
    emphasis: list[str] = Field(default_factory=list, max_length=6)
    kicker: Optional[str] = Field(default=None, max_length=40)
    subtitle: Optional[str] = Field(default=None, max_length=120)
    items: list[str] = Field(default_factory=list, max_length=6)
    value: Optional[float] = None
    prefix: Optional[str] = Field(default=None, max_length=4)
    suffix: Optional[str] = Field(default=None, max_length=6)
    label: Optional[str] = Field(default=None, max_length=80)
    ring: Optional[float] = Field(default=None, ge=0, le=100)
    author: Optional[str] = Field(default=None, max_length=60)
    left: Optional[str] = Field(default=None, max_length=40)
    right: Optional[str] = Field(default=None, max_length=40)
    leftText: Optional[str] = Field(default=None, max_length=120)
    rightText: Optional[str] = Field(default=None, max_length=120)
    image: Optional[str] = Field(default=None, max_length=600, description="https image URL")
    align: Optional[Literal["left", "center"]] = None


class ReelSpec(BaseModel):
    model_config = {"extra": "ignore"}
    title: str = Field(default="Reel", max_length=120)
    aspect: Literal["16:9", "9:16", "1:1", "4:5"] = "9:16"
    fps: Literal[24, 25, 30, 60] = 30
    theme: str = "neon"
    accent: Optional[str] = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    progressBar: bool = True
    scenes: list[Scene] = Field(..., min_length=1, max_length=14)

    @property
    def duration(self) -> float:
        return round(sum(s.duration for s in self.scenes), 2)

    def resolved_theme(self) -> dict:
        theme = dict(THEMES.get(self.theme, THEMES["neon"]))
        if self.accent:
            theme["accent"] = self.accent
        return theme


@lru_cache(maxsize=1)
def _kit() -> str:
    return (Path(__file__).with_name("motion_kit.js")).read_text(encoding="utf-8")


def _has_devanagari(spec: ReelSpec) -> bool:
    blob = json.dumps(spec.model_dump(), ensure_ascii=False)
    return any("\u0900" <= ch <= "\u097f" for ch in blob)


def compile_reel(spec: ReelSpec) -> str:
    """One self-contained page: fonts, the spec as data, and the motion kit."""
    width, height = ASPECTS[spec.aspect]
    theme = spec.resolved_theme()
    families = [FONT_FAMILIES[f] for f in {theme["fontHead"], theme["fontBody"]} if f in FONT_FAMILIES]
    if _has_devanagari(spec):
        families.append(DEVANAGARI_FONT)
        for key in ("fontHead", "fontBody"):
            theme[key] = theme[key] + ", 'Noto Sans Devanagari'"
    font_url = "https://fonts.googleapis.com/css2?" + "&".join("family=" + f for f in sorted(families)) + "&display=block"
    data = spec.model_dump(exclude_none=True)
    data.update(width=width, height=height, theme=theme, duration=spec.duration)
    # Text is data, never markup: "</" cannot close the script that carries it.
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<link rel='stylesheet' href='{font_url}'>"
        "<style>*{box-sizing:border-box;margin:0;padding:0}body{background:#000}</style>"
        "</head><body><div id='reel'></div>"
        f"<script>window.__REEL_SPEC = {payload};</script>"
        f"<script>{_kit()}</script>"
        "</body></html>"
    )
