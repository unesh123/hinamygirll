"""HINA One-Brain tools for Phase 4 Remotion Motion Graphics Studio & Beat-Synced Shot Director."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..errors import HinaaError
from ..media.reference_analyzer import analyze_reference_video
from ..music.pipeline import analyze_music_track
from ..remotion import direct_remotion_plan, get_remotion_capabilities, remotion_job_service, render_remotion_video
from ..remotion.self_review import critique_rendered_video, repair_spec_from_critique
from .registry import RiskTier, ToolDefinition, ToolEffect, registry


class RemotionPlanParams(BaseModel):
    brief: str = Field(..., min_length=1, max_length=4000, description="Creative brief or beat lines (e.g. 'HINA ZERO\\nKATANA SLICE\\nSTUDIO READY').")
    music_asset_id: str | None = Field(None, max_length=120, description="Optional Phase 3 music creative asset_id for beat/downbeat/drop synchronization.")
    music_path: str | None = Field(None, max_length=500, description="Optional confined audio path for beat analysis.")
    reference_asset_id: str | None = Field(None, max_length=120, description="Optional uploaded reference video asset_id to match cuts, pacing, palette, and text style.")
    reference_style: dict[str, Any] | None = Field(None, description="Optional pre-computed ReferenceStyleProfile dict from reference_analyze.")
    aspect: Literal["9:16", "16:9", "1:1"] | None = Field(None, description="Target aspect ratio: 9:16, 16:9, or 1:1.")
    width: int | None = Field(None, ge=160, le=3840)
    height: int | None = Field(None, ge=160, le=3840)
    duration_seconds: float | None = Field(None, ge=1.5, le=120.0)
    fps: int = Field(30, ge=24, le=60)
    grade: Literal["none", "tealOrange", "noir", "neon", "warmFilm"] | None = Field(None)
    transition_out: Literal["none", "flash", "lightLeak", "zoomThrough"] | None = Field(None)
    letterbox: bool = Field(False)
    use_llm_director: bool = Field(True, description="Use model-driven creative direction by default (falls back transparently with 'fallback plan' label if unavailable).")
    seed: str | None = Field(None, max_length=120, description="Optional deterministic seed; omit for fresh variation on every run.")
    userId: str = Field("default_user", max_length=120)


class RemotionRenderParams(BaseModel):
    title: str = Field("HINA Remotion Studio Reel", max_length=120, description="Human-readable output reel title.")
    creative_brief: str | None = Field(None, max_length=4000, description="Creative brief / headline lines for the shot director.")
    spec_json: dict[str, Any] | None = Field(None, description="Optional full RemotionVideoSpec JSON (if omitted, directed automatically from creative_brief + music).")
    events: list[dict[str, Any]] | None = Field(None, description="Optional beat-aligned SFX events when providing explicit spec_json.")
    music_asset_id: str | None = Field(None, max_length=120, description="Optional Phase 3 music creative asset_id.")
    music_path: str | None = Field(None, max_length=500, description="Optional confined path to soundtrack .mp3/.wav.")
    auto_music: bool = Field(True, description="Automatically synthesize a beat-matched Phase 3 track if no music_asset_id/music_path is given.")
    music_preset: str = Field("kinetic_pulse", max_length=40, description="Phase 3 DSP preset when auto_music=True.")
    aspect: Literal["9:16", "16:9", "1:1"] = Field("9:16")
    width: int | None = Field(None, ge=160, le=3840)
    height: int | None = Field(None, ge=160, le=3840)
    duration_seconds: float | None = Field(None, ge=1.5, le=120.0)
    fps: int = Field(30, ge=24, le=60)
    grade: Literal["none", "tealOrange", "noir", "neon", "warmFilm"] | None = Field(None)
    transition_out: Literal["none", "flash", "lightLeak", "zoomThrough"] | None = Field(None)
    letterbox: bool = Field(False)
    mode: Literal["preview", "final", "h265"] = Field("final", description="Render mode: preview (0.5x CRF 26 fast visual QC), final (1x CRF 16 H.264), or h265.")
    include_sfx: bool = Field(True, description="Place user-pack (assets/sfx/) or procedural SFX cues synced to cuts & impacts.")
    normalize_audio: bool = Field(True, description="Normalize output audio to -14 LUFS EBU R128 +faststart.")
    use_llm_director: bool = Field(True, description="Use LLM creative direction by default when spec_json is omitted.")
    seed: str | None = Field(None, max_length=120, description="Optional deterministic seed; omit for varied compositions.")
    background: bool = Field(False, description="Run render as an async background job returning job_id + SSE events URL (recommended for >=20s renders).")
    userId: str = Field("default_user", max_length=120)


async def remotion_plan_shots_handler(params: RemotionPlanParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = RemotionPlanParams.model_validate(params)
    music_info: dict[str, Any] | None = None
    if params.music_asset_id:
        music_info = await asyncio.to_thread(analyze_music_track, asset_id=params.music_asset_id)
    elif params.music_path:
        music_info = await asyncio.to_thread(analyze_music_track, file_path=params.music_path)

    ref_style = params.reference_style
    if ref_style is None and params.reference_asset_id:
        ref_style = await asyncio.to_thread(analyze_reference_video, asset_id=params.reference_asset_id)

    plan = await direct_remotion_plan(
        params.brief,
        music=music_info,
        aspect=params.aspect,
        width=params.width,
        height=params.height,
        duration_seconds=params.duration_seconds,
        fps=params.fps,
        grade=params.grade,
        transition_out=params.transition_out,
        letterbox=params.letterbox,
        use_llm_director=params.use_llm_director,
        seed=params.seed,
        reference_style=ref_style,
    )
    caps = get_remotion_capabilities()
    return {
        "status": "success",
        "capabilities": {
            "available": caps["available"],
            "components": caps["components"],
            "grades": caps["grades"],
            "transitions": caps["transitions"],
        },
        **plan,
    }


async def remotion_render_video_handler(params: RemotionRenderParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = RemotionRenderParams.model_validate(params)
    if not params.creative_brief and not params.spec_json and not params.title:
        raise HinaaError("MISSING_REMOTION_BRIEF", "Provide creative_brief or spec_json.", 400, False)
    if params.background:
        job = remotion_job_service.submit(
            params=params.model_dump(exclude={"background", "userId"}),
            user_id=params.userId,
        )
        return {"status": "queued", **job}
    return await render_remotion_video(
        title=params.title,
        creative_brief=params.creative_brief,
        spec_json=params.spec_json,
        events=params.events,
        music_asset_id=params.music_asset_id,
        music_path=params.music_path,
        auto_music=params.auto_music,
        music_preset=params.music_preset,
        aspect=params.aspect,
        width=params.width,
        height=params.height,
        duration_seconds=params.duration_seconds,
        fps=params.fps,
        grade=params.grade,
        transition_out=params.transition_out,
        letterbox=params.letterbox,
        mode=params.mode,
        include_sfx=params.include_sfx,
        normalize_audio=params.normalize_audio,
        use_llm_director=params.use_llm_director,
        user_id=params.userId,
        seed=params.seed,
    )


class RemotionJobIdParams(BaseModel):
    job_id: str = Field(..., min_length=3, max_length=120, description="Background Remotion render job ID.")


async def remotion_job_status_handler(params: RemotionJobIdParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = RemotionJobIdParams.model_validate(params)
    job = remotion_job_service.get(params.job_id)
    if job is None:
        raise HinaaError("REMOTION_JOB_NOT_FOUND", f"Remotion job {params.job_id!r} not found.", 404, False)
    return job


async def remotion_job_cancel_handler(params: RemotionJobIdParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = RemotionJobIdParams.model_validate(params)
    job = await remotion_job_service.cancel(params.job_id)
    if job is None:
        raise HinaaError("REMOTION_JOB_NOT_FOUND", f"Remotion job {params.job_id!r} not found.", 404, False)
    return job


async def remotion_job_resume_handler(params: RemotionJobIdParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = RemotionJobIdParams.model_validate(params)
    job = remotion_job_service.resume(params.job_id)
    if job is None:
        raise HinaaError("REMOTION_JOB_NOT_FOUND", f"Remotion job {params.job_id!r} not found.", 404, False)
    return job


registry.register(
    ToolDefinition(
        name="remotion_plan_shots",
        display_name="Remotion: Direct Beat-Synced Shot Plan",
        description=(
            "Create a validated multi-shot Remotion composition spec (KatanaSlice, KineticWords, AuraTitle, SpeedLinesHit, "
            "transitions, color grade, and SFX event timing) snapped to a Phase 3 music track's BPM, downbeats, and drops."
        ),
        parameters={
            "brief": {"type": "string", "description": "Creative brief or newline-separated title/beat words."},
            "music_asset_id": {"type": "string", "description": "Optional Phase 3 music creative asset_id for beat alignment."},
            "music_path": {"type": "string", "description": "Optional confined audio file path."},
            "aspect": {"type": "string", "description": "9:16, 16:9, or 1:1."},
            "width": {"type": "integer", "description": "Optional pixel width override."},
            "height": {"type": "integer", "description": "Optional pixel height override."},
            "duration_seconds": {"type": "number", "description": "Target duration in seconds (1.5..120)."},
            "fps": {"type": "integer", "description": "Frame rate: 24, 30, or 60."},
            "grade": {"type": "string", "description": "Color grade: tealOrange, noir, neon, warmFilm, none."},
            "transition_out": {"type": "string", "description": "Cut transition: flash, lightLeak, zoomThrough, none."},
            "letterbox": {"type": "boolean", "description": "Enable cinema letterbox bars."},
            "use_llm_director": {"type": "boolean", "description": "Use model-driven creative direction by default (falls back with 'fallback plan' label if unavailable)."},
            "seed": {"type": "string", "description": "Optional seed for deterministic plan replay; omit for varied direction."},
        },
        required_parameters=["brief"],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="media",
        is_long_running=True,
        timeout_seconds=180,
    ),
    remotion_plan_shots_handler,
)

registry.register(
    ToolDefinition(
        name="remotion_render_video",
        display_name="Remotion: Render Beat-Synced Studio MP4",
        description=(
            "Render a broadcast-grade Remotion H.264/H.265 MP4 with beat-locked KatanaSlice, KineticWords, SpeedLinesHit, "
            "AuraTitle, transitions, user-pack (assets/sfx/) or procedural SFX cues, uploaded/Phase 3 music, EBU R128 -14 LUFS loudness normalization, "
            "and FFprobe + visual storyboard QC (_vision_preview_path). Uses LLM creative direction by default (or explicit 'fallback plan' label on fallback)."
        ),
        parameters={
            "title": {"type": "string", "description": "Video output title."},
            "creative_brief": {"type": "string", "description": "Creative brief / typography beat copy."},
            "spec_json": {"type": "object", "description": "Optional full RemotionVideoSpec JSON override."},
            "events": {"type": "array", "description": "Optional beat-aligned SFX events for custom spec_json."},
            "music_asset_id": {"type": "string", "description": "User-uploaded or Phase 3 music asset_id (preferred over auto_music)."},
            "music_path": {"type": "string", "description": "Optional confined audio path."},
            "auto_music": {"type": "boolean", "description": "Synthesize a beat-matched Phase 3 track only when no music_asset_id/music_path is given."},
            "music_preset": {"type": "string", "description": "DSP preset: kinetic_pulse, melodic_piano, cinematic_strings, cyber_bass, lofi_chill, phonk_drift, minimal_clean."},
            "aspect": {"type": "string", "description": "Aspect ratio: 9:16, 16:9, or 1:1."},
            "width": {"type": "integer", "description": "Optional width override."},
            "height": {"type": "integer", "description": "Optional height override."},
            "duration_seconds": {"type": "number", "description": "Duration in seconds (1.5..120)."},
            "fps": {"type": "integer", "description": "Frame rate: 24, 30, or 60."},
            "grade": {"type": "string", "description": "Color grade: tealOrange, noir, neon, warmFilm, none."},
            "transition_out": {"type": "string", "description": "Shot transition: flash, lightLeak, zoomThrough, none."},
            "letterbox": {"type": "boolean", "description": "Optional cinema letterbox bars."},
            "mode": {"type": "string", "description": "preview (0.5x fast QC), final (1x CRF 16 H.264), or h265."},
            "include_sfx": {"type": "boolean", "description": "Mix beat-locked user-pack (assets/sfx/) or procedural SFX cues."},
            "normalize_audio": {"type": "boolean", "description": "Normalize final audio stream to -14 LUFS +faststart."},
            "use_llm_director": {"type": "boolean", "description": "Use model-driven LLM creative direction by default."},
            "seed": {"type": "string", "description": "Optional seed for reproducible composition; omit for fresh variation."},
            "background": {"type": "boolean", "description": "Queue render in background job runner and return job_id + SSE events URL immediately (use for >=20s renders)."},
        },
        required_parameters=[],
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
        audit_category="media",
        timeout_seconds=300,
        is_long_running=True,
        is_concurrency_safe=False,
    ),
    remotion_render_video_handler,
)

registry.register(
    ToolDefinition(
        name="remotion_job_status",
        display_name="Remotion: Get Background Render Job Status",
        description="Inspect progress, stage, result MP4 path, or error for a queued/running Remotion background render job.",
        parameters={"job_id": {"type": "string", "description": "Job ID returned by remotion_render_video(background=true) or /api/v1/remotion/jobs."}},
        required_parameters=["job_id"],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="media",
        timeout_seconds=15,
    ),
    remotion_job_status_handler,
)

registry.register(
    ToolDefinition(
        name="remotion_job_cancel",
        display_name="Remotion: Cancel Background Render Job",
        description="Cancel a queued or running Remotion background render job and terminate its active render process.",
        parameters={"job_id": {"type": "string", "description": "Job ID to cancel."}},
        required_parameters=["job_id"],
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
        audit_category="media",
        timeout_seconds=15,
    ),
    remotion_job_cancel_handler,
)

class RemotionCritiqueParams(BaseModel):
    mp4_path: str = Field(..., min_length=1, max_length=600, description="Path to rendered MP4 file to inspect.")
    spec_json: dict[str, Any] = Field(..., description="RemotionVideoSpec JSON used to render the video.")
    music_asset_id: str | None = Field(None, max_length=120, description="Optional music asset_id to measure beat-sync error.")
    reference_style: dict[str, Any] | None = Field(None, description="Optional ReferenceStyleProfile dict to score pacing/palette match.")
    round_num: int = Field(1, ge=1, le=5)
    suggest_repair: bool = Field(True, description="Return repaired_spec and repair_actions when issues are found.")


async def remotion_critique_video_handler(params: RemotionCritiqueParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = RemotionCritiqueParams.model_validate(params)
    music_info: dict[str, Any] | None = None
    if params.music_asset_id:
        music_info = await asyncio.to_thread(analyze_music_track, asset_id=params.music_asset_id)
    critique = await asyncio.to_thread(
        critique_rendered_video,
        params.mp4_path,
        params.spec_json,
        music=music_info,
        reference_style=params.reference_style,
        round_num=params.round_num,
    )
    out: dict[str, Any] = {"status": "ok", **critique}
    if params.suggest_repair and critique["issues"]:
        repaired, actions = repair_spec_from_critique(
            params.spec_json,
            critique["issues"],
            music=music_info,
            reference_style=params.reference_style,
        )
        out["repaired_spec"] = repaired
        out["repair_actions"] = actions
    return out


registry.register(
    ToolDefinition(
        name="remotion_critique_video",
        display_name="Remotion: Critique & Repair Rendered MP4",
        description=(
            "Inspect a rendered Remotion MP4 for resolution, fps, duration match, blank/low-contrast frames, "
            "beat-sync error (ms), and reference pacing/palette similarity. Optionally returns a repaired spec."
        ),
        parameters={
            "mp4_path": {"type": "string", "description": "Path to rendered MP4 file."},
            "spec_json": {"type": "object", "description": "RemotionVideoSpec JSON used to render."},
            "music_asset_id": {"type": "string", "description": "Optional music asset_id for beat-sync scoring."},
            "reference_style": {"type": "object", "description": "Optional ReferenceStyleProfile from reference_analyze."},
            "round_num": {"type": "integer", "description": "Critique round number (1..5)."},
            "suggest_repair": {"type": "boolean", "description": "Return repaired_spec and repair_actions when issues exist."},
        },
        required_parameters=["mp4_path", "spec_json"],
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
    remotion_critique_video_handler,
)

registry.register(
    ToolDefinition(
        name="remotion_job_resume",
        display_name="Remotion: Resume Background Render Job",
        description="Resume an interrupted, failed, or cancelled Remotion background render job using persisted job parameters.",
        parameters={"job_id": {"type": "string", "description": "Job ID to resume."}},
        required_parameters=["job_id"],
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
        audit_category="media",
        timeout_seconds=15,
    ),
    remotion_job_resume_handler,
)
