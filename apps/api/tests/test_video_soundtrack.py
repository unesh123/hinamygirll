"""Hina's videos carry sound: voiceover with real word timings, ducked music, effects, captions."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from hinaa_api.creative import soundtrack as st
from hinaa_api.creative import video_voice

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg and ffprobe")


def test_rest_alignment_in_seconds_becomes_words():
    raw = {"characters": list("Hi you"), "character_start_times_seconds": [0, .1, .2, .3, .4, .5],
           "character_end_times_seconds": [.1, .2, .3, .4, .5, .6]}
    words = st.words_from_alignment(raw)
    assert [(w.text, w.start, w.end) for w in words] == [("Hi", 0, .2), ("you", .3, .6)]


def test_socket_alignment_in_milliseconds_becomes_words():
    raw = {"chars": list("ok go"), "charStartTimesMs": [0, 100, 200, 300, 400], "charDurationsMs": [100] * 5}
    assert [w.text for w in st.words_from_alignment(raw)] == ["ok", "go"]
    assert st.words_from_alignment(raw)[1].end == pytest.approx(0.5)


def test_missing_or_corrupt_alignment_spreads_words_over_the_clip():
    corrupt = {"characters": list("abc"), "character_start_times_seconds": [0], "character_end_times_seconds": [1]}
    words = st.words_from_alignment(corrupt, "one two three", 3.0)
    assert [w.text for w in words] == ["one", "two", "three"]
    assert words[0].start < words[1].start < words[2].start and words[-1].end <= 3.0


def test_lines_follow_each_other_unless_pinned():
    a = st.VoiceClip("a", "a", 1.0)
    b = st.VoiceClip("b", "b", 2.0)
    c = st.VoiceClip("c", "c", 1.0, start=10.0)
    d = st.VoiceClip("d", "d", 1.0)
    st.plan_starts([a, b, c, d])
    assert (a.start, b.start, c.start, d.start) == (st.LEAD_IN, st.LEAD_IN + 1 + st.LINE_GAP, 10.0, 11 + st.LINE_GAP)
    assert st.needed_duration([a, b, c, d], []) == pytest.approx(d.end + st.TAIL)


def _clip(text, start, step=0.3):
    words = [st.Word(w, i * step, i * step + step * 0.9) for i, w in enumerate(text.split())]
    return st.VoiceClip(text, "x", words[-1].end + 0.1, words, start=start)


def test_captions_use_absolute_times_and_break_at_punctuation():
    pages = st.caption_chunks([_clip("Hello there. This is Hina making videos with real sound now", 1.0)])
    assert pages[0]["words"][-1]["w"] == "there."
    assert pages[0]["start"] == pytest.approx(1.0)
    assert all(len(p["words"]) <= 7 for p in pages)
    assert " ".join(w["w"] for p in pages for w in p["words"]).startswith("Hello there. This is Hina")


def test_portrait_captions_are_shorter():
    pages = st.caption_chunks([_clip("one two three four five six seven eight", 0)], aspect="9:16")
    assert max(len(p["words"]) for p in pages) <= 4


def test_srt_has_numbered_cues_with_millisecond_times():
    srt = st.to_srt([{"start": 1.5, "end": 3.25, "words": [{"w": "Hi"}, {"w": "there"}]}])
    assert srt.startswith("1\n00:00:01,500 --> 00:00:03,250\nHi there")


def test_caption_overlay_cannot_break_out_of_its_script():
    pages = [{"start": 0, "end": 1, "words": [{"w": "</script><img src=x>", "s": 0, "e": 1}]}]
    html = st.caption_overlay(pages, 1920, 1080, "clean")
    assert "</script><img" not in html
    assert "__hinaCaptionTick" in html


def test_speech_check_counts_heard_words():
    assert st.transcript_coverage(["Hello, I am Hina."], "hello i am hina") == 1.0
    assert st.transcript_coverage(["one two three four"], "one two") == 0.5
    assert st.transcript_coverage(["नमस्ते साथी"], "नमस्ते साथी") == 1.0


def test_timeline_given_to_the_page_has_line_and_word_times():
    clip = _clip("Big reveal", 2.0)
    tl = st.timeline_json([clip], [st.SfxClip("impact", "x", 2.0)], 5.0)
    assert tl["lines"][0]["start"] == 2.0 and tl["lines"][0]["words"][0] == {"w": "Big", "s": 2.0, "e": 2.27}
    assert tl["sfx"] == [{"name": "impact", "at": 2.0}]


def test_unknown_voice_names_are_refused():
    assert video_voice.resolve_voice("hina")
    assert video_voice.resolve_voice("WUgmmuDCpFXQ4z0NUUYX") == "WUgmmuDCpFXQ4z0NUUYX"
    with pytest.raises(video_voice.VoiceUnavailable):
        video_voice.resolve_voice("../../etc")


@needs_ffmpeg
@pytest.mark.parametrize("name", sorted(st.BUILTIN_SFX))
def test_every_builtin_sound_effect_is_real_audio(name, tmp_path):
    path = st.make_builtin_sfx(name, tmp_path)
    assert st.probe_duration(path) == pytest.approx(st.BUILTIN_SFX[name][1], abs=0.06)


def _tone(path: Path, seconds: float, freq: int = 440) -> Path:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=f={freq}:d={seconds}",
                    "-ar", "44100", "-ac", "1", "-b:a", "96k", str(path)], check=True)
    return path


@needs_ffmpeg
def test_mix_is_exact_length_and_social_loudness(tmp_path):
    voice = st.VoiceClip("hi", str(_tone(tmp_path / "v.mp3", 1.5)), 1.5, start=0.5)
    music = _tone(tmp_path / "m.mp3", 1.0, 110)  # shorter than the video: it must loop
    sfx = [st.SfxClip("whoosh", st.make_builtin_sfx("whoosh", tmp_path), 0.1)]
    out = st.mix(4.0, tmp_path / "mix.wav", voices=[voice], music=str(music), sfx=sfx)
    assert st.probe_duration(out) == pytest.approx(4.0, abs=0.03)
    levels = st.measure(out)
    assert levels["hasAudio"] and abs(levels["lufs"] - st.TARGET_LUFS) < 1.5
    assert levels["truePeak"] <= st.TRUE_PEAK + 0.2  # re-encode measurement slack only


@needs_ffmpeg
def test_music_ducks_while_she_speaks(tmp_path):
    voice = st.VoiceClip("hi", str(_tone(tmp_path / "v.mp3", 2.0, 1000)), 2.0, start=2.0)
    music = _tone(tmp_path / "m.mp3", 6.0, 110)
    out = st.mix(6.0, tmp_path / "mix.wav", voices=[voice], music=str(music), music_volume=0.5)

    def music_level(start):
        proc = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", str(start), "-t", "1", "-i", out, "-af",
                               "lowpass=f=200,volumedetect", "-f", "null", "-"], capture_output=True, text=True)
        line = next(x for x in proc.stderr.splitlines() if "mean_volume" in x)
        return float(line.split(":")[1].split()[0])

    assert music_level(2.5) < music_level(0.8) - 4  # at least 4 dB quieter under the voice


@needs_ffmpeg
def test_nothing_to_mix_stays_silent(tmp_path):
    out = st.mix(2.0, tmp_path / "s.wav", voices=[])
    assert st.probe_duration(out) == pytest.approx(2.0, abs=0.03)


def _fake_speak(tmp_path: Path, calls: list):
    async def speak(text, voice=None, *, style=0.35, speed=1.0):
        calls.append((text, voice))
        seconds = 0.4 + 0.08 * len(text.split())
        audio = _tone(tmp_path / f"tts_{len(calls)}.mp3", seconds, 300 + 50 * len(calls)).read_bytes()
        chars = list(text)
        step = (seconds - 0.1) / max(len(chars), 1)
        return audio, {"characters": chars,
                       "character_start_times_seconds": [i * step for i in range(len(chars))],
                       "character_end_times_seconds": [(i + 1) * step for i in range(len(chars))]}
    return speak


@needs_ffmpeg
def test_soundtrack_build_voices_lines_extends_duration_and_times_the_page(tmp_path, monkeypatch):
    from hinaa_api.tools import html_video_tool as tool

    calls: list = []
    monkeypatch.setattr(tool, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(video_voice, "speak", _fake_speak(tmp_path, calls))
    params = tool.HtmlVideoParams(html="<p>x</p>", duration_seconds=1, voice="hiro", voiceover=[
        {"text": "Hina makes videos with sound."}, {"text": "Second line here.", "voice": "hina"}],
        sfx=[{"sound": "whoosh", "at": 0.2}, {"sound": "kazoo", "at": 1}])
    warnings: list[str] = []
    sound = asyncio.run(tool.build_soundtrack(params, tmp_path, warnings))
    assert [c[1] for c in calls] == ["hiro", "hina"]
    assert sound["duration"] > 1 and any("extended" in w for w in warnings)
    assert any("kazoo" in w for w in warnings)  # unknown effect skipped, not fatal
    lines = sound["timeline"]["lines"]
    assert lines[1]["start"] > lines[0]["end"]
    assert sound["pages"] and sound["pages"][0]["words"][0]["w"] == "Hina"
    assert st.probe_duration(sound["audio_path"]) == pytest.approx(sound["duration"], abs=0.05)


def test_voiceover_without_a_key_is_a_clear_error_not_a_silent_video(tmp_path, monkeypatch):
    from hinaa_api.tools import html_video_tool as tool

    async def no_key(*a, **k):
        raise video_voice.VoiceUnavailable("ELEVENLABS_API_KEY is not set")

    monkeypatch.setattr(tool, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(tool, "POSTER_DIR", tmp_path / "posters")
    monkeypatch.setattr(video_voice, "speak", no_key)
    params = tool.HtmlVideoParams(html="<p>x</p>", voiceover=[{"text": "hello"}])
    result = asyncio.run(tool.render_html_video_handler(params))
    assert result["status"] == "error" and "ELEVENLABS_API_KEY" in result["error"]
    assert not list(tmp_path.glob("*.mp4"))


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
def test_a_real_video_has_voice_captions_and_scenes_timed_to_the_line(tmp_path, monkeypatch):
    from hinaa_api.tools import html_video_tool as tool

    monkeypatch.setattr(tool, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(tool, "POSTER_DIR", tmp_path / "posters")
    monkeypatch.setattr(tool, "SUBTITLE_DIR", tmp_path / "subtitles")
    monkeypatch.setattr(video_voice, "speak", _fake_speak(tmp_path, []))
    monkeypatch.setattr(video_voice, "configured", lambda: False)
    html = """<style>body{background:#000}</style><div id=s style="position:absolute;inset:0;background:#000"></div>
<script>const L = window.hinaTimeline.lines;
window.hinaSeek = t => { document.getElementById('s').style.background = t >= L[1].start ? '#2050ff' : '#000'; };</script>"""
    params = tool.HtmlVideoParams(title="Voice test", html=html, duration_seconds=1, fps=24, draft=True,
                                  voiceover=[{"text": "First line."}, {"text": "Second line turns blue."}],
                                  sfx=[{"sound": "impact", "at": 0.5}])
    result = asyncio.run(tool.render_html_video_handler(params))
    assert result["status"] == "success", result
    audio = result["audio"]
    assert audio["hasAudio"] and audio["voiceLines"] == 2 and audio["captions"] >= 2
    assert abs(audio["lufs"] - st.TARGET_LUFS) < 2
    assert (tmp_path / "subtitles" / f"{result['docId']}.srt").read_text().startswith("1\n")
    assert audio["subtitlesFile"] == f"subtitles/{result['docId']}.srt"
    # Nothing but the video may match the id in DOCS_DIR, or /generated-docs/{id} could serve it.
    assert sorted(p.suffix for p in tmp_path.glob(f"*{result['docId']}*") if p.is_file()) == [".json", ".mp4"]
    meta = json.loads((tmp_path / f"{result['docId']}.metadata.json").read_text())
    assert meta["audio"]["voiceLines"] == 2

    video = next(tmp_path.glob(result["docId"] + "_*.mp4"))

    def mean_blue(t):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                              "-vf", "scale=16:9", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        return sum(raw[2::3]) / (len(raw) / 3)

    second_start = result["duration"] - 0.9  # well inside the second line
    assert mean_blue(0.2) < 40 < mean_blue(second_start)


def test_effects_can_be_pinned_to_a_line_or_a_word():
    from hinaa_api.tools.html_video_tool import SfxCue, cue_time

    clip = _clip("score it with music", 4.0)
    assert cue_time(SfxCue(sound="whoosh", line=0, offset=-0.1), [clip]) == pytest.approx(3.9)
    assert cue_time(SfxCue(sound="pop", line=0, word="Music"), [clip]) == pytest.approx(4.0 + 0.9)
    assert cue_time(SfxCue(sound="pop", line=0, word="drums"), [clip]) is None
    assert cue_time(SfxCue(sound="pop", line=0, word="usic"), [clip]) is None  # whole words only
    assert cue_time(SfxCue(sound="pop", line=3), [clip]) is None
    assert cue_time(SfxCue(sound="ding", at=2.5), [clip]) == 2.5
    assert cue_time(SfxCue(sound="ding"), [clip]) is None


def test_long_effect_at_the_end_extends_the_video():
    clip = st.VoiceClip("hi", "v.mp3", 1.0, start=0.0)
    boom = st.SfxClip("riser", "r.wav", 3.0, duration=2.0)
    assert st.needed_duration([clip], [boom]) == pytest.approx(3.0 + 2.0 + st.TAIL)


def test_hindi_lines_stay_on_the_expressive_model(monkeypatch):
    from hinaa_api.creative import video_voice
    s = video_voice.get_settings()
    assert video_voice.model_for("मुझे यह गाना अच्छा लगता है") == s.elevenlabs_tts_model_expressive
    assert video_voice.model_for("तिमीलाई कस्तो छ") == s.elevenlabs_tts_model_nepali
    assert video_voice.model_for("Hello there") == s.elevenlabs_tts_model_expressive



def test_devanagari_words_match_whole_with_vowel_marks():
    from hinaa_api.tools.html_video_tool import _norm_word
    assert _norm_word("गीत,") == "गीत"
    assert _norm_word("गीत") != _norm_word("गत")


def test_caption_overlay_lands_before_body_even_with_dotted_capital_i():
    from hinaa_api.creative.html_video import wrap_html
    out = wrap_html("<html><body><p>İİİİ</p></body></html>", 100, 100, overlay="<div id=cap></div>")
    assert "<div id=cap></div></body>" in out


def test_stage_css_lands_inside_head_even_with_dotted_capital_i():
    from hinaa_api.creative.html_video import wrap_html
    out = wrap_html("<html><title>İİİİ</title><head></head><body>x</body></html>", 100, 100)
    assert "<head><style>html,body" in out


def test_stage_css_lands_inside_a_head_with_attributes():
    from hinaa_api.creative.html_video import wrap_html
    out = wrap_html('<html><head lang="ne"></head><body>x</body></html>', 100, 100)
    assert '<head lang="ne"><style>html,body' in out


def test_stage_css_skips_a_quoted_angle_bracket_in_head_attributes():
    from hinaa_api.creative.html_video import wrap_html
    out = wrap_html("<html><head data-x='a>b'></head><body>x</body></html>", 100, 100)
    assert "<head data-x='a>b'><style>html,body" in out
