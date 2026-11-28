"""Agent Tools for Native TrendClip Studio (Phases 59-92)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..tools.workspace_coding_tools import _resolve_inside_workspace, _resolve_workspace_root
from ..trendclip import (
    BatchSliceConfig,
    discover_youtube_trends,
    download_source_video,
    package_clip_folder,
    score_and_select_moments,
    slice_clips_batch,
    transcribe_media,
)
from ..trendclip.downloader import sanitize_project_slug
from .registry import RiskTier, ToolDefinition, ToolEffect, registry


class TrendclipDiscoverParams(BaseModel):
    model_config = {"extra": "ignore"}

    query: str = Field(..., min_length=1, max_length=240, description="Search query (e.g. 'GTA 6 trailer' or 'Gojo best moments').")
    max_results: int = Field(8, ge=1, le=20, description="Number of observable YouTube matches.")
    use_chrome_cookies: bool = Field(False, description="Optionally read signed-in Chrome YouTube cookies ephemerally.")


async def trendclip_discover_handler(params: TrendclipDiscoverParams) -> dict[str, Any]:
    return await discover_youtube_trends(
        params.query,
        max_results=params.max_results,
        use_chrome_cookies=params.use_chrome_cookies,
    )


registry.register(
    ToolDefinition(
        name="trendclip_discover",
        display_name="TrendClip: Discover Observable YouTube Trends",
        description="Search YouTube via yt-dlp returning observable view counts, durations, publish dates, and explainable highlight scores.",
        parameters={
            "query": {"type": "string", "description": "Search topic (e.g. 'GTA 6', 'Gojo best moments')."},
            "max_results": {"type": "integer", "description": "Max search results (1..20)."},
            "use_chrome_cookies": {"type": "boolean", "description": "Use signed-in Chrome YouTube session ephemerally."},
        },
        required_parameters=["query"],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_2_EXTERNAL,
        risk_level="medium",
        tool_effect=ToolEffect.EXTERNAL_NETWORK,
    ),
    trendclip_discover_handler,
)


class TrendclipBatchSliceParams(BaseModel):
    model_config = {"extra": "ignore"}

    source_path: str | None = Field(None, max_length=500, description="Existing local MP4 path inside workspace root.")
    url: str | None = Field(None, max_length=500, description="Optional YouTube URL to download before slicing.")
    query: str = Field("", max_length=240, description="Topic or theme label for folder & manifest.")
    output_folder: str = Field(..., min_length=1, max_length=240, description="Output folder inside workspace root (e.g. 'GTA6_Best_Moments_Clips').")
    clip_count: int = Field(12, ge=1, le=30, description="Number of highlight clips to generate.")
    clip_duration_s: float = Field(20.0, ge=5.0, le=60.0, description="Target duration per clip in seconds.")
    aspect_ratio: Literal["16:9", "9:16"] = Field("16:9", description="16:9 Universal 1080p or 9:16 Vertical Shorts.")
    reframe_mode: Literal["crop", "pillarbox"] = Field("crop", description="9:16 crop or blurred pillarbox overlay.")
    burn_captions: bool = Field(False, description="Burn transcribed/subtitle captions onto clips.")
    normalize_audio: bool = Field(True, description="Apply -14 LUFS loudness normalization.")
    use_chrome_cookies: bool = Field(False, description="Pass signed-in Chrome YouTube session ephemerally during download.")
    session_id: str = Field("default", max_length=120)
    workspace_root: str | None = Field(None, max_length=500)


async def trendclip_batch_slice_handler(params: TrendclipBatchSliceParams) -> dict[str, Any]:
    root = _resolve_workspace_root(params.workspace_root)
    out_dir = _resolve_inside_workspace(root, params.output_folder)
    proj_slug = sanitize_project_slug(params.output_folder)

    src_file: Path | None = None
    if params.source_path:
        src_file = _resolve_inside_workspace(root, params.source_path)
    elif params.url:
        dl = await download_source_video(
            params.url,
            out_dir.parent / f"{proj_slug}_source_media",
            source_basename=proj_slug,
            use_chrome_cookies=params.use_chrome_cookies,
        )
        if not dl.get("ok"):
            return dl
        src_file = Path(dl["source_path"])

    if not src_file or not src_file.is_file():
        return {"ok": False, "status": "error", "code": "SOURCE_MISSING", "error": "Provide a valid local source_path or downloadable url."}

    transcript = transcribe_media(src_file)
    moments = score_and_select_moments(
        src_file,
        segments=transcript.get("segments", []),
        clip_duration_s=params.clip_duration_s,
        target_clips=params.clip_count,
        duration_seconds=transcript.get("duration_seconds"),
    )
    if not moments:
        return {"ok": False, "status": "error", "code": "NO_MOMENTS", "error": "Could not extract highlight windows from video."}

    cfg = BatchSliceConfig(
        aspect_ratio=params.aspect_ratio,
        reframe_mode=params.reframe_mode,
        normalize_audio=params.normalize_audio,
        burn_captions=params.burn_captions,
    )
    sliced = await slice_clips_batch(
        src_file,
        out_dir,
        moments,
        config=cfg,
        segments=transcript.get("segments", []),
        clip_prefix=proj_slug,
    )
    if not sliced.get("ok"):
        return {"status": "error", **sliced}

    pkg = package_clip_folder(
        output_dir=out_dir,
        project_name=params.output_folder,
        query=params.query or params.output_folder,
        source_path=src_file,
        clips=sliced["clips"],
        workspace_root=root,
        session_id=params.session_id,
    )
    return {
        "status": "success",
        "ok": True,
        "output_dir": str(out_dir.resolve()),
        "source_video": str(src_file.resolve()),
        "rendered_count": sliced["rendered_count"],
        "index_path": pkg["index_path"],
        "manifest_path": pkg["manifest_path"],
        "clips": sliced["clips"],
    }


registry.register(
    ToolDefinition(
        name="trendclip_batch_slice",
        display_name="TrendClip: Download, Transcribe, Score & Batch-Slice Clips",
        description="End-to-end deterministic FFmpeg pipeline: downloads (optional Chrome session) or reads source MP4, transcribes/scores highlights, exports 1080p 16:9 or 9:16 vertical clips, and writes CLIPS_INDEX.md + clips_manifest.json.",
        parameters={
            "source_path": {"type": "string", "description": "Local MP4 path inside workspace root."},
            "url": {"type": "string", "description": "YouTube/media URL to download retaining *_source.mp4."},
            "query": {"type": "string", "description": "Theme label for index & manifest."},
            "output_folder": {"type": "string", "description": "Output folder relative to workspace root."},
            "clip_count": {"type": "integer", "description": "Number of clips to export (default 12)."},
            "clip_duration_s": {"type": "number", "description": "Duration per clip in seconds (default 20)."},
            "aspect_ratio": {"type": "string", "enum": ["16:9", "9:16"], "description": "16:9 1080p or 9:16 Shorts."},
            "reframe_mode": {"type": "string", "enum": ["crop", "pillarbox"], "description": "Vertical framing style."},
            "burn_captions": {"type": "boolean", "description": "Burn transcript captions."},
            "normalize_audio": {"type": "boolean", "description": "Normalize to -14 LUFS."},
            "use_chrome_cookies": {"type": "boolean", "description": "Read Chrome cookies ephemerally during download."},
            "session_id": {"type": "string", "description": "Continuity session ID."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["output_folder"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        is_long_running=True,
        timeout_seconds=600.0,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="medium",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
    ),
    trendclip_batch_slice_handler,
)
