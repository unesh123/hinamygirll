"""Reel Engine: spec, compiler, critic, routing, and one real render."""

import asyncio
import json
import subprocess
from pathlib import Path

import pytest

from hinaa_api.creative.reel import critic
from hinaa_api.creative.reel.spec import ReelSpec, Scene, compile_reel


def _spec(**kw):
    scenes = kw.pop("scenes", None) or [
        {"type": "title", "text": "Nepal in 10 seconds", "kicker": "Travel", "duration": 2},
        {"type": "stat", "value": 8848, "suffix": " m", "label": "Everest, the roof of the world", "transition": "zoom"},
        {"type": "bullets", "text": "Go for", "items": ["Mountains", "Momo", "Temples"], "transition": "glitch"},
        {"type": "outro", "text": "Plan your trip", "subtitle": "Follow for more", "transition": "wipe"},
    ]
    return ReelSpec(scenes=[Scene(**s) for s in scenes], **kw)


def test_compiled_page_carries_spec_kit_and_fonts():
    html = compile_reel(_spec(theme="sunset"))
    assert "window.__REEL_SPEC" in html and "window.hinaSeek" in html
    assert "fonts.googleapis.com" in html and "Poppins" in html
    data = json.loads(html.split("window.__REEL_SPEC = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert data["width"] == 1080 and data["height"] == 1920 and len(data["scenes"]) == 4


def test_scene_text_cannot_close_the_script():
    html = compile_reel(_spec(scenes=[{"type": "kinetic", "text": "</script><script>alert(1)</script>"}]))
    payload = html.split("window.__REEL_SPEC = ", 1)[1].split(";</script>", 1)[0]
    assert "</script>" not in payload


def test_devanagari_adds_a_font_that_has_it():
    html = compile_reel(_spec(scenes=[{"type": "kinetic", "text": "नमस्ते नेपाल"}]))
    assert "Noto+Sans+Devanagari" in html


def test_critic_lengthens_scenes_too_short_to_read_and_varies_cuts():
    spec = _spec(scenes=[
        {"type": "kinetic", "text": "Hook", "duration": 1.5},
        {"type": "bullets", "text": "Three things you need to know today", "items": ["one two three", "four five six"], "duration": 1, "transition": "fade"},
        {"type": "kinetic", "text": "end", "duration": 2, "transition": "fade"},
        {"type": "kinetic", "text": "really end", "duration": 2, "transition": "fade"},
    ])
    fixed, review = critic.prepare(spec)
    assert fixed.scenes[1].duration > 1
    assert len({s.transition for s in fixed.scenes[1:]}) > 1
    assert review.fixes and review.score == 100


def test_critic_flags_a_long_hook_and_a_missing_image():
    spec = _spec(scenes=[
        {"type": "kinetic", "text": "this opening line is far far too long to be a hook for anyone"},
        {"type": "image", "image": "file:///etc/passwd"},
    ])
    _, review = critic.prepare(spec)
    codes = {i["code"] for i in review.issues}
    assert {"hook", "image"} <= codes and review.score < 100


def test_critic_repairs_an_unreadable_accent():
    fixed, review = critic.prepare(_spec(theme="clean", accent="#f8fafc"))
    assert fixed.accent in ("#111111", "#ffffff") and any("Accent" in f for f in review.fixes)


def test_auto_effects_land_on_cuts_and_stats():
    from hinaa_api.tools.reel_tool import auto_effects
    cues = auto_effects(_spec())
    sounds = [c.sound for c in cues]
    assert "impact" in sounds and "whoosh" in sounds and "glitch" in sounds
    assert all(c.at is not None for c in cues)


def test_voice_anchored_scenes_pin_effects_to_lines():
    from hinaa_api.tools.reel_tool import auto_effects
    spec = _spec(scenes=[{"type": "title", "text": "Hi", "line": 0}, {"type": "stat", "value": 5, "line": 1, "transition": "zoom"}])
    cues = auto_effects(spec)
    assert cues and all(c.line is not None and c.at is None for c in cues)


def test_reel_asks_route_to_render_reel():
    from hinaa_api.tools.intent_gate import sanction_tools
    allowed = set(sanction_tools("make a 15 second instagram reel about momo with music").allowed)
    assert {"render_reel", "render_html_video", "compose_music"} <= allowed


def _chromium_ready() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        import shutil
        if not shutil.which("ffmpeg"):
            return False
        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _chromium_ready(), reason="needs Chromium and ffmpeg")
def test_a_real_reel_renders_moves_and_scores(tmp_path, monkeypatch):
    from hinaa_api.tools import html_video_tool, reel_tool

    monkeypatch.setattr(html_video_tool, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(html_video_tool, "POSTER_DIR", tmp_path / "posters")
    monkeypatch.setattr(html_video_tool, "SUBTITLE_DIR", tmp_path / "subtitles")
    monkeypatch.setattr(reel_tool, "DOCS_DIR", tmp_path)
    params = reel_tool.ReelParams(title="Kit test", aspect="16:9", fps=24, draft=True, scenes=[
        {"type": "title", "text": "Hello Nepal", "duration": 1.4},
        {"type": "stat", "value": 42, "suffix": "%", "label": "faster", "duration": 2.4, "transition": "zoom"},
    ])
    result = asyncio.run(reel_tool.render_reel_handler(params))
    assert result["status"] == "success", result
    assert result["reel"]["score"] >= 80, result["reel"]
    assert not [w for w in result["warnings"] if "JavaScript errors" in w], result["warnings"]
    video = next(tmp_path.glob(result["docId"] + "_*.mp4"))
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "default=nw=1:nk=1", str(video)],
                           capture_output=True, text=True).stdout.split()
    assert "video" in probe and "audio" in probe
