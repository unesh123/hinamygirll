"""Agent tool: compose an original song or instrumental with ElevenLabs Music.

The file lands in Hina's documents folder, so render_html_video can use it as a
soundtrack (audio_doc) and chat can play or download it. A song is a paid
generation, so the tool sits in PAID_TOOLS and every call waits for approval.
"""

from __future__ import annotations

import json
import uuid
from typing import Literal, Optional

import httpx
from pydantic import BaseModel, Field

from ..config import get_settings
from .pdf_generate import DOCS_DIR, _sanitize_slug
from .registry import ToolDefinition, registry

MUSIC_MODEL = "music_v2_5"


def _make_client() -> httpx.AsyncClient:
    """Replaced in tests with a MockTransport client."""
    return httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=15.0))


class MusicParams(BaseModel):
    model_config = {"extra": "ignore"}
    prompt: str = Field(..., min_length=3, max_length=4100)
    title: str = Field(default="Hina track", max_length=120)
    duration_seconds: float = Field(default=30, ge=3, le=300)
    instrumental: bool = True
    output_format: Literal["mp3_44100_128", "mp3_44100_192"] = "mp3_44100_128"
    userId: str = "default_user"


def _probe_seconds(path) -> Optional[float]:
    import shutil
    import subprocess

    probe = shutil.which("ffprobe")
    if not probe:
        return None
    try:
        out = subprocess.run([probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=15, check=True).stdout.strip()
        return round(float(out), 2)
    except Exception:
        return None


async def compose_music_handler(params: MusicParams):
    settings = get_settings()
    key = settings.elevenlabs_api_key.get_secret_value() if settings.elevenlabs_api_key else ""
    if not key:
        return {"status": "error", "error": "ELEVENLABS_API_KEY is not set, so Hina cannot compose music yet."}
    url = settings.elevenlabs_base_url.rstrip("/") + "/v1/music"
    body = {"prompt": params.prompt, "music_length_ms": int(params.duration_seconds * 1000),
            "model_id": MUSIC_MODEL, "force_instrumental": params.instrumental}
    client = _make_client()
    try:
        response = await client.post(url, params={"output_format": params.output_format}, json=body,
                                     headers={"xi-api-key": key, "Accept": "audio/mpeg"})
    except httpx.HTTPError as exc:
        return {"status": "error", "error": f"ElevenLabs Music request failed: {type(exc).__name__}"}
    finally:
        await client.aclose()
    if response.status_code != 200:
        detail = response.text[:300] if response.headers.get("content-type", "").startswith(("application/json", "text")) else ""
        hint = {401: " (key invalid or disabled)", 402: " (plan or credits do not cover music)",
                422: " (prompt or length rejected)", 429: " (rate limited; try again shortly)"}.get(response.status_code, "")
        return {"status": "error", "error": f"ElevenLabs Music returned HTTP {response.status_code}{hint}. {detail}".strip()}
    audio = response.content
    if len(audio) < 1024 or not (audio[:3] == b"ID3" or audio[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
        return {"status": "error", "error": "ElevenLabs returned something that is not an MP3; nothing was saved."}

    doc_id = str(uuid.uuid4())
    slug = _sanitize_slug(params.title) or "hina_track"
    path = DOCS_DIR / f"{doc_id}_{slug}.mp3"
    path.write_bytes(audio)
    filename = f"{slug}.mp3"
    (DOCS_DIR / f"{doc_id}.metadata.json").write_text(json.dumps(
        {"filename": filename, "title": params.title, "ownerId": params.userId, "kind": "music",
         "prompt": params.prompt, "model": MUSIC_MODEL}), encoding="utf-8")
    return {
        "status": "success", "format": "mp3", "docId": doc_id, "title": params.title, "filename": filename,
        "audioDoc": path.name,
        "downloadUrl": f"/api/v1/generated-docs/{doc_id}",
        "playUrl": f"/api/v1/generated-docs/{doc_id}?inline=true",
        "durationSeconds": _probe_seconds(path) or params.duration_seconds,
        "fileSizeBytes": len(audio), "model": MUSIC_MODEL, "instrumental": params.instrumental,
        "hint": "Pass audioDoc as audio_doc to render_html_video to use this as the soundtrack.",
    }


registry.register(ToolDefinition(
    name="compose_music",
    display_name="Compose Music",
    description=(
        "Compose an original song or instrumental (ElevenLabs Music) and save it as an MP3 in Hina's documents. "
        "Describe genre, mood, tempo/BPM, instruments, structure and, for vocals, the lyrics or theme and language "
        "(Nepali, Hindi and English work). instrumental=true for background music. 3-300 seconds. Paid: needs "
        "approval. For a video soundtrack, match duration_seconds to the video and pass the returned audioDoc to "
        "render_html_video as audio_doc."
    ),
    parameters={
        "prompt": {"type": "string", "description": "Genre, mood, tempo, instruments, structure, lyrics"},
        "title": {"type": "string", "description": "Track title for the file name"},
        "duration_seconds": {"type": "number", "description": "Length, 3-300 seconds"},
        "instrumental": {"type": "boolean", "description": "true = no vocals (default)"},
    },
    required_parameters=["prompt"],
    requires_confirmation=True, risk_level="medium", risk_tier=2,
    is_long_running=True, timeout_seconds=320, audit_category="media",
    voice_aliases=["make a song", "compose music", "background music", "make a beat"],
), compose_music_handler)
