"""Agent tool: a reel from a short scene list, with sound, checked before it is shown.

render_reel is the fast path for reels, promos, explainers and motion graphics.
The model picks scenes from the motion kit (title, kinetic text, bullets, stat,
quote, split, image, outro) and the harness does the rest: layout, text fitting,
transitions, a camera push, sound effects on every cut, voice-timed scenes,
captions, loudness, and a critic score. render_html_video stays for one-off
effects the kit does not have.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..creative import soundtrack as st
from ..creative.html_video import _ffmpeg, RenderError
from ..creative.reel import critic
from ..creative.reel.spec import THEMES, ReelSpec, Scene, compile_reel
from .html_video_tool import HtmlVideoParams, SfxCue, VoiceLine, render_html_video_handler
from .pdf_generate import DOCS_DIR
from .registry import ToolDefinition, registry

CUT_SOUND = {"whip": "whoosh", "zoom": "whoosh", "wipe": "whoosh", "glitch": "glitch", "fade": None, "cut": None}


class ReelParams(BaseModel):
    model_config = {"extra": "ignore"}
    title: str = Field(default="Reel", max_length=120)
    aspect: Literal["16:9", "9:16", "1:1", "4:5"] = "9:16"
    fps: Literal[24, 25, 30, 60] = 30
    theme: str = "neon"
    accent: Optional[str] = None
    scenes: list[Scene] = Field(..., min_length=1, max_length=14)
    voiceover: list[VoiceLine] = Field(default_factory=list, max_length=40)
    voice: str = "hina"
    music_doc: Optional[str] = None
    music_volume: float = Field(default=0.3, ge=0, le=1)
    sfx: list[SfxCue] = Field(default_factory=list, max_length=40)
    auto_sfx: bool = True
    captions: Optional[bool] = None
    caption_style: Literal["bold", "clean", "karaoke"] = "bold"
    draft: bool = False
    userId: str = "default_user"


def auto_effects(spec: ReelSpec) -> list[SfxCue]:
    """A sound on every cut and a hit on every stat, timed to the scene starts."""
    cues: list[SfxCue] = []
    anchored = any(s.line is not None for s in spec.scenes)
    t = 0.0
    for i, scene in enumerate(spec.scenes):
        sound = CUT_SOUND.get(scene.transition) if i else None
        if sound and sound in st.BUILTIN_SFX:
            if scene.line is not None:
                cues.append(SfxCue(sound=sound, line=scene.line, offset=-0.15, volume=0.6))
            elif not anchored:
                cues.append(SfxCue(sound=sound, at=max(0.0, t - 0.1), volume=0.6))
        if scene.type == "stat" and "impact" in st.BUILTIN_SFX:
            if scene.line is not None:
                cues.append(SfxCue(sound="impact", line=scene.line, offset=1.2, volume=0.7))
            elif not anchored:
                cues.append(SfxCue(sound="impact", at=t + 1.3, volume=0.7))
        t += scene.duration
    return cues


def _video_path(doc_id: str) -> Optional[Path]:
    return next(iter(sorted(DOCS_DIR.glob(f"{doc_id}_*.mp4"))), None)


async def render_reel_handler(params: ReelParams):
    if params.theme not in THEMES:
        return {"status": "error", "error": f"Unknown theme {params.theme!r}. Themes: {', '.join(THEMES)}."}
    try:
        spec = ReelSpec(title=params.title, aspect=params.aspect, fps=params.fps, theme=params.theme,
                        accent=params.accent, scenes=params.scenes)
    except ValueError as exc:
        return {"status": "error", "error": f"Invalid reel: {exc}"}
    spec, review = critic.prepare(spec, voiced=bool(params.voiceover))
    sfx = list(params.sfx) + (auto_effects(spec) if params.auto_sfx else [])
    video_params = HtmlVideoParams(
        title=params.title, html=compile_reel(spec), duration_seconds=min(spec.duration, 180),
        fps=params.fps, aspect=params.aspect, draft=params.draft, voiceover=params.voiceover,
        voice=params.voice, music_doc=params.music_doc, music_volume=params.music_volume,
        sfx=sfx[:40], captions=params.captions, caption_style=params.caption_style, userId=params.userId,
    )
    result = await render_html_video_handler(video_params)
    if result.get("status") != "success":
        return {**result, "reel": review.as_dict()}
    path = _video_path(result["docId"])
    if path is not None:
        try:
            await asyncio.to_thread(critic.inspect_video, path, _ffmpeg(), review)
        except (RenderError, OSError, ValueError) as exc:
            review.add("unchecked", 0, f"Video check skipped: {exc}")
    result["reel"] = {**review.as_dict(), "scenes": len(spec.scenes), "theme": spec.theme,
                      "spec": spec.model_dump(exclude_none=True)}
    result["render_method"] = "Hina motion kit (ReelSpec), local deterministic frame capture"
    return result


registry.register(ToolDefinition(
    name="render_reel",
    display_name="Make a Reel",
    description=(
        "Make a reel, promo, explainer, title or motion-graphics video as a real MP4 with sound, fast. Give a short "
        "list of scenes; the motion kit does layout, text fitting, transitions, camera moves, captions and a sound on "
        "every cut, then a critic scores the result. No API key, no cloud video model.\n"
        "scenes: [{type, text, duration?, line?, transition?, effect?, emphasis?, ...}] where type is title (text, "
        "kicker?, subtitle?), kinetic (text, effect pop|rise|type|slide), bullets (text, items[<=4]), stat (value, "
        "prefix?, suffix?, label, ring 0-100?), quote (text, author?), split (left, leftText, right, rightText), image "
        "(image https URL, text?) or outro (text, subtitle as the call to action). transition: whip|zoom|glitch|wipe|"
        "fade|cut. emphasis: words to colour. Hook in scene 1 under 9 words. With a voiceover, give each scene "
        "`line` (0-based voiceover line) so it starts on that line. themes: " + ", ".join(THEMES) + ". aspect 9:16 "
        "for reels/shorts, 16:9 for YouTube. music_doc from compose_music. Report the critic score and its issues."
    ),
    parameters={
        "title": {"type": "string"},
        "aspect": {"type": "string", "enum": ["9:16", "16:9", "1:1", "4:5"]},
        "theme": {"type": "string", "enum": list(THEMES)},
        "accent": {"type": "string", "description": "Optional #rrggbb accent colour"},
        "scenes": {"type": "array", "items": {"type": "object"}, "description": "1-14 scenes, see description"},
        "voiceover": {"type": "array", "items": {"type": "object"}, "description": "[{text, voice?}] spoken lines"},
        "voice": {"type": "string", "description": "hina, hiro or an ElevenLabs voice id"},
        "music_doc": {"type": "string", "description": "Music file from compose_music"},
        "auto_sfx": {"type": "boolean", "description": "Sound on every cut (default true)"},
        "captions": {"type": "boolean"},
        "draft": {"type": "boolean", "description": "Faster lower-resolution preview"},
    },
    required_parameters=["scenes"],
    requires_confirmation=False,
    risk_level="low",
    risk_tier=2,
    is_long_running=True,
    is_concurrency_safe=False,
    timeout_seconds=600,
    audit_category="media",
    voice_aliases=["make a reel", "make a promo", "motion graphics reel", "instagram reel", "youtube short"],
), render_reel_handler)
