"""HINA One-Brain tool for bespoke code-drawn short films (`custom_film_create`)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..custom_film import generate_and_render_custom_film
from .registry import RiskTier, ToolDefinition, ToolEffect, registry


class CustomFilmCreateParams(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=4000, description="Scene-by-scene description of the animated short film to draw in code (HTML5 Canvas/SVG).")
    output_mp4: str = Field(..., max_length=500, description="Output MP4 file path.")
    width: int = Field(540, ge=320, le=1920)
    height: int = Field(960, ge=320, le=1920)
    fps: int = Field(30, ge=12, le=60)
    duration_sec: float = Field(12.0, ge=3.0, le=60.0)
    audio_path: str | None = Field(None, max_length=500, description="Optional user audio/video source path to mux.")
    auto_music: bool = Field(True, description="Synthesize ambient/cinematic soundtrack when no audio_path is given.")
    music_preset: str = Field("cinematic_strings", max_length=48)


async def custom_film_create_handler(params: CustomFilmCreateParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = CustomFilmCreateParams.model_validate(params)
    return await generate_and_render_custom_film(
        prompt=params.prompt,
        output_mp4=params.output_mp4,
        width=params.width,
        height=params.height,
        fps=params.fps,
        duration_sec=params.duration_sec,
        audio_path=params.audio_path,
        auto_music=params.auto_music,
        music_preset=params.music_preset,
    )


registry.register(
    ToolDefinition(
        name="custom_film_create",
        display_name="Custom Film: Code-Drawn Animated Short Film",
        description=(
            "Create a brand-new, bespoke HTML5 Canvas/SVG illustrated animated short film (NOT text templates like KatanaSlice/AuraTitle). "
            "Generates original environment art, parallax depth, lighting, water/reflections, particles, silhouettes/characters, "
            "and camera motion rendered deterministically via Playwright/Chromium into a bt709 H.264 MP4 with audio."
        ),
        parameters={
            "prompt": {"type": "string"},
            "output_mp4": {"type": "string"},
            "width": {"type": "integer"},
            "height": {"type": "integer"},
            "fps": {"type": "integer"},
            "duration_sec": {"type": "number"},
            "audio_path": {"type": "string"},
            "auto_music": {"type": "boolean"},
            "music_preset": {"type": "string"},
        },
        required_parameters=["prompt", "output_mp4"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
        audit_category="media",
        is_long_running=True,
        timeout_seconds=600,
    ),
    custom_film_create_handler,
)
