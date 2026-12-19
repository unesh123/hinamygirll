"""A video can be watched live, with its soundtrack, before any MP4 is rendered."""

from __future__ import annotations

import asyncio
import subprocess

import pytest

from hinaa_api.creative.html_video import HtmlVideoSpec, preview_page

ANIMATED = """
<style>body{background:#111}#box{position:absolute;left:0;top:200px;width:200px;height:200px;
background:#ff3366;animation:slide 2s linear forwards}@keyframes slide{to{transform:translateX(1500px)}}</style>
<div id=box></div>
"""


def test_preview_page_runs_the_virtual_clock_before_the_composition():
    page = preview_page(HtmlVideoSpec(html=ANIMATED, duration=2, timeline={"duration": 2, "lines": [], "sfx": []}),
                        "data:audio/mp4;base64,AAAA")
    head = page.index("<head")
    assert head < page.index("__hinaRealRaf") < page.index("window.__hinaSeek") < page.index("hinaTimeline")
    assert page.index("hinaTimeline") < page.index("#box{")
    assert "LIVE PREVIEW" in page and '"data:audio/mp4;base64,AAAA"' in page


def test_timeline_text_cannot_close_the_script():
    page = preview_page(HtmlVideoSpec(html="<p>x</p>", duration=1,
                                      timeline={"lines": [{"text": "</script><script>alert(1)</script>"}]}))
    assert "<script>alert(1)" not in page


def _chromium_ready() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _chromium_ready(), reason="needs Chromium and ffmpeg")
def test_make_video_preview_is_fast_has_no_mp4_and_plays(tmp_path, monkeypatch):
    from playwright.sync_api import sync_playwright

    from hinaa_api.creative import video_voice
    from hinaa_api.tools import html_video_tool as hv
    from hinaa_api.tools import make_video_tool as mv

    for mod in (hv, mv):
        monkeypatch.setattr(mod, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(hv, "POSTER_DIR", tmp_path / "posters")
    monkeypatch.setattr(hv, "SUBTITLE_DIR", tmp_path / "subtitles")
    for name in ("_key", "_fish_key", "_deepgram_key"):
        monkeypatch.setattr(video_voice, name, lambda: "")
    params = mv.MakeVideoParams(title="Peek", fps=24, preview=True, plan={"scenes": [
        {"type": "title", "say": "Hina previews videos before rendering them.", "title": "Hina"},
        {"type": "stat", "value": 42, "label": "seconds saved", "seconds": 2},
    ]})
    result = asyncio.run(mv.make_video_handler(params))
    assert result["status"] == "success" and result["preview"] is True, result
    assert result["previewUrl"] == f"/api/v1/generated-docs/{result['docId']}/preview"
    assert not list(tmp_path.glob("*.mp4"))
    page = next(tmp_path.glob(result["docId"] + "_*-preview.html"))
    html = page.read_text()
    assert "data:audio/mp4;base64," in html  # sound effects still play in the preview
    assert "review" in result

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        tab = browser.new_page(viewport={"width": 640, "height": 360})
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.goto(page.as_uri())
        tab.evaluate("() => window.__hinaPreview.play()")
        tab.wait_for_timeout(1200)
        moved = tab.evaluate("() => window.__hinaPreview.time")
        browser.close()
    assert not errors, errors
    assert moved > 0.3
