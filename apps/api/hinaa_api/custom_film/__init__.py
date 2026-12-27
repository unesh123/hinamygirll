"""Custom Code-Drawn Film Studio — bespoke HTML/CSS/SVG/Canvas/Three.js short films.

Zero fixed text templates (`KatanaSlice`, `AuraTitle`, `SpeedLinesHit`). Every prompt
generates brand-new animated scene code rendered frame-by-frame via headless Chromium
(Playwright + HarfBuzz) into crisp `bt709` H.264 MP4 with optional audio.
"""

from .generator import generate_and_render_custom_film, generate_custom_film_html
from .renderer import render_html_film_to_mp4

__all__ = [
    "generate_and_render_custom_film",
    "generate_custom_film_html",
    "render_html_film_to_mp4",
]
