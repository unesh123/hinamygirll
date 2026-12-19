"""Videos without ElevenLabs, and the cinematic and 2D animation scenes."""

from __future__ import annotations

import asyncio
import json
import subprocess

import httpx
import pytest

from hinaa_api.creative import video_voice
from hinaa_api.creative.scenes import VideoPlan, compile_plan, schedule


def _keys(monkeypatch, eleven="", fish="", deepgram=""):
    monkeypatch.setattr(video_voice, "_key", lambda: eleven)
    monkeypatch.setattr(video_voice, "_fish_key", lambda: fish)
    monkeypatch.setattr(video_voice, "_deepgram_key", lambda: deepgram)


def test_voice_vendors_are_ordered_and_english_only_deepgram_skips_nepali(monkeypatch):
    _keys(monkeypatch, fish="f", deepgram="d")
    assert video_voice.speech_providers("Hello there") == ["fish-audio", "deepgram"]
    assert video_voice.speech_providers("नमस्ते साथी") == ["fish-audio"]
    _keys(monkeypatch, eleven="e", fish="f", deepgram="d")
    assert video_voice.speech_providers("Hello")[0] == "elevenlabs"
    _keys(monkeypatch)
    assert not video_voice.speech_available()


def test_heard_words_become_script_timings_even_when_one_is_missed():
    heard = [{"word": "hello", "start": 0.1, "end": 0.4}, {"word": "world", "start": 0.9, "end": 1.3}]
    out = video_voice.alignment_from_words("Hello big world!", heard)
    text = "".join(out["characters"])
    assert text == "Hello big world!"
    starts = out["character_start_times_seconds"]
    big = text.index("big")
    assert starts[0] == pytest.approx(0.1)
    assert 0.4 <= starts[big] < 0.9  # the missed word sits between its neighbours
    assert starts[text.index("world")] == pytest.approx(0.9)
    assert video_voice.alignment_from_words("one two three four", [{"word": "zebra", "start": 0, "end": 1}]) is None


def test_without_elevenlabs_fish_failure_falls_through_to_deepgram_with_real_word_times(monkeypatch):
    _keys(monkeypatch, fish="f", deepgram="d")
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/v1/tts":
            return httpx.Response(500, text="busy")
        if request.url.path == "/v1/speak":
            assert request.headers["authorization"] == "Token d"
            return httpx.Response(200, content=b"ID3audio")
        body = {"results": {"channels": [{"alternatives": [{"transcript": "hi there", "words": [
            {"word": "hi", "start": 0.05, "end": 0.3}, {"word": "there", "start": 0.35, "end": 0.7}]}]}]}}
        return httpx.Response(200, json=body)

    monkeypatch.setattr(video_voice, "make_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    audio, alignment = asyncio.run(video_voice.speak("Hi there"))
    assert audio == b"ID3audio"
    assert seen == ["/v1/tts", "/v1/speak", "/v1/listen"]
    assert alignment["character_start_times_seconds"][0] == pytest.approx(0.05)


def test_no_voice_key_at_all_is_a_clear_error(monkeypatch):
    _keys(monkeypatch)
    with pytest.raises(video_voice.VoiceUnavailable, match="No voice key"):
        asyncio.run(video_voice.speak("Hello"))


def test_a_silent_plan_keeps_lines_and_times_them_for_reading():
    from hinaa_api.tools.make_video_tool import silent_plan

    plan = VideoPlan(scenes=[{"type": "kinetic", "say": " ".join(["word"] * 13)}, {"type": "stat", "value": 3}])
    quiet = silent_plan(plan)
    assert quiet.scenes[0].say and quiet.scenes[0].seconds == pytest.approx(5.9)
    assert quiet.scenes[1].seconds == 3.0
    timing, _ = schedule(quiet, [])
    assert timing[0]["end"] == pytest.approx(5.9)


def test_cinematic_and_animation_scenes_compile_with_the_film_look():
    plan = VideoPlan(look="cinematic", theme="cinema", scenes=[
        {"type": "cinematic", "title": "</script><b>x", "setting": "city", "time": "night", "camera": "pan-right"},
        {"type": "animation", "action": "jump", "setting": "beach", "time": "day", "text": "Wheee"}])
    timing, _ = schedule(plan, [])
    html = compile_plan(plan, timing, (1920, 1080))
    assert "paintWorld" in html and "paintActor" in html and "drawLook(t)" in html
    assert "Cinzel" in html and '"look": "cinematic"' in html
    assert "</script><b>" not in html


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
def test_a_cinematic_animated_video_renders_without_any_voice_key(tmp_path, monkeypatch):
    from hinaa_api.tools import html_video_tool as hv
    from hinaa_api.tools import make_video_tool as mv

    for mod in (hv, mv):
        monkeypatch.setattr(mod, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(hv, "POSTER_DIR", tmp_path / "posters")
    monkeypatch.setattr(hv, "SUBTITLE_DIR", tmp_path / "subtitles")
    _keys(monkeypatch)
    scenes = [
        {"type": "cinematic", "say": "Some journeys change you.", "title": "The Climb", "text": "A Hina film",
         "setting": "mountains", "time": "sunset", "camera": "push"},
        {"type": "animation", "say": "She walked through the city at night.", "setting": "city", "time": "night",
         "action": "walk"},
        {"type": "animation", "action": "jump", "setting": "beach", "time": "day", "text": "Made it!", "seconds": 1.6},
    ]
    params = mv.MakeVideoParams(title="Film", aspect="16:9", fps=24, draft=True,
                                plan={"scenes": scenes, "look": "cinematic", "theme": "cinema"})
    result = asyncio.run(mv.make_video_handler(params))
    assert result["status"] == "success", result
    assert any("No voiceover" in w for w in result["warnings"]), result["warnings"]
    assert not any("JavaScript errors" in w for w in result["warnings"]), result["warnings"]
    assert result["audio"]["hasAudio"]  # sound design still plays
    video = next(tmp_path.glob(result["docId"] + "_*.mp4"))

    def frame(t):
        return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                               "-vf", "scale=64:36", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                              capture_output=True, check=True).stdout

    mids = [(s["start"] + s["end"]) / 2 for s in result["scenes"]]
    frames = [frame(t) for t in mids]
    assert len(set(frames)) == len(frames)
    top = frames[0][: 64 * 2]  # letterbox: the top rows are black
    assert sum(top) / len(top) < 12
    middle = frames[0][64 * 17: 64 * 19]
    assert sum(middle) / len(middle) > 25  # the painted world is not black
