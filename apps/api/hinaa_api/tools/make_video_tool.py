"""Agent tool: a whole video from a short scene plan.

The model writes only what it is good at: the story, the lines, which kind of
scene each beat is, and a music mood. Hina's own code does the craft: voices the
lines, lays every scene around the measured speech, builds polished animation
from the scene library, adds sound effects on transitions and reveals, composes
or loops music, mixes to social loudness, renders, and checks the result.
"""

from __future__ import annotations

import base64
import mimetypes
import re
import tempfile
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..creative import soundtrack as st
from ..creative import video_critic, video_voice
from ..creative.html_video import ASPECTS, RenderError, _ffmpeg
from ..creative.scenes import BACKGROUNDS, SCENE_TYPES, THEMES, TRANSITIONS, VideoPlan, compile_plan, schedule
from . import html_video_tool as hv
from .pdf_generate import DOCS_DIR
from .registry import ToolDefinition, registry

MAX_IMAGE_BYTES = 6_000_000


class MakeVideoParams(BaseModel):
    model_config = {"extra": "ignore"}
    title: str = Field(default="Hina video", max_length=120)
    plan: VideoPlan
    aspect: Literal["16:9", "9:16", "1:1", "4:5"] = "16:9"
    fps: Literal[24, 25, 30, 60] = 30
    voice: str = "hina"
    music_doc: Optional[str] = None
    music_prompt: Optional[str] = Field(default=None, max_length=600)
    music_volume: float = Field(default=0.3, ge=0, le=1)
    sound_effects: bool = True
    captions: bool = True
    caption_style: Literal["bold", "clean", "karaoke"] = "bold"
    draft: bool = False
    preview: bool = False
    userId: str = "default_user"


def resolve_image(src: str) -> str:
    """https stays a URL; a Hina document becomes an inline data URI; anything else is dropped."""
    if src.startswith("https://"):
        return src
    root = DOCS_DIR.resolve()
    candidate = (root / Path(src).name).resolve()
    mime = mimetypes.guess_type(candidate.name)[0] or ""
    if candidate.is_relative_to(root) and candidate.is_file() and mime.startswith("image/") \
            and candidate.stat().st_size <= MAX_IMAGE_BYTES:
        return f"data:{mime};base64," + base64.b64encode(candidate.read_bytes()).decode()
    return ""


def _item_times(scene, slot) -> list[float]:
    """Python twin of the page's cueTimes: an item lands on the word that names it."""
    labels = []
    for item in scene.items:
        labels.append(str(item.get("label") or item.get("text") or "") if isinstance(item, dict) else str(item))
    span = max(slot["end"] - slot["start"] - 1.2, 0.6)
    out = []
    for i, label in enumerate(labels):
        key = next((k for k in label.lower().split() if len(k) > 2), "")
        key = re.sub(r"[^\w\u0900-\u097F]", "", key)
        hit = None
        if key:
            hit = next((w for w in slot["words"] if key in re.sub(r"[^\w\u0900-\u097F]", "", w["w"].lower())), None)
        out.append(hit["s"] - 0.08 if hit else slot["start"] + 0.35 + span * i / max(len(labels), 1))
    return out


def silent_plan(plan: VideoPlan) -> VideoPlan:
    """No voice: keep the lines as on-screen text and give each scene time to read it."""
    scenes = []
    for scene in plan.scenes:
        if scene.say:
            words = len(scene.say.split())
            scene = scene.model_copy(update={"seconds": min(30.0, max(scene.seconds, round(words / 2.6 + 0.9, 1)))})
        scenes.append(scene)
    return plan.model_copy(update={"scenes": scenes})


def auto_effects(plan: VideoPlan, timing: list[dict]) -> list[dict]:
    """Sound design a human editor would add: whooshes on cuts, pops on reveals, hits on titles."""
    cues: list[dict] = []
    for i, (scene, slot) in enumerate(zip(plan.scenes, timing)):
        start = slot["start"]
        if i > 0:
            cues.append({"sound": "whoosh" if i % 2 else "swoosh", "at": max(0.0, start - 0.18), "volume": 0.55})
        if scene.type in ("title", "outro"):
            cues.append({"sound": "impact", "at": start + 0.1, "volume": 0.7})
        elif scene.type in ("list", "icons", "steps"):
            cues += [{"sound": "pop", "at": max(0.0, t), "volume": 0.6} for t in _item_times(scene, slot)]
        elif scene.type == "stat":
            cues.append({"sound": "riser", "at": max(0.0, start - 0.3), "volume": 0.35})
            cues.append({"sound": "ding", "at": start + 1.55, "volume": 0.55})
        elif scene.type == "chart":
            cues.append({"sound": "swoosh", "at": start + 0.4, "volume": 0.45})
        elif scene.type == "character":
            cues.append({"sound": "pop", "at": start + 0.45, "volume": 0.6})
        elif scene.type == "cinematic":
            cues.append({"sound": "riser", "at": max(0.0, start - 0.6), "volume": 0.3})
            cues.append({"sound": "impact", "at": start + 0.5, "volume": 0.65})
        elif scene.type == "animation" and scene.action == "jump":
            cues.append({"sound": "pop", "at": start + 0.15, "volume": 0.5})
    if plan.scenes and plan.scenes[-1].type == "outro":
        cues.append({"sound": "success", "at": timing[-1]["start"] + 1.1, "volume": 0.5})
    return [c for c in cues if c["at"] <= 180][: hv.MAX_SFX]


async def make_video_handler(params: MakeVideoParams):
    plan = params.plan
    warnings: list[str] = []
    voiced = [s for s in plan.scenes if s.say]
    hparams = hv.HtmlVideoParams(title=params.title, html="<p></p>", voice=params.voice, aspect=params.aspect,
                                 voiceover=[{"text": s.say} for s in voiced], fps=params.fps, draft=params.draft)
    with tempfile.TemporaryDirectory(prefix="hina_make_") as tmp_name:
        tmp = Path(tmp_name)
        try:
            clips = await hv._voice_lines(hparams, tmp, warnings) if voiced else []
        except video_voice.VoiceUnavailable as exc:
            warnings.append(f"No voiceover: {str(exc)[:300]} The lines stay as on-screen text, timed for reading.")
            plan, clips = silent_plan(plan), []
        plan, review = video_critic.prepare(plan)
        timing, duration = schedule(plan, clips)
        if duration > 180:
            return {"status": "error", "error": f"The plan runs {duration}s, over the 180 s limit; cut scenes or lines."}

        music_doc = params.music_doc
        if params.music_prompt and not music_doc:
            from .music_tool import MusicParams, compose_music_handler

            song = await compose_music_handler(MusicParams(prompt=params.music_prompt, title=params.title + " music",
                                                           duration_seconds=min(max(duration + 1.5, 10), 300),
                                                           instrumental=True, userId=params.userId))
            if song.get("status") == "success":
                music_doc = song["audioDoc"]
            else:
                warnings.append(f"Music was not composed ({song.get('error', 'unknown error')}); the video has no music.")

        bad_images = [s.image for s in plan.scenes if s.image and not resolve_image(s.image)]
        if bad_images:
            warnings.append(f"Images not found or not allowed: {bad_images[:3]} (use https URLs or Hina documents).")
        html = compile_plan(plan, timing, ASPECTS[params.aspect], captions=params.captions and bool(clips),
                            resolve_image=resolve_image)
        render = hv.HtmlVideoParams(
            title=params.title, html=html, duration_seconds=max(duration, 0.5), fps=params.fps,
            aspect=params.aspect, draft=params.draft, voiceover=[{"text": c.text} for c in clips],
            music_doc=music_doc, music_volume=params.music_volume,
            sfx=auto_effects(plan, timing) if params.sound_effects else [],
            captions=params.captions, caption_style=params.caption_style, auto_duration=True,
            preview=params.preview, userId=params.userId,
        )
        try:
            result = await hv.render_html_video_handler(render, clips=clips)
        except RenderError as exc:
            return {"status": "error", "error": str(exc)}
    if result.get("status") == "success" and not result.get("preview") and not clips and params.captions \
            and "subtitlesUrl" not in result:
        # Silent video: the lines are on screen; still hand over a subtitle file for players and uploads.
        pages = hv.text_pages([(t["start"], t["end"], s.say) for s, t in zip(plan.scenes, timing) if s.say])
        if pages:
            try:
                from .pdf_generate import _sanitize_slug

                result.update(hv.write_subtitles(pages, _sanitize_slug(params.title) or "hina-video", params.userId))
            except Exception as exc:  # noqa: BLE001 - the video is done; the .srt is extra
                warnings.append(f"Subtitle file not written: {type(exc).__name__}: {str(exc)[:200]}")
    if result.get("status") == "success":
        video = next(DOCS_DIR.glob(f"{result.get('docId')}_*.mp4"), None)
        if video is not None:
            try:
                video_critic.inspect_video(video, _ffmpeg(), review)
            except Exception as exc:  # noqa: BLE001 - the check must never cost the video
                review.add("unchecked", 0, f"Frame check skipped: {type(exc).__name__}")
        result["review"] = review.as_dict()
        result["warnings"] = warnings + result.get("warnings", [])
        result["scenes"] = [{"type": s.type, "start": t["start"], "end": t["end"]} for s, t in zip(plan.scenes, timing)]
        result["musicDoc"] = music_doc
    elif warnings:
        result["warnings"] = warnings
    return result


registry.register(ToolDefinition(
    name="make_video",
    display_name="Make a Video",
    description=(
        "Make a finished video (voiceover, captions, music, sound effects, animated scenes) from a short scene plan. "
        "Best choice for explainers, promos, product videos, stories, lists, stats and social clips. You only write "
        "the plan; Hina builds the animation. plan = {scenes:[...], theme, background, transition, brand?}. "
        "Each scene: {type, say?: voiceover line, ...fields}. Types and their fields: "
        "title{title, subtitle?, text?=kicker}; kinetic{text? (defaults to say), big words that land on the voice}; "
        "list{title?, items:[label strings or {label, icon}]}; stat{value number, prefix?, suffix?, label}; "
        "chart{title?, items:[{label, value}]}; quote{text, author?}; icons{title?, items:[{icon emoji, label}]}; "
        "image{image https URL or Hina document, title?}; character{text? speech bubble, mood happy|excited|calm|"
        "thinking|surprised} (a 2D mascot that talks with lip-sync); compare{title?, left:{title, items}, right:{title, items}}; "
        "steps{title?, items:[labels]}; outro{title, subtitle?, cta?}; "
        "cinematic{title, text?=kicker, subtitle?, image? (else a painted world), setting mountains|city|forest|beach|desert|"
        "space, time day|sunset|night|dawn, camera push|pull|pan-left|pan-right|rise|still, align low|center} (a film title "
        "shot); animation{setting, time, action walk|run|wave|jump|talk|sit, camera?, actor mascot|none, title?, text? "
        "bubble} (a 2D animated scene: a character in a layered world with parallax). For film-style videos set "
        "plan.look='cinematic' and theme='cinema' (letterbox, grade, grain, light leaks). "
        "A scene without `say` lasts `seconds` (default 3). "
        "Name list/icon/step items with words the line says, so each item pops in exactly when it is spoken. "
        "Themes: " + ", ".join(THEMES) + ". Backgrounds: " + ", ".join(BACKGROUNDS) + ". Transitions: "
        + ", ".join(TRANSITIONS) + ". Scene types: " + ", ".join(SCENE_TYPES) + ". "
        "Keep lines short and spoken (8-20 words). 5-9 scenes is a good 30-60 s video. Use aspect 9:16 for Reels/"
        "TikTok/Shorts. music_prompt composes an original track (paid, asks approval); music_doc reuses one. "
        "Check the returned review (score, issues), warnings and audio.speechCheck, then fix the plan and call "
        "again if the score is under 85 or an issue names something you can fix. For long or important videos, call with preview=true first: the user sees it play live in seconds, then render with preview=false. The result's subtitlesUrl is a "
        ".srt of the lines (also for silent videos); share it with the video."
    ),
    parameters={
        "title": {"type": "string", "description": "Video title, used for the file name"},
        "plan": {"type": "object", "description": "{scenes:[{type, say?, ...}], theme?, background?, transition?, brand?, look?}"},
        "aspect": {"type": "string", "description": "16:9, 9:16, 1:1 or 4:5"},
        "voice": {"type": "string", "description": "hina or hiro (ElevenLabs, else Fish Audio, else Deepgram), or an ElevenLabs voice id"},
        "music_prompt": {"type": "string", "description": "Describe the music to compose (paid)"},
        "music_doc": {"type": "string", "description": "Existing music file in Hina's documents"},
        "sound_effects": {"type": "boolean", "description": "Automatic sound design (default on)"},
        "captions": {"type": "boolean", "description": "Word-synced captions (default on)"},
        "caption_style": {"type": "string", "description": "bold, clean or karaoke"},
        "draft": {"type": "boolean", "description": "Fast lower-resolution preview"},
        "preview": {"type": "boolean", "description": "Live in-browser preview with sound in seconds; no MP4 yet"},
    },
    required_parameters=["plan"],
    requires_confirmation=False,
    risk_level="low",
    risk_tier=2,
    is_long_running=True,
    is_concurrency_safe=False,
    timeout_seconds=600,
    audit_category="media",
    voice_aliases=["make a video", "create a video", "explainer video", "promo video", "video about"],
), make_video_handler)
