"""Hina renders model-written HTML animations to real, validated MP4 files."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from hinaa_api.creative.html_video import (
    HtmlVideoSpec,
    RenderError,
    request_allowed,
    wrap_html,
)

PAGE = "file:///tmp/hina_htmlvid_x/index.html"


@pytest.mark.parametrize("url", [
    PAGE, "data:image/png;base64,AAAA", "blob:null/1",
    "https://cdn.jsdelivr.net/npm/gsap@3/dist/gsap.min.js", "https://fonts.googleapis.com/css2?family=Inter",
])
def test_public_assets_and_the_page_itself_may_load(url):
    assert request_allowed(url, PAGE)


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "file:///tmp/hina_htmlvid_x/../../home/.env",
    "http://localhost:8000/api/memory", "http://127.0.0.1:8000/", "http://[::1]/",
    "http://10.0.0.5/", "http://192.168.1.1/", "http://172.20.0.1/", "http://169.254.169.254/latest/meta-data",
    "http://hina.local/", "http://metadata.google.internal/", "ftp://example.com/x", "chrome://settings",
])
def test_local_files_and_private_network_are_blocked(url):
    assert not request_allowed(url, PAGE)


def test_fragment_is_wrapped_and_stage_is_pinned_to_the_frame():
    html = wrap_html("<div id=a>hi</div>", 1080, 1920)
    assert html.startswith("<!doctype html>") and "<div id=a>hi</div>" in html
    assert "width:1080px;height:1920px" in html


def test_full_document_keeps_its_head():
    html = wrap_html("<html><head><title>x</title></head><body></body></html>", 1920, 1080)
    assert html.index("width:1920px") < html.index("<title>x</title>")


@pytest.mark.parametrize("kwargs, message", [
    ({"html": " "}, "empty"),
    ({"aspect": "21:9"}, "aspect"),
    ({"fps": 50}, "fps"),
    ({"duration": 0.1}, "duration"),
    ({"duration": 170, "fps": 60}, "frame"),
])
def test_invalid_specs_are_refused_before_rendering(kwargs, message):
    spec = HtmlVideoSpec(**{"html": "<p>x</p>", "duration": 5, **kwargs})
    with pytest.raises(RenderError, match=message):
        spec.validate()


def test_draft_renders_two_thirds_size_with_even_dimensions():
    assert HtmlVideoSpec(html="x", duration=1, aspect="16:9", draft=True).out_size == (1280, 720)
    assert HtmlVideoSpec(html="x", duration=1, aspect="9:16", draft=True).out_size == (720, 1280)
    assert HtmlVideoSpec(html="x", duration=1, aspect="9:16").out_size == (1080, 1920)


def test_audio_must_live_in_hinas_documents(tmp_path, monkeypatch):
    from hinaa_api.tools import html_video_tool

    monkeypatch.setattr(html_video_tool, "DOCS_DIR", tmp_path)
    (tmp_path / "song.mp3").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("x")
    assert html_video_tool.resolve_audio("song.mp3") == str((tmp_path / "song.mp3").resolve())
    assert html_video_tool.resolve_audio("../../song.mp3") == str((tmp_path / "song.mp3").resolve())
    with pytest.raises(RenderError, match="not found"):
        html_video_tool.resolve_audio("/etc/passwd")
    with pytest.raises(RenderError, match="mp3"):
        html_video_tool.resolve_audio("notes.txt")


def test_render_is_a_local_write_not_an_approval_prompt():
    import hinaa_api.tools.html_video_tool  # noqa: F401  registers the tool
    from hinaa_api.agent.tool_execution import classify

    tier, _ = classify("render_html_video", {"html": "<p>x</p>", "duration_seconds": 1}, SimpleNamespace())
    assert tier == "write_local"


def _chromium_ready() -> bool:
    if not shutil.which("ffmpeg"):
        return False
    if os.environ.get("HINAA_RENDER_CHROMIUM_PATH"):
        return True
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:
        return False


ANIMATED = """
<style>body{background:#111}#box{position:absolute;left:0;top:200px;width:200px;height:200px;
background:#ff3366;animation:slide 2s linear forwards}@keyframes slide{to{transform:translateX(1500px)}}</style>
<div id=box></div><canvas id=c width=1920 height=1080 style="position:absolute;inset:0"></canvas>
<script>const g=document.getElementById('c').getContext('2d');
window.hinaSeek=t=>{g.clearRect(0,0,1920,1080);g.fillStyle='#33ddff';g.fillRect(100+t*400,700,120,120)}</script>
"""


@pytest.mark.skipif(not _chromium_ready(), reason="needs Chromium and ffmpeg")
def test_a_real_render_produces_a_valid_mp4_where_animation_actually_moves(tmp_path, monkeypatch):
    from hinaa_api.tools import html_video_tool

    monkeypatch.setattr(html_video_tool, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(html_video_tool, "POSTER_DIR", tmp_path / "posters")
    params = html_video_tool.HtmlVideoParams(title="Box test", html=ANIMATED, duration_seconds=2, fps=24, draft=True)
    result = asyncio.run(html_video_tool.render_html_video_handler(params))
    assert result["status"] == "success", result
    assert result["frames"] == 48 and (result["width"], result["height"]) == (1280, 720)
    video = next(tmp_path.glob(result["docId"] + "_*.mp4"))
    assert json.loads((tmp_path / f"{result['docId']}.metadata.json").read_text())["filename"] == "box_test.mp4"
    assert (tmp_path / "posters" / f"{result['docId']}.jpg").is_file()

    def frame(t):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                              "-vf", "scale=64:36", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                             capture_output=True, check=True).stdout
        return raw

    # Deterministic seeking: the first and last frames differ, so the animation moved.
    assert frame(0.0) != frame(1.9)
