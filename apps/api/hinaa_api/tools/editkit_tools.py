"""Server-safe HINA tools wrapping the hardened EditKit deterministic editing engine."""
from __future__ import annotations

import asyncio
import hashlib
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ..creative.assets.manager import creative_asset_manager
from ..creative.models import CreativeOperation
from ..errors import HinaaError
from ..motion_studio.editkit_engine import (
    MEDIA_CLIP_EXTENSIONS,
    AUDIO_EXTENSIONS,
    analyze_media,
    compile_timeline,
    probe_media,
    qc_video,
    render_timeline,
    resolve_output_path,
    resolve_workspace_media,
    timeline_stats,
    validate_timeline,
)
from ..motion_studio.reporting import build_render_receipt, summarize_receipt
from .registry import RiskTier, ToolDefinition, ToolEffect, registry
from .workspace_coding_tools import _resolve_workspace_root


class EditKitMediaParams(BaseModel):
    media_ref: str = Field(..., min_length=1, max_length=500, description="Workspace-relative media path or asset://<asset_id>.")
    workspace_root: str | None = Field(None, max_length=500)


class EditKitValidateParams(BaseModel):
    timeline_json: dict[str, Any] = Field(..., description="EditKit timeline JSON payload.")
    workspace_root: str | None = Field(None, max_length=500)


class EditKitRenderParams(BaseModel):
    timeline_json: dict[str, Any] = Field(..., description="Validated EditKit timeline JSON payload.")
    output_rel_path: str | None = Field(None, max_length=300, description="Optional workspace-relative .mp4 path under renders/ or output/.")
    use_segment_cache: bool = Field(True, description="Reuse content-hashed segment cache under workspace .hina/editkit_cache.")
    require_non_silent_audio: bool = Field(False, description="Require audible non-silent track in independent QC.")
    workspace_root: str | None = Field(None, max_length=500)
    userId: str = Field("default_user", max_length=120)


class EditKitQcParams(BaseModel):
    video_ref: str = Field(..., min_length=1, max_length=500, description="Workspace-relative .mp4 path or asset://<asset_id>.")
    timeline_json: dict[str, Any] | None = Field(None, description="Optional EditKit timeline JSON to verify cut alignment and text safe margins.")
    require_non_silent_audio: bool = Field(False, description="Fail QC if audio track is silent.")
    workspace_root: str | None = Field(None, max_length=500)


async def editkit_probe_handler(params: EditKitMediaParams) -> dict[str, Any]:
    ws_root = _resolve_workspace_root(params.workspace_root)
    media_path = resolve_workspace_media(
        params.media_ref, ws_root, allowed_exts=MEDIA_CLIP_EXTENSIONS + AUDIO_EXTENSIONS
    )
    info = await asyncio.to_thread(probe_media, media_path)
    return {"status": "success", "probe": info}


async def editkit_analyze_handler(params: EditKitMediaParams) -> dict[str, Any]:
    ws_root = _resolve_workspace_root(params.workspace_root)
    media_path = resolve_workspace_media(
        params.media_ref, ws_root, allowed_exts=MEDIA_CLIP_EXTENSIONS + AUDIO_EXTENSIONS
    )
    report = await asyncio.to_thread(analyze_media, media_path)
    return {"status": "success", **report}


async def editkit_validate_timeline_handler(params: EditKitValidateParams) -> dict[str, Any]:
    ws_root = _resolve_workspace_root(params.workspace_root)
    errors = validate_timeline(params.timeline_json, ws_root)
    if errors:
        return {"status": "error", "valid": False, "errors": errors}
    tl = compile_timeline(params.timeline_json, ws_root)
    return {"status": "success", "valid": True, "stats": timeline_stats(tl)}


async def editkit_render_handler(params: EditKitRenderParams) -> dict[str, Any]:
    ws_root = _resolve_workspace_root(params.workspace_root)
    tl = compile_timeline(params.timeline_json, ws_root)

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", tl.title.lower()).strip("_")[:36] or "editkit_reel"
    rel_out = (params.output_rel_path or "").strip() or f".hina/renders/{slug}_{uuid.uuid4().hex[:8]}.mp4"
    out_path = resolve_output_path(rel_out, ws_root, allowed_exts=(".mp4",))
    cache_dir = (ws_root / ".hina" / "editkit_cache").resolve() if params.use_segment_cache else None

    rendered = await asyncio.to_thread(render_timeline, tl, out_path, cache_dir=cache_dir)
    qc_report = await asyncio.to_thread(
        qc_video, out_path, tl, require_non_silent_audio=params.require_non_silent_audio
    )

    mp4_bytes = out_path.read_bytes()
    meta = await asyncio.to_thread(
        creative_asset_manager.store_asset,
        data=mp4_bytes,
        filename=out_path.name,
        operation=CreativeOperation.TIMELINE_EXPORT,
        provider="hina_editkit_ffmpeg",
        model_version="1.0-hardened",
        tenant_id="default_tenant",
        user_id=params.userId or "default_user",
        prompt=tl.title,
        duration_seconds=float(rendered["probe"].get("duration") or tl.duration),
        fps=float(rendered["probe"].get("fps") or tl.fps),
    )

    download_url = f"/v1/creative/assets/{meta.asset_id}/download"
    stored_path = creative_asset_manager.get_asset_path(meta.asset_id, "default_tenant")
    probe = rendered["probe"]
    loud = probe.get("loudness") or {}
    loudnorm_dict = None
    if loud.get("integrated_lufs") is not None:
        loudnorm_dict = {
            "integrated_lufs": loud["integrated_lufs"],
            "true_peak_db": loud.get("true_peak_dbfs"),
            "lra_lu": loud.get("lra"),
            "target_lufs": -14.0,
        }
    ffprobe_streams: list[dict[str, Any]] = []
    if probe.get("has_video"):
        ffprobe_streams.append({"codec_type": "video", "codec_name": probe.get("codec")})
    if probe.get("has_audio"):
        ffprobe_streams.append({
            "codec_type": "audio",
            "codec_name": probe.get("audio_codec"),
            "sample_rate": probe.get("sample_rate"),
        })
    receipt = build_render_receipt(
        renderer="hina_editkit_ffmpeg",
        probe={
            "width": probe.get("width") or tl.width,
            "height": probe.get("height") or tl.height,
            "fps": probe.get("fps") or tl.fps,
            "duration_sec": probe.get("duration") or tl.duration,
            "video_codec": probe.get("codec") or "h264",
            "audio_codec": probe.get("audio_codec"),
            "audio_channels": probe.get("channels") or 0,
            "size_bytes": len(mp4_bytes),
            "checksum_sha256": hashlib.sha256(mp4_bytes).hexdigest(),
            "loudnorm": loudnorm_dict,
            "ffprobe_output": {"streams": ffprobe_streams} if ffprobe_streams else None,
        },
        asset_id=meta.asset_id,
        mp4_path=str(stored_path or out_path),
        download_url=download_url,
        frame_count=max(2, int(round(tl.duration * tl.fps))),
        audio_source_kind="file" if rendered.get("has_designed_audio") else "none",
        warnings=list(qc_report.get("warnings") or []),
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    if not qc_report["pass"]:
        raise HinaaError(
            "EDITKIT_QC_FAILED",
            f"Rendered EditKit video failed hard QC: {', '.join(qc_report['hard_failures'])}",
            422,
            True,
        )

    return {
        "status": "success",
        "asset_id": meta.asset_id,
        "download_url": download_url,
        "url": download_url,
        "mime_type": "video/mp4",
        "stats": timeline_stats(tl),
        "segment_cache_hits": rendered["segment_cache_hits"],
        "qc": qc_report,
        "receipt": receipt.model_dump(mode="json"),
        "summary": summarize_receipt(receipt),
    }


async def editkit_qc_handler(params: EditKitQcParams) -> dict[str, Any]:
    ws_root = _resolve_workspace_root(params.workspace_root)
    video_path = resolve_workspace_media(params.video_ref, ws_root, allowed_exts=(".mp4", ".mov", ".webm", ".mkv"))
    tl = compile_timeline(params.timeline_json, ws_root) if params.timeline_json is not None else None
    report = await asyncio.to_thread(
        qc_video, video_path, tl, require_non_silent_audio=params.require_non_silent_audio
    )
    return {"status": "success" if report["pass"] else "error", **report}


registry.register(
    ToolDefinition(
        name="editkit_probe",
        display_name="EditKit: Probe Media",
        description="Inspect duration, dimensions, fps, codec, audio channels, and EBU R128 loudness of workspace media or an asset://<id>.",
        parameters={
            "media_ref": {"type": "string", "description": "Workspace-relative path or asset://<asset_id>."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["media_ref"],
        is_read_only=True,
        is_concurrency_safe=True,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="media",
        timeout_seconds=60,
    ),
    editkit_probe_handler,
)

registry.register(
    ToolDefinition(
        name="editkit_analyze",
        display_name="EditKit: Analyze Shots & Beat Grid",
        description="Measure visual shot cuts, dominant palette, spectral-flux beat grid, drop, and energy curve for workspace media or asset://<id>.",
        parameters={
            "media_ref": {"type": "string", "description": "Workspace-relative path or asset://<asset_id>."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["media_ref"],
        is_read_only=True,
        is_concurrency_safe=True,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="media",
        timeout_seconds=120,
    ),
    editkit_analyze_handler,
)

registry.register(
    ToolDefinition(
        name="editkit_validate_timeline",
        display_name="EditKit: Validate Timeline",
        description="Validate an EditKit timeline JSON for workspace path containment, shot pacing, Devanagari-safe text bounds, and duration integrity.",
        parameters={
            "timeline_json": {"type": "object", "description": "EditKit timeline specification."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["timeline_json"],
        is_read_only=True,
        is_concurrency_safe=True,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="media",
        timeout_seconds=30,
    ),
    editkit_validate_timeline_handler,
)

registry.register(
    ToolDefinition(
        name="editkit_render",
        display_name="EditKit: Render Multi-Shot Edit",
        description="Deterministically render a validated EditKit timeline with motion, ASS typography, LUT/grade, SFX/music -14 LUFS mix, and hard QC gate.",
        parameters={
            "timeline_json": {"type": "object", "description": "EditKit timeline specification."},
            "output_rel_path": {"type": "string", "description": "Optional workspace-relative output .mp4 path."},
            "use_segment_cache": {"type": "boolean", "description": "Use content-hashed segment cache (default true)."},
            "require_non_silent_audio": {"type": "boolean", "description": "Fail QC if audio is silent."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["timeline_json"],
        is_read_only=False,
        is_concurrency_safe=False,
        is_long_running=True,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="medium",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
        audit_category="media",
        timeout_seconds=300,
    ),
    editkit_render_handler,
)

registry.register(
    ToolDefinition(
        name="editkit_qc",
        display_name="EditKit: Independent Video QC",
        description="Run fail-closed QC checks on a rendered MP4 (black/freeze segments, cut transitions, text margins, audio loudness/true peak).",
        parameters={
            "video_ref": {"type": "string", "description": "Workspace-relative path or asset://<asset_id>."},
            "timeline_json": {"type": "object", "description": "Optional EditKit timeline JSON."},
            "require_non_silent_audio": {"type": "boolean", "description": "Fail QC if audio track is silent."},
            "workspace_root": {"type": "string", "description": "Optional workspace root override."},
        },
        required_parameters=["video_ref"],
        is_read_only=True,
        is_concurrency_safe=True,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="media",
        timeout_seconds=120,
    ),
    editkit_qc_handler,
)
