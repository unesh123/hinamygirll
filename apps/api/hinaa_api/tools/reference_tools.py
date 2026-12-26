"""HINA One-Brain tool for reference video style analysis (`reference_analyze`)."""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel, Field

from ..media.reference_analyzer import analyze_reference_video
from .registry import RiskTier, ToolDefinition, ToolEffect, registry


class ReferenceAnalyzeParams(BaseModel):
    asset_id: str | None = Field(None, max_length=120, description="Uploaded video creative asset_id.")
    file_path: str | None = Field(None, max_length=500, description="Optional confined video file path.")
    scene_threshold: float = Field(0.28, ge=0.1, le=0.8, description="FFmpeg scene-cut sensitivity (0.1..0.8).")
    sample_count: int = Field(24, ge=4, le=120, description="Number of frames sampled for palette, motion, and polarity.")
    tenant_id: str = Field("default_tenant", max_length=120)


async def reference_analyze_handler(params: ReferenceAnalyzeParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = ReferenceAnalyzeParams.model_validate(params)
    return await asyncio.to_thread(
        analyze_reference_video,
        asset_id=params.asset_id,
        file_path=params.file_path,
        scene_threshold=params.scene_threshold,
        sample_count=params.sample_count,
        tenant_id=params.tenant_id,
    )


registry.register(
    ToolDefinition(
        name="reference_analyze",
        display_name="Reference Video: Analyze Style & Pacing",
        description=(
            "Extract cut timestamps, shot lengths, pacing, motion energy curve, dominant color palette, "
            "brightness polarity, letterbox detection, and suggested Remotion grade/accent from a reference video. "
            "Pass the returned profile into remotion_plan_shots(reference_style=...) to match the reference style."
        ),
        parameters={
            "asset_id": {"type": "string", "description": "Uploaded reference video asset_id."},
            "file_path": {"type": "string", "description": "Optional confined reference video path."},
            "scene_threshold": {"type": "number", "description": "FFmpeg scene-cut threshold (0.1..0.8, default 0.28)."},
            "sample_count": {"type": "integer", "description": "Frames to sample (4..48, default 24)."},
        },
        required_parameters=[],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="media",
        is_long_running=True,
        timeout_seconds=120,
    ),
    reference_analyze_handler,
)
