"""Agent tool: turn a model-written HTML animation into a real MP4 with a soundtrack.

A video can carry a voiceover (ElevenLabs, with measured word timings), a music
bed that ducks under the voice, sound effects (built-in or generated), and
captions drawn from the real word times. The page sees the same timings as
window.hinaTimeline, so scenes land on the line they belong to. After the render
the file is measured and, with a key, transcribed back to confirm every line is
audible.
"""

from __future__ import annotations

import asyncio
import base64
import json
import math
import re
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..creative import soundtrack as st
from ..creative import video_voice
from ..creative.html_video import ASPECTS, HtmlVideoSpec, RenderError, preview_page, render_html_video
from .pdf_generate import DOCS_DIR, _sanitize_slug
from .registry import ToolDefinition, registry

POSTER_DIR = DOCS_DIR / "posters"
# Subtitles live in their own folder: /generated-docs/{id} globs DOCS_DIR for the id,
# so a sibling {id}.srt could be served instead of the video.
SUBTITLE_DIR = DOCS_DIR / "subtitles"
MAX_LINES = 40
MAX_SFX = 40
COVERAGE_WARN = 0.85
_WORD = re.compile(r"[\w'\u0900-\u097F]+", re.UNICODE)  # keep Devanagari vowel marks


def _norm_word(text: str) -> str:
    """A spoken word without punctuation or case, for exact cue matching."""
    return "".join(_WORD.findall(text.lower()))


class VoiceLine(BaseModel):
    model_config = {"extra": "ignore"}
    text: str = Field(..., min_length=1, max_length=600)
    start: Optional[float] = Field(default=None, ge=0, le=180)
    voice: Optional[str] = None
    style: float = Field(default=0.35, ge=0, le=1)


class SfxCue(BaseModel):
    model_config = {"extra": "ignore"}
    sound: str = Field(default="whoosh", max_length=40)
    prompt: Optional[str] = Field(default=None, max_length=300)
    at: Optional[float] = Field(default=None, ge=0, le=180)
    line: Optional[int] = Field(default=None, ge=0, description="Play when this voiceover line starts (0-based)")
    word: Optional[str] = Field(default=None, max_length=60, description="With line: play on this word")
    offset: float = Field(default=0.0, ge=-5, le=5)
    volume: float = Field(default=0.8, ge=0, le=2)


def cue_time(cue: SfxCue, clips: list[st.VoiceClip]) -> Optional[float]:
    """Absolute time for a cue: fixed seconds, or anchored to a voiced line or word."""
    if cue.line is None:
        return None if cue.at is None else max(0.0, cue.at + cue.offset)
    if cue.line >= len(clips):
        return None
    clip = clips[cue.line]
    base = clip.start or 0.0
    if cue.word:
        want = _norm_word(cue.word)
        for w in clip.words:
            if want and _norm_word(w.text) == want:
                return max(0.0, base + w.start + cue.offset)
        return None
    return max(0.0, base + cue.offset)


class HtmlVideoParams(BaseModel):
    model_config = {"extra": "ignore"}
    title: str = Field(default="Motion video", max_length=120)
    html: str = Field(..., description="Full HTML document or body fragment for the composition")
    duration_seconds: float = Field(default=10, ge=0.5, le=180)
    fps: Literal[24, 25, 30, 60] = 30
    aspect: Literal["16:9", "9:16", "1:1", "4:5"] = "16:9"
    draft: bool = False
    voiceover: list[VoiceLine] = Field(default_factory=list, max_length=MAX_LINES)
    voice: str = "hina"
    music_doc: Optional[str] = None
    audio_doc: Optional[str] = Field(default=None, description="Older name for music_doc")
    music_volume: float = Field(default=0.3, ge=0, le=1)
    duck_music: bool = True
    sfx: list[SfxCue] = Field(default_factory=list, max_length=MAX_SFX)
    captions: Optional[bool] = None
    caption_style: Literal["bold", "clean", "karaoke"] = "bold"
    auto_duration: bool = True
    verify_audio: bool = True
    preview: bool = Field(default=False, description="Return a live in-browser preview in seconds instead of rendering")
    userId: str = "default_user"


def write_subtitles(pages: list[dict], slug: str, owner: str) -> dict:
    """A downloadable .srt with its own id.

    /generated-docs/{id} globs DOCS_DIR for the id, so the file must never share the
    video's id; a new id keeps the download route (and the API contract) unchanged.
    """
    sub_id = str(uuid.uuid4())
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / f"{sub_id}_{slug}.srt").write_text(st.to_srt(pages), encoding="utf-8")
    (DOCS_DIR / f"{sub_id}.metadata.json").write_text(
        json.dumps({"filename": f"{slug}.srt", "ownerId": owner, "kind": "subtitles"}), encoding="utf-8")
    return {"subtitlesDocId": sub_id, "subtitlesUrl": f"/api/v1/generated-docs/{sub_id}", "subtitleCues": len(pages)}


def text_pages(lines: list[tuple[float, float, str]], max_words: int = 8) -> list[dict]:
    """Subtitle cues for on-screen text with no voice: each line split into short cues spread over its time."""
    pages = []
    for start, end, text in lines:
        words = text.split()
        if not words or end <= start:
            continue
        chunks = [words[i:i + max_words] for i in range(0, len(words), max_words)]
        span = (end - start) / len(chunks)
        for i, chunk in enumerate(chunks):
            pages.append({"start": round(start + i * span, 3), "end": round(start + (i + 1) * span, 3),
                          "words": [{"w": w} for w in chunk]})
    return pages


def resolve_audio(name: Optional[str]) -> Optional[str]:
    """Audio may only come from Hina's own documents folder."""
    if not name:
        return None
    root = DOCS_DIR.resolve()
    candidate = (root / Path(name).name).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        raise RenderError(f"Audio file {Path(name).name!r} was not found in Hina's documents folder.")
    if candidate.suffix.lower() not in {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}:
        raise RenderError("Audio must be mp3, wav, m4a, aac, ogg or flac.")
    return str(candidate)


async def _voice_lines(params: HtmlVideoParams, tmp: Path, warnings: list[str]) -> list[st.VoiceClip]:
    gate = asyncio.Semaphore(3)
    estimated: list[int] = []

    async def one(i: int, line: VoiceLine) -> st.VoiceClip:
        async with gate:
            audio, alignment = await video_voice.speak(line.text, line.voice or params.voice, style=line.style)
        path = tmp / f"line_{i:02d}.mp3"
        path.write_bytes(audio)
        words = st.words_from_alignment(alignment, line.text, 0.0)
        duration = await asyncio.to_thread(st.probe_duration, path)
        if duration is None:
            duration = (words[-1].end + 0.15) if words else max(0.6, len(line.text) / 14)
        if not alignment or not words:
            words = st.words_from_alignment(None, line.text, duration)
            estimated.append(i + 1)
        return st.VoiceClip(line.text, str(path), duration, words, start=line.start)

    clips = list(await asyncio.gather(*(one(i, line) for i, line in enumerate(params.voiceover))))
    if estimated:
        warnings.append(f"No word timings came back for line(s) {estimated}; their captions are estimated.")
    return clips


async def _effects(params: HtmlVideoParams, tmp: Path, warnings: list[str],
                   clips: list[st.VoiceClip]) -> list[st.SfxClip]:
    out: list[st.SfxClip] = []
    for i, cue in enumerate(params.sfx):
        at = cue_time(cue, clips)
        if at is None:
            where = f"line {cue.line}" + (f" word {cue.word!r}" if cue.word else "") if cue.line is not None else "no time"
            warnings.append(f"Sound effect {cue.prompt or cue.sound!r} skipped: {where} not found in the voiceover.")
            continue
        try:
            if cue.prompt:
                data = await video_voice.sound_effect(cue.prompt)
                path = tmp / f"sfx_gen_{i:02d}.mp3"
                path.write_bytes(data)
                length = await asyncio.to_thread(st.probe_duration, path)
                out.append(st.SfxClip(cue.prompt[:40], str(path), at, cue.volume, duration=length or 0.3))
            else:
                name = cue.sound.lower()
                path = await asyncio.to_thread(st.make_builtin_sfx, name, tmp)
                out.append(st.SfxClip(name, path, at, cue.volume, duration=st.BUILTIN_SFX[name][1]))
        except Exception as exc:  # noqa: BLE001 - one effect must not cost the video
            warnings.append(f"Sound effect at {at}s skipped: {type(exc).__name__}: {str(exc)[:200]}")
    return out


async def build_soundtrack(params: HtmlVideoParams, tmp: Path, warnings: list[str],
                           clips: Optional[list[st.VoiceClip]] = None) -> Optional[dict]:
    """Voice, music and effects mixed to one WAV, plus captions and the page timeline.

    `clips` are lines already voiced and placed (make_video lays scenes out around
    the measured speech first); otherwise the voiceover is spoken here.
    """
    music = resolve_audio(params.music_doc or params.audio_doc)
    if clips is None:
        try:
            clips = await _voice_lines(params, tmp, warnings) if params.voiceover else []
        except video_voice.VoiceUnavailable as exc:
            raise RenderError(f"Voiceover failed: {exc}") from exc
    st.plan_starts(clips)
    effects = await _effects(params, tmp, warnings, clips)
    if not clips and not music and not effects:
        return None

    duration = params.duration_seconds
    need = st.needed_duration(clips, effects)
    if need > duration:
        if not params.auto_duration:
            raise RenderError(f"The voiceover runs to {need}s but duration_seconds is {duration}s.")
        if need > 180:
            raise RenderError(f"The voiceover runs to {need}s, over the 180 s limit; shorten the script.")
        warnings.append(f"Duration extended from {duration}s to {math.ceil(need * 10) / 10}s to fit the voiceover.")
        duration = math.ceil(need * 10) / 10
    for clip in clips:
        if clip.end > duration:
            warnings.append(f"Line starting at {clip.start}s is cut off at the end of the video.")

    mixed = await asyncio.to_thread(st.mix, duration, tmp / "soundtrack.wav", voices=clips, music=music,
                                    music_volume=params.music_volume, sfx=effects, duck=params.duck_music)
    pages = st.caption_chunks(clips, params.aspect) if clips else []
    return {
        "audio_path": mixed, "duration": duration, "clips": clips, "effects": effects, "music": music,
        "pages": pages, "timeline": st.timeline_json(clips, effects, duration),
    }


async def _speech_check(video: Path, clips: list[st.VoiceClip], tmp: Path) -> Optional[dict]:
    audio = tmp / "check.m4a"
    proc = await asyncio.to_thread(subprocess.run, [st._ffmpeg(), "-y", "-loglevel", "error", "-i", str(video),
                                                    "-vn", "-c:a", "copy", str(audio)],
                                 capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise st.SoundtrackError(f"audio extraction failed: {proc.stderr.strip()[-200:]}")
    transcript = await video_voice.transcribe(str(audio))
    return {"coverage": st.transcript_coverage([c.text for c in clips], transcript), "transcript": transcript[:600]}


def _audio_data_uri(path: Optional[str], tmp: Path) -> Optional[str]:
    """The soundtrack as a small AAC data URI the preview page can play."""
    if not path:
        return None
    out = tmp / "preview.m4a"
    proc = subprocess.run([st._ffmpeg(), "-y", "-loglevel", "error", "-i", path, "-c:a", "aac", "-b:a", "128k",
                           str(out)], capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise st.SoundtrackError("preview audio failed: " + proc.stderr.strip()[-200:])
    return "data:audio/mp4;base64," + base64.b64encode(out.read_bytes()).decode()


async def write_preview(spec: HtmlVideoSpec, params: HtmlVideoParams, doc_id: str, slug: str, tmp: Path,
                        sound: Optional[dict]) -> dict:
    audio = await asyncio.to_thread(_audio_data_uri, spec.audio_path, tmp)
    page = await asyncio.to_thread(preview_page, spec, audio)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    path = DOCS_DIR / f"{doc_id}_{slug}-preview.html"
    path.write_text(page, encoding="utf-8")
    meta = {"filename": f"{slug}-preview.html", "title": params.title, "ownerId": params.userId,
            "aspect": params.aspect, "kind": "video-preview"}
    (DOCS_DIR / f"{doc_id}.metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    width, height = spec.size
    return {
        "status": "success",
        "format": "html",
        "kind": "video-preview",
        "preview": True,
        "docId": doc_id,
        "title": params.title,
        "filename": meta["filename"],
        "previewUrl": f"/api/v1/generated-docs/{doc_id}/preview",
        "downloadUrl": f"/api/v1/generated-docs/{doc_id}",
        "duration": spec.duration, "fps": spec.fps, "width": width, "height": height,
        "fileSizeKb": round(path.stat().st_size / 1024, 1),
        "audio": {"voiceLines": len(sound["clips"]), "music": Path(sound["music"]).name if sound["music"] else None,
                  "soundEffects": [e.name for e in sound["effects"]],
                  "captions": len(sound["pages"]) if spec.overlay_html else 0} if sound else {"silent": True},
        "warnings": [],
        "render_method": "live in-browser preview (not rendered yet)",
        "next": "Call again with preview=false to render the MP4.",
    }


async def render_html_video_handler(params: HtmlVideoParams, clips: Optional[list[st.VoiceClip]] = None):
    doc_id = str(uuid.uuid4())
    slug = _sanitize_slug(params.title) or "motion-video"
    out_path = DOCS_DIR / f"{doc_id}_{slug}.mp4"
    POSTER_DIR.mkdir(parents=True, exist_ok=True)
    poster = POSTER_DIR / f"{doc_id}.jpg"
    warnings: list[str] = []
    audio_report: dict = {}
    subtitles: dict = {}
    try:
        with tempfile.TemporaryDirectory(prefix="hina_sound_") as tmp_name:
            tmp = Path(tmp_name)
            sound = await build_soundtrack(params, tmp, warnings, clips)
            duration = sound["duration"] if sound else params.duration_seconds
            spec = HtmlVideoSpec(html=params.html, duration=duration, fps=params.fps, aspect=params.aspect,
                                 draft=params.draft, audio_path=sound["audio_path"] if sound else None)
            if sound:
                spec.timeline = sound["timeline"]
                show = params.captions if params.captions is not None else bool(sound["pages"])
                if show and sound["pages"]:
                    width, height = spec.size
                    spec.overlay_html = st.caption_overlay(sound["pages"], width, height, params.caption_style)
            if params.preview:
                spec.validate()
                preview = await write_preview(spec, params, doc_id, slug, tmp, sound)
                preview["warnings"] = warnings
                return preview
            result = await asyncio.to_thread(render_html_video, spec, out_path, poster_path=poster)
            result["warnings"] = warnings + result["warnings"]
            from ..creative.assets.video_validation import validate_video

            try:
                await asyncio.to_thread(validate_video, out_path.read_bytes(), ".mp4")
            except ValueError as exc:
                if "requires ffprobe" not in str(exc):
                    out_path.unlink(missing_ok=True)
                    raise RenderError("The rendered file failed video validation: " + str(exc)) from exc
                result["warnings"].append("ffprobe missing: output was not decode-checked.")

            if sound:
                # The video is finished and validated here. Everything below is a best-effort
                # report: a failure becomes a warning and must never delete the render.
                audio_report = {
                    "voiceLines": len(sound["clips"]),
                    "music": Path(sound["music"]).name if sound["music"] else None,
                    "soundEffects": [e.name for e in sound["effects"]],
                    "captions": len(sound["pages"]) if spec.overlay_html else 0,
                }
                try:
                    levels = await asyncio.to_thread(st.measure, out_path)
                except Exception as exc:  # noqa: BLE001 - report only
                    levels = None
                    result["warnings"].append(f"Loudness check skipped: {type(exc).__name__}: {str(exc)[:200]}")
                if levels is not None:
                    audio_report.update(levels)
                    if not levels["hasAudio"]:
                        result["warnings"].append("The finished file has no audio stream.")
                    elif levels["lufs"] is not None and abs(levels["lufs"] - st.TARGET_LUFS) > 2.5:
                        result["warnings"].append(f"Loudness is {levels['lufs']} LUFS, target {st.TARGET_LUFS}.")
                if sound["clips"] and params.verify_audio and video_voice.can_check_speech():
                    try:
                        check = await _speech_check(out_path, sound["clips"], tmp)
                    except Exception as exc:  # noqa: BLE001 - httpx timeouts etc. must not cost the video
                        check = None
                        result["warnings"].append(f"Speech check skipped: {type(exc).__name__}: {str(exc)[:200]}")
                    if check:
                        audio_report["speechCheck"] = check
                        if check["coverage"] < COVERAGE_WARN:
                            result["warnings"].append(
                                f"Only {round(check['coverage'] * 100)}% of the script was heard back; listen before sharing.")
                if sound["pages"]:
                    try:
                        SUBTITLE_DIR.mkdir(parents=True, exist_ok=True)
                        (SUBTITLE_DIR / f"{doc_id}.srt").write_text(st.to_srt(sound["pages"]), encoding="utf-8")
                        audio_report["subtitlesFile"] = f"subtitles/{doc_id}.srt"  # under DOCS_DIR
                        subtitles = write_subtitles(sound["pages"], slug, params.userId)
                        audio_report["subtitlesUrl"] = subtitles["subtitlesUrl"]
                    except Exception as exc:  # noqa: BLE001 - captions are burned in; the .srt is extra
                        result["warnings"].append(f"Subtitle file not written: {type(exc).__name__}: {str(exc)[:200]}")
    except RenderError as exc:
        return {"status": "error", "error": str(exc)}
    except st.SoundtrackError as exc:
        out_path.unlink(missing_ok=True)
        return {"status": "error", "error": f"Soundtrack failed: {exc}"}
    except Exception as exc:  # browser/ffmpeg crash: report it, never a raw 500
        out_path.unlink(missing_ok=True)
        return {"status": "error", "error": f"Render failed: {type(exc).__name__}: {str(exc)[:300]}"}

    filename = f"{slug}.mp4"
    meta = {"filename": filename, "title": params.title, "ownerId": params.userId,
            "aspect": params.aspect, "kind": "html-video", "audio": audio_report or None}
    (DOCS_DIR / f"{doc_id}.metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    return {
        "status": "success",
        "format": "mp4",
        "docId": doc_id,
        "title": params.title,
        "filename": filename,
        "downloadUrl": f"/api/v1/generated-docs/{doc_id}",
        "playUrl": f"/api/v1/generated-docs/{doc_id}?inline=true",
        "fileSizeBytes": out_path.stat().st_size,
        **{k: result[k] for k in ("duration", "fps", "frames", "width", "height", "renderSeconds", "warnings")},
        "renderWorkers": result.get("workers", 1),
        **subtitles,
        "audio": audio_report or {"silent": True},
        "render_method": "local deterministic HTML frame capture",
    }


registry.register(ToolDefinition(
    name="render_html_video",
    display_name="Render Video With Sound",
    description=(
        "Render ANY video to a real MP4 with sound: motion graphics, explainers, promos, story videos, kinetic type, "
        "data animations, title sequences, social clips. Write the picture as one complete HTML document sized for "
        "the frame (16:9 is 1920x1080, 9:16 is 1080x1920, 1:1 is 1080x1080, 4:5 is 1080x1350). Animate with CSS "
        "@keyframes, element.animate(), GSAP from a https CDN, or canvas/three.js; the renderer seeks every frame "
        "exactly. For hand-drawn frames define window.hinaSeek = t => {...}. Never use setTimeout/setInterval.\n"
        "SOUND: give `voiceover` as a list of lines ({text, optional start seconds, optional voice 'hina'|'hiro'|"
        "voice id, optional style 0-1}); each is spoken by ElevenLabs and its real word timings drive captions "
        "(captions on by default with voice; caption_style bold|clean|karaoke). Lines without start follow each "
        "other with a breath. The page gets window.hinaTimeline = {duration, lines:[{text,start,end,words:[{w,s,e}]}], "
        "sfx:[{name,at}]} BEFORE your scripts run: build the GSAP timeline from it so each scene starts on its line "
        "(e.g. tl.to(scene2, {...}, hinaTimeline.lines[1].start)). `music_doc` is a track in Hina's documents (make "
        "one with compose_music first); it loops, fades and ducks under the voice. `sfx` cues: {sound, at seconds} or anchored {sound, line: 2, word?: 'music', "
        "offset?: -0.1} (anchoring is best: you do not know line times before the voice exists), volume 0-2, "
        "built-in sounds " + ", ".join(st.BUILTIN_SFX) + ", or {prompt:'glass shatter', at} to generate one. "
        "Put a whoosh on every scene change and an impact on big reveals. Audio is mixed to -14 LUFS. Duration "
        "grows to fit the voiceover. After rendering, the result's `audio` has loudness and a speech check that "
        "transcribes the file; fix and re-render if the warnings say lines were not heard. With a voiceover the result "
        "has subtitlesUrl, a downloadable .srt to give the user. Long videos render on several browsers at once. "
        "preview=true returns a live in-browser preview (previewUrl) in seconds with the real soundtrack, before any "
        "render; show it, then render with preview=false once it looks right. "
        "Use draft=true first for long pieces. Max 180 s and 3600 frames."
    ),
    parameters={
        "title": {"type": "string", "description": "Video title, used for the file name"},
        "html": {"type": "string", "description": "Complete HTML composition"},
        "duration_seconds": {"type": "number", "description": "Length in seconds (0.5-180); grows to fit voiceover"},
        "fps": {"type": "integer", "description": "24, 25, 30 or 60; default 30"},
        "aspect": {"type": "string", "description": "One of " + ", ".join(ASPECTS)},
        "draft": {"type": "boolean", "description": "Fast lower-resolution preview render"},
        "preview": {"type": "boolean", "description": "Live in-browser preview in seconds, no MP4 yet"},
        "voiceover": {"type": "array", "description": "Spoken lines: [{text, start?, voice?, style?}]",
                      "items": {"type": "object"}},
        "voice": {"type": "string", "description": "Default voice: hina, hiro or an ElevenLabs voice id"},
        "music_doc": {"type": "string", "description": "Music file name in Hina's documents (from compose_music)"},
        "audio_doc": {"type": "string", "description": "Older name for music_doc; still accepted"},
        "music_volume": {"type": "number", "description": "Music level 0-1 before ducking; default 0.3"},
        "sfx": {"type": "array", "description": "Sound effects: [{sound|prompt, at | line (+word, offset), volume?}]",
                "items": {"type": "object"}},
        "captions": {"type": "boolean", "description": "Burn in captions from the voice timings (default on with voice)"},
        "caption_style": {"type": "string", "description": "bold, clean or karaoke"},
    },
    required_parameters=["html"],
    requires_confirmation=False,
    risk_level="low",
    risk_tier=2,
    is_long_running=True,
    is_concurrency_safe=False,
    timeout_seconds=600,
    audit_category="media",
    voice_aliases=["make a video", "motion graphics", "render video", "animated video", "video with voiceover"],
), render_html_video_handler)
