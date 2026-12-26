"""HarfBuzz / Chromium Devanagari caption renderer via Playwright.

Renders razor-sharp Mukta-Bold caption overlays (transparent 1080x1350 PNGs) using
Chromium's full HarfBuzz complex-script shaper so Devanagari halant conjuncts
(e.g. वैलेंटाइन्स, कृष्ण, धड़कनें) ligate identically to Chrome / HyperFrames.
"""

from __future__ import annotations

import base64
import html
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .compositor import DEFAULT_FONT_PATH, PIC_H, PIC_W

SPEAKER_HEX: dict[str, str] = {
    "r": "#ff9be0",  # Radha pink
    "k": "#ffd83d",  # Krishna yellow
    "s": "#ffffff",  # Singer / narrator white
}


def _font_data_uri(font_path: Path | None = None) -> str:
    fp = font_path or DEFAULT_FONT_PATH
    if not fp.exists():
        return ""
    b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
    return f"data:font/ttf;base64,{b64}"


def render_caption_overlays_chromium(
    groups: list[list[list[Any]]],
    *,
    title: str | None = None,
    font_path: Path | None = None,
) -> dict[str, Any]:
    """Batch-render all progressive caption states + optional title strip via Chromium.

    Returns:
      {
        "ok": True,
        "engine": "chromium-harfbuzz",
        "overlays": {(group_idx, visible_count): np.ndarray(BGRA 1080x1350)},
        "title_bar": np.ndarray(BGR 1080x285) | None,
      }
    """
    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-untyped]
    except Exception as exc:
        return {"ok": False, "error": f"playwright unavailable: {exc}"}

    font_uri = _font_data_uri(font_path)
    font_face = (
        f'@font-face{{font-family:Muk;src:url("{font_uri}") format("truetype");font-weight:700;}}'
        if font_uri
        else ""
    )

    page_html = f"""<!doctype html>
<html lang="hi">
<head>
<meta charset="UTF-8">
<style>
{font_face}
*{{margin:0;padding:0;box-sizing:border-box;}}
html,body{{width:{PIC_W}px;height:260px;overflow:hidden;background:transparent;}}
#cap{{
  position:absolute;left:0;top:40px;width:{PIC_W}px;
  text-align:center;white-space:nowrap;
  font:700 82px/1.45 Muk, "Nirmala UI", sans-serif;
}}
.w{{
  display:inline-block;margin:0 9px;
  -webkit-text-stroke:15px #1a0f1f;
  paint-order:stroke fill;
}}
#title{{
  position:absolute;left:0;top:70px;width:{PIC_W}px;
  text-align:center;white-space:nowrap;color:#fff;
  font:700 74px/1.3 Muk, "Nirmala UI", sans-serif;
}}
</style>
</head>
<body>
<div id="cap"></div>
<div id="title" style="display:none"></div>
</body>
</html>"""

    overlays: dict[tuple[int, int], np.ndarray] = {}
    title_bar: np.ndarray | None = None

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": PIC_W, "height": 260}, device_scale_factor=1)
            page.set_content(page_html, wait_until="load")
            page.evaluate("() => document.fonts.ready")

            if title:
                esc_title = html.escape(title)
                page.evaluate(
                    """(t) => {
                      document.body.style.background = '#000';
                      document.getElementById('cap').style.display = 'none';
                      const el = document.getElementById('title');
                      el.style.display = 'block';
                      el.textContent = t;
                    }""",
                    esc_title,
                )
                raw_title = page.screenshot(omit_background=False)
                t_im = cv2.imdecode(np.frombuffer(raw_title, np.uint8), cv2.IMREAD_COLOR)
                if t_im is not None:
                    title_bar = cv2.resize(t_im, (PIC_W, 285), interpolation=cv2.INTER_LINEAR)
                page.evaluate(
                    """() => {
                      document.body.style.background = 'transparent';
                      document.getElementById('title').style.display = 'none';
                      document.getElementById('cap').style.display = 'block';
                    }"""
                )

            for gi, grp in enumerate(groups):
                color = SPEAKER_HEX.get(str(grp[0][3]), "#ffffff")
                for vis_count in range(1, len(grp) + 1):
                    spans = " ".join(
                        f'<span class="w" style="color:{color}">{html.escape(str(w[0]))}</span>'
                        for w in grp[:vis_count]
                    )
                    page.evaluate(
                        "(markup) => { document.getElementById('cap').innerHTML = markup; }",
                        spans,
                    )
                    png_bytes = page.screenshot(omit_background=True)
                    bgra = cv2.imdecode(np.frombuffer(png_bytes, np.uint8), cv2.IMREAD_UNCHANGED)
                    if bgra is not None and bgra.shape[2] == 4:
                        overlays[(gi, vis_count)] = bgra

            browser.close()
    except Exception as exc:
        return {"ok": False, "error": f"Chromium caption render failed: {exc}"}

    return {
        "ok": True,
        "engine": "chromium-harfbuzz",
        "overlays": overlays,
        "title_bar": title_bar,
        "count": len(overlays),
    }


def composite_bgra_strip(pic_bgr: np.ndarray, strip_bgra: np.ndarray, *, top_y: int = 995) -> np.ndarray:
    """Alpha-composite a Chromium-rendered BGRA caption strip onto the 1080x1350 frame."""
    sh, sw = strip_bgra.shape[:2]
    y0 = max(0, min(PIC_H - sh, top_y))
    x0 = max(0, min(PIC_W - sw, (PIC_W - sw) // 2))
    out = pic_bgr.copy()
    roi = out[y0 : y0 + sh, x0 : x0 + sw].astype(np.float32)
    fg = strip_bgra[:, :, :3].astype(np.float32)
    alpha = (strip_bgra[:, :, 3:4].astype(np.float32)) / 255.0
    out[y0 : y0 + sh, x0 : x0 + sw] = (roi * (1.0 - alpha) + fg * alpha).clip(0, 255).astype(np.uint8)
    return out
