"""Agent tool: turn a model-written HTML animation into a real MP4 file."""

from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..creative.html_video import ASPECTS, HtmlVideoSpec, RenderError, render_html_video
from .pdf_generate import DOCS_DIR, _sanitize_slug
from .registry import ToolDefinition, registry

POSTER_DIR = DOCS_DIR / "posters"


class HtmlVideoParams(BaseModel):
    model_config = {"extra": "ignore"}
    title: str = Field(default="Motion video", max_length=120)
    html: str = Field(..., description="Full HTML document or body fragment for the composition")
    duration_seconds: float = Field(default=10, ge=0.5, le=180)
    fps: Literal[24, 25, 30, 60] = 30
    aspect: Literal["16:9", "9:16", "1:1", "4:5"] = "16:9"
    draft: bool = False
    audio_doc: Optional[str] = Field(default=None, description="File name of an audio file in Hina's documents folder")
    userId: str = "default_user"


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


async def render_html_video_handler(params: HtmlVideoParams):
    doc_id = str(uuid.uuid4())
    slug = _sanitize_slug(params.title) or "motion-video"
    out_path = DOCS_DIR / f"{doc_id}_{slug}.mp4"
    POSTER_DIR.mkdir(parents=True, exist_ok=True)
    poster = POSTER_DIR / f"{doc_id}.jpg"
    try:
        spec = HtmlVideoSpec(html=params.html, duration=params.duration_seconds, fps=params.fps,
                             aspect=params.aspect, draft=params.draft,
                             audio_path=resolve_audio(params.audio_doc))
        result = await asyncio.to_thread(render_html_video, spec, out_path, poster_path=poster)
        from ..creative.assets.video_validation import validate_video

        try:
            await asyncio.to_thread(validate_video, out_path.read_bytes(), ".mp4")
        except ValueError as exc:
            if "requires ffprobe" not in str(exc):
                out_path.unlink(missing_ok=True)
                raise RenderError("The rendered file failed video validation: " + str(exc)) from exc
            result["warnings"].append("ffprobe missing: output was not decode-checked.")
    except RenderError as exc:
        return {"status": "error", "error": str(exc)}
    except Exception as exc:  # browser/ffmpeg crash: report it, never a raw 500
        out_path.unlink(missing_ok=True)
        return {"status": "error", "error": f"Render failed: {type(exc).__name__}: {str(exc)[:300]}"}

    filename = f"{slug}.mp4"
    meta = {"filename": filename, "title": params.title, "ownerId": params.userId,
            "aspect": params.aspect, "kind": "html-video"}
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
        "render_method": "local deterministic HTML frame capture",
    }


registry.register(ToolDefinition(
    name="render_html_video",
    display_name="Render Motion Graphics Video",
    description=(
        "Render ANY motion graphics, kinetic typography, animated explainer, data animation, title sequence, "
        "logo sting, game trailer-style or social video to a real MP4 by writing it as HTML. Write one complete "
        "HTML document sized for the frame (16:9 is 1920x1080, 9:16 is 1080x1920, 1:1 is 1080x1080, 4:5 is "
        "1080x1350). Animate with CSS @keyframes, element.animate(), or GSAP from a https CDN; the renderer seeks "
        "every animation to each frame, so timing is exact. requestAnimationFrame/canvas/three.js loops also work "
        "through a virtual clock. For hand-drawn frames define window.hinaSeek = t => {...} (t in seconds). "
        "Do not use setTimeout/setInterval for timing. Plan scenes as one timeline: big type, strong hierarchy, "
        "eased motion, 0.4-0.8 s transitions, every scene visible on screen. Use draft=true first for long or "
        "complex pieces, check the returned warnings (blank frames, JS errors), fix, then render final. "
        "Max 180 s and 3600 frames. Optional audio_doc names an audio file already in Hina's documents."
    ),
    parameters={
        "title": {"type": "string", "description": "Video title, used for the file name"},
        "html": {"type": "string", "description": "Complete HTML composition"},
        "duration_seconds": {"type": "number", "description": "Length in seconds (0.5-180)"},
        "fps": {"type": "integer", "description": "24, 25, 30 or 60; default 30"},
        "aspect": {"type": "string", "description": "One of " + ", ".join(ASPECTS)},
        "draft": {"type": "boolean", "description": "Fast lower-resolution preview render"},
        "audio_doc": {"type": "string", "description": "Optional audio file name in Hina's documents"},
    },
    required_parameters=["html", "duration_seconds"],
    requires_confirmation=False,
    risk_level="low",
    risk_tier=2,
    is_long_running=True,
    is_concurrency_safe=False,
    timeout_seconds=600,
    audit_category="media",
    voice_aliases=["make a video", "motion graphics", "render video", "animated video"],
), render_html_video_handler)
