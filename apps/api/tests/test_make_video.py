"""make_video: a short scene plan becomes a finished video with voice, music, effects and captions."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from hinaa_api.creative import soundtrack as st
from hinaa_api.creative import video_voice
from hinaa_api.creative.scenes import SCENE_TYPES, VideoPlan, compile_plan, schedule, theme_for

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _clip(text, seconds=2.0):
    words = text.split()
    step = seconds / max(len(words), 1)
    return st.VoiceClip(text, "x", seconds, [st.Word(w, i * step, (i + 0.9) * step) for i, w in enumerate(words)])


def test_scenes_are_laid_out_around_the_measured_voice():
    plan = VideoPlan(scenes=[{"type": "title", "say": "Hello there friend", "title": "Hi"},
                             {"type": "stat", "value": 5, "seconds": 2.5},
                             {"type": "list", "say": "Script voice music", "items": ["Script", "Voice", "Music"]}])
    clips = [_clip("Hello there friend", 1.5), _clip("Script voice music", 2.0)]
    timing, duration = schedule(plan, clips)
    assert timing[0]["start"] == 0 and clips[0].start == pytest.approx(0.35)
    assert timing[1]["start"] == pytest.approx(timing[0]["end"]) and timing[1]["end"] - timing[1]["start"] == 2.5
    assert clips[1].start == pytest.approx(timing[2]["start"] + 0.3)
    assert timing[2]["words"][2]["w"] == "music" and timing[2]["words"][0]["s"] == pytest.approx(clips[1].start)
    assert duration > timing[2]["end"]


def test_every_scene_type_compiles_and_user_text_cannot_escape():
    scenes = [{"type": t, "title": "</script><b>x", "items": ["a", "b"], "value": 3,
               "left": {"title": "Old", "items": ["slow"]}, "right": {"title": "New", "items": ["fast"]}}
              for t in SCENE_TYPES]
    plan = VideoPlan(scenes=scenes, brand="Hina")
    timing, _ = schedule(plan, [])
    html = compile_plan(plan, timing, (1920, 1080))
    assert html.count("</script>") == 1  # only the runtime's own closing tag
    for t in SCENE_TYPES:
        assert f'"type": "{t}"' in html
    assert "window.hinaSeek" in html


def test_custom_colours_must_be_real_hex():
    plan = VideoPlan(scenes=[{"type": "title"}], theme="ocean", colors={"a": "#ff0000", "b": "red;}body{", "zz": "#000"})
    theme = theme_for(plan)
    assert theme["a"] == "#ff0000" and theme["b"] != "red;}body{" and "zz" not in theme


def test_unknown_theme_falls_back_and_bad_scene_type_is_refused():
    assert theme_for(VideoPlan(scenes=[{"type": "title"}], theme="nope"))["a"]
    with pytest.raises(Exception):
        VideoPlan(scenes=[{"type": "explosion"}])


def test_sound_design_follows_the_scenes():
    from hinaa_api.tools.make_video_tool import auto_effects

    plan = VideoPlan(scenes=[{"type": "title", "say": "Hi"}, {"type": "icons", "say": "Fast and cheap",
                                                               "items": [{"icon": "⚡", "label": "Fast"}, {"label": "Cheap"}]},
                             {"type": "outro", "title": "Bye"}])
    clips = [_clip("Hi", 1.0), _clip("Fast and cheap", 2.0)]
    timing, _ = schedule(plan, clips)
    cues = auto_effects(plan, timing)
    names = [c["sound"] for c in cues]
    assert names.count("impact") == 2 and "success" in names
    assert sum(1 for n in names if n in ("whoosh", "swoosh")) == 2
    pops = [c["at"] for c in cues if c["sound"] == "pop"]
    fast = next(w for w in timing[1]["words"] if w["w"] == "Fast")
    assert pops[0] == pytest.approx(fast["s"] - 0.08)


def test_music_composition_is_the_only_paid_part():
    import hinaa_api.tools.make_video_tool  # noqa: F401
    from hinaa_api.agent.tool_execution import classify

    plan = {"scenes": [{"type": "title"}]}
    assert classify("make_video", {"plan": plan}, SimpleNamespace())[0] == "write_local"
    assert classify("make_video", {"plan": plan, "music_prompt": "lofi"}, SimpleNamespace())[0] == "paid"
    assert classify("make_video", {"plan": plan, "music_prompt": "lofi", "music_doc": "a.mp3"}, SimpleNamespace())[0] == "write_local"


def test_images_come_from_https_or_hinas_documents_only(tmp_path, monkeypatch):
    from hinaa_api.tools import make_video_tool as mv

    monkeypatch.setattr(mv, "DOCS_DIR", tmp_path)
    (tmp_path / "pic.png").write_bytes(b"\x89PNG\r\n\x1a\nxx")
    assert mv.resolve_image("https://example.com/a.jpg") == "https://example.com/a.jpg"
    assert mv.resolve_image("pic.png").startswith("data:image/png;base64,")
    assert mv.resolve_image("http://169.254.169.254/x.png") == ""
    assert mv.resolve_image("/etc/passwd") == ""


def test_a_plan_over_three_minutes_is_refused(monkeypatch):
    from hinaa_api.tools import make_video_tool as mv

    plan = VideoPlan(scenes=[{"type": "kinetic", "seconds": 30}] * 7)
    result = asyncio.run(mv.make_video_handler(mv.MakeVideoParams(plan=plan)))
    assert result["status"] == "error" and "180" in result["error"]


def _chromium_ready() -> bool:
    if not HAS_FFMPEG:
        return False
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _chromium_ready(), reason="needs Chromium and ffmpeg")
def test_a_full_plan_with_every_scene_type_renders_with_sound(tmp_path, monkeypatch):
    from hinaa_api.tools import html_video_tool as hv
    from hinaa_api.tools import make_video_tool as mv

    for mod in (hv, mv):
        monkeypatch.setattr(mod, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(hv, "POSTER_DIR", tmp_path / "posters")
    if hasattr(hv, "SUBTITLE_DIR"):
        monkeypatch.setattr(hv, "SUBTITLE_DIR", tmp_path / "subtitles")

    async def speak(text, voice=None, *, style=0.35, speed=1.0):
        seconds = 0.5 + 0.12 * len(text.split())
        path = tmp_path / f"v{abs(hash(text))}.mp3"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=f=330:d={seconds}",
                        "-ac", "1", str(path)], check=True)
        chars = list(text)
        step = (seconds - 0.1) / len(chars)
        return path.read_bytes(), {"characters": chars,
                                   "character_start_times_seconds": [i * step for i in range(len(chars))],
                                   "character_end_times_seconds": [(i + 1) * step for i in range(len(chars))]}

    monkeypatch.setattr(video_voice, "speak", speak)
    monkeypatch.setattr(video_voice, "configured", lambda: False)
    scenes = [
        {"type": "title", "say": "Meet Hina.", "title": "Hina", "subtitle": "makes videos"},
        {"type": "kinetic", "say": "Every word lands."},
        {"type": "list", "say": "Script voice music.", "items": ["Script", "Voice", "Music"], "seconds": 1},
        {"type": "stat", "value": 240, "suffix": "%", "label": "faster", "seconds": 1.6},
        {"type": "chart", "items": [{"label": "A", "value": 3}, {"label": "B", "value": 7}], "seconds": 1.2},
        {"type": "quote", "text": "Wow.", "author": "You", "seconds": 1},
        {"type": "icons", "items": [{"icon": "🎬", "label": "Film"}], "seconds": 1},
        {"type": "character", "say": "Hi there!", "mood": "excited"},
        {"type": "compare", "left": {"title": "Before", "items": ["slow"]}, "right": {"title": "After", "items": ["fast"]}, "seconds": 1.2},
        {"type": "steps", "items": ["Plan", "Make"], "seconds": 1.2},
        {"type": "outro", "say": "Your turn.", "title": "Hina", "cta": "Try it"},
    ]
    params = mv.MakeVideoParams(title="All scenes", plan={"scenes": scenes, "brand": "Hina", "background": "grid"},
                                fps=24, draft=True)
    result = asyncio.run(mv.make_video_handler(params))
    assert result["status"] == "success", result
    assert not any("JavaScript errors" in w for w in result["warnings"]), result["warnings"]
    assert result["audio"]["hasAudio"] and result["audio"]["voiceLines"] == 5
    assert "whoosh" in result["audio"]["soundEffects"] and "impact" in result["audio"]["soundEffects"]
    assert [s["type"] for s in result["scenes"]] == [s["type"] for s in scenes]

    video = next(tmp_path.glob(result["docId"] + "_*.mp4"))

    def frame(t):
        return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                               "-vf", "scale=32:18", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                              capture_output=True, check=True).stdout

    mids = [(s["start"] + s["end"]) / 2 for s in result["scenes"]]
    assert len({frame(t) for t in mids}) >= len(mids) - 1  # scenes really look different
