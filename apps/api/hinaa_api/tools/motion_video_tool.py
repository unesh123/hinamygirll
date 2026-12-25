"""Local editable motion graphics exposed through Hina's creative job lifecycle."""
from __future__ import annotations

import asyncio
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from ..creative.assets.manager import creative_asset_manager
from ..creative.motion import MotionScene
from ..creative.motion_presets import PRESET_NAMES, apply_preset_sequence
from ..creative.models import CreativeJobSpec, CreativeOperation, JobState
from ..creative.jobs.service import creative_service
from .registry import RiskTier, ToolDefinition, ToolEffect, registry


class MotionVideoParams(BaseModel):
    title: str = Field(default="Motion video", max_length=120)
    aspect_ratio: str = Field(default="16:9", pattern=r"^(16:9|9:16|1:1)$")
    scenes: list[MotionScene] = Field(min_length=1, max_length=8)
    palette: str | None = Field(default=None, max_length=40)
    userId: str = "default_user"

    @model_validator(mode="before")
    @classmethod
    def _coerce_llm_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if not out.get("title"):
            out["title"] = out.get("prompt") or out.get("topic") or "Motion video"
        if not out.get("palette") and isinstance(out.get("theme"), str):
            out["palette"] = out["theme"]
        pal_accent: str | None = None
        if isinstance(out.get("palette"), str) and out["palette"].strip():
            from ..foundry.tokens import resolve_palette

            pal_accent = resolve_palette(out["palette"]).accent
        raw_scenes = out.get("scenes")
        if isinstance(raw_scenes, str) and raw_scenes.strip():
            raw_scenes = [{"title": s.strip()} for s in raw_scenes.splitlines() if s.strip()][:8]
        if isinstance(raw_scenes, list):
            allowed_keys = {"title", "subtitle", "label", "duration", "accent", "layout"}
            normalized: list[Any] = []
            for idx, item in enumerate(raw_scenes):
                if isinstance(item, str):
                    txt = item.strip()[:90]
                    if txt:
                        entry: dict[str, Any] = {"title": txt}
                        if pal_accent:
                            entry["accent"] = pal_accent
                        normalized.append(entry)
                    continue
                if not isinstance(item, dict):
                    normalized.append(item)
                    continue
                d = dict(item)
                # Reject explicit injection attempts while normalizing honest LLM key synonyms
                if "title" not in d or not str(d.get("title") or "").strip():
                    candidate = d.get("headline") or d.get("heading") or d.get("text") or d.get("name") or d.get("eyebrow") or f"Scene {idx + 1}"
                    d["title"] = str(candidate).strip()[:90] or f"Scene {idx + 1}"
                if "subtitle" not in d:
                    sub = d.get("description") or d.get("visual") or d.get("body") or d.get("caption") or d.get("subline")
                    if isinstance(sub, str):
                        d["subtitle"] = sub.strip()[:180]
                if "label" not in d and isinstance(d.get("eyebrow") or d.get("tag"), str):
                    d["label"] = str(d.get("eyebrow") or d.get("tag"))[:40]
                if "duration" not in d:
                    dur_alias = d.get("duration_seconds") or d.get("seconds") or d.get("dur")
                    if dur_alias is not None:
                        d["duration"] = dur_alias
                if pal_accent and "accent" not in d:
                    d["accent"] = pal_accent
                normalized.append({k: v for k, v in d.items() if k in allowed_keys})
            out["scenes"] = normalized
        from ..agent.hooks import apply_guards
        return apply_guards("create_motion_video", out)

    @field_validator("title", mode="before")
    @classmethod
    def _clamp_title(cls, value: object) -> str:
        raw = str(value or "").strip().splitlines()[0].strip() if value else ""
        if not raw:
            return "Motion video"
        return raw[:120].strip() or "Motion video"


async def create_motion_video_handler(params: MotionVideoParams):
    if sum(scene.duration for scene in params.scenes)>30:
        return {"status":"error","error":"Motion video must be at most 30 seconds."}
    width, height = {"16:9": (960, 540), "9:16": (540, 960), "1:1": (720, 720)}[params.aspect_ratio]
    spec = CreativeJobSpec(
        operation=CreativeOperation.TIMELINE_EXPORT, prompt=params.title,
        width=width, height=height, fps=24, aspect_ratio=params.aspect_ratio,
        duration_seconds=sum(s.duration for s in params.scenes),
        motion_scenes=params.scenes, user_id=params.userId,
    )
    job=await creative_service.submit_job(spec)
    try:
        async for _ in creative_service.stream_events(job.job_id,job.tenant_id):
            pass
    except asyncio.CancelledError:
        await creative_service.cancel_job(job.job_id,job.tenant_id)
        raise
    job=await creative_service.store.get_job(job.job_id)
    if job.state != JobState.COMPLETED or not job.output_assets:
        return {"status":"error","job_id":job.job_id,"error":job.error_reason or job.state.value}
    asset=job.output_assets[0]
    from ..motion_studio.reporting import build_render_receipt, summarize_receipt

    receipt = build_render_receipt(
        renderer="create_motion_video_local",
        probe={
            "width": asset.width or width,
            "height": asset.height or height,
            "fps": asset.fps or 24,
            "duration_sec": asset.duration_seconds or sum(s.duration for s in params.scenes),
            "video_codec": asset.codec or "h264",
            "size_bytes": asset.file_size_bytes or 0,
            "checksum_sha256": asset.sha256_hash or "",
        },
        asset_id=asset.asset_id,
        download_url=f"/v1/creative/assets/{asset.asset_id}/download",
        frame_count=max(2, int(round((asset.duration_seconds or 1.0) * (asset.fps or 24)))),
        audio_source_kind="none",
    )
    return {
        "status": "success",
        "job_id": job.job_id,
        "asset_id": asset.asset_id,
        "download_url": f"/v1/creative/assets/{asset.asset_id}/download",
        "duration_seconds": asset.duration_seconds,
        "width": asset.width,
        "height": asset.height,
        "editable_spec": spec.model_dump(mode="json"),
        "render_method": "local code-driven motion graphics",
        "receipt": receipt.model_dump(mode="json"),
        "summary": summarize_receipt(receipt),
    }


registry.register(ToolDefinition(
    name="create_motion_video",display_name="Create Motion Graphics",
    description="Render an explicitly requested animated explainer or title video locally as MP4. Plan 1–8 editable scenes, total at most 30 seconds. No realistic footage or cloud video model. Use concise titles and subtitles; choose helix, orbit, bars or steps layouts. Use 9:16 for phone reels, 1:1 for square, 16:9 for landscape.",
    parameters={"aspect_ratio":{"type":"string","enum":["16:9","9:16","1:1"]},"title":{"type":"string"},"scenes":{"type":"array","items":MotionScene.model_json_schema()}},
    required_parameters=["scenes"],requires_confirmation=False,risk_level="medium",
    timeout_seconds=180,is_long_running=True,is_concurrency_safe=False,max_retries=0,
),create_motion_video_handler)


class AnimateKeyframeMotionParams(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(default="HINAA Keyframe Motion", max_length=120)
    image_path: str | None = Field(default=None, max_length=500)
    asset_id: str | None = Field(default=None, max_length=120)
    presets: list[str] = Field(default_factory=lambda: ["dolly_in", "aura_farming"], min_length=1, max_length=6)
    duration_seconds: float = Field(default=5.0, ge=1.0, le=15.0)
    fps: int = Field(default=24, ge=12, le=30)
    width: int = Field(default=1080, ge=256, le=1920)
    height: int = Field(default=1920, ge=256, le=1920)
    intensity: float = Field(default=1.0, ge=0.1, le=2.0)
    ease: str = Field(default="cubic", pattern="^(linear|cubic|expo|sine)$")
    audio_preset: str = Field(default="melodic_piano", max_length=40)
    normalize_audio: bool = Field(default=True)
    workspace_root: str | None = Field(default=None, max_length=500)
    userId: str = "default_user"

    @field_validator("presets", mode="before")
    @classmethod
    def _validate_presets(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            raw = [v.strip().lower() for v in value.split(",") if v.strip()]
        elif isinstance(value, list):
            raw = [str(v).strip().lower() for v in value if str(v).strip()]
        else:
            raw = ["dolly_in", "aura_farming"]
        valid = [p for p in raw if p in PRESET_NAMES]
        if not valid:
            raise ValueError(f"Unknown preset(s). Valid options: {', '.join(PRESET_NAMES)}")
        return valid[:6]


def _render_keyframe_motion_sync(
    *,
    src_path: Path,
    presets: list[str],
    width: int,
    height: int,
    fps: int,
    duration_seconds: float,
    intensity: float,
    ease: str,
    audio_preset: str,
    normalize_audio: bool,
) -> tuple[bytes, dict[str, Any]]:
    from PIL import Image, ImageOps
    from .code_animation_tool import encode_frames_to_mp4_sync

    width = width if width % 2 == 0 else width + 1
    height = height if height % 2 == 0 else height + 1
    total_frames = max(2, int(round(duration_seconds * fps)))

    with Image.open(src_path) as im:
        base_img = ImageOps.fit(im.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)

    frames: list[Image.Image] = [base_img.copy() for _ in range(total_frames)]
    accents = [i / max(1, len(presets) + 1) for i in range(1, len(presets) + 1)]
    for p_name in presets:
        frames = apply_preset_sequence(
            frames,
            p_name,
            intensity=intensity,
            ease=ease,
            accent_progresses=accents,
        )

    with tempfile.TemporaryDirectory(prefix="hinaa_kf_motion_") as tmp:
        tmp_path = Path(tmp)
        frames_dir = tmp_path / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        for idx, frame in enumerate(frames):
            frame.save(frames_dir / f"frame_{idx:05d}.jpg", format="JPEG", quality=92)
        return encode_frames_to_mp4_sync(
            frames_dir=frames_dir,
            tmp_path=tmp_path,
            total_frames=total_frames,
            fps=fps,
            duration_seconds=duration_seconds,
            audio_preset=audio_preset,
            normalize_audio=normalize_audio,
        )


async def animate_keyframe_motion_handler(params: AnimateKeyframeMotionParams):
    from ..errors import HinaaError
    from .workspace_coding_tools import _resolve_inside_workspace, _resolve_workspace_root

    src_path: Path | None = None
    if params.asset_id:
        src_path = creative_asset_manager.get_asset_path(params.asset_id, "default_tenant")
        if src_path is None or not src_path.is_file():
            raise HinaaError("ASSET_NOT_FOUND", f"Asset ID not found on disk: {params.asset_id}", 404, False)
    elif params.image_path:
        ws_root = _resolve_workspace_root(params.workspace_root)
        try:
            src_path = _resolve_inside_workspace(ws_root, params.image_path)
        except ValueError as err:
            raise HinaaError("WORKSPACE_ESCAPE", str(err), 400, False) from err
        if not src_path.is_file():
            raise HinaaError("IMAGE_NOT_FOUND", f"Image file not found: {params.image_path}", 404, False)
    else:
        raise HinaaError("IMAGE_REQUIRED", "Provide image_path or asset_id to animate.", 400, False)

    mp4_bytes, probe = await asyncio.to_thread(
        _render_keyframe_motion_sync,
        src_path=src_path,
        presets=params.presets,
        width=params.width,
        height=params.height,
        fps=params.fps,
        duration_seconds=params.duration_seconds,
        intensity=params.intensity,
        ease=params.ease,
        audio_preset=params.audio_preset,
        normalize_audio=params.normalize_audio,
    )

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", params.title.lower()).strip("_")[:36] or "keyframe_motion"
    filename = f"{slug}_{uuid.uuid4().hex[:8]}.mp4"
    meta = await asyncio.to_thread(
        creative_asset_manager.store_asset,
        data=mp4_bytes,
        filename=filename,
        operation=CreativeOperation.TIMELINE_EXPORT,
        provider="local_keyframe_fx",
        model_version="1.0",
        tenant_id="default_tenant",
        user_id=params.userId or "default_user",
        prompt=params.title,
        duration_seconds=float(probe.get("duration_sec") or params.duration_seconds),
        fps=float(probe.get("fps") or params.fps),
    )
    from ..motion_studio.reporting import build_render_receipt, summarize_receipt

    download_url = f"/v1/creative/assets/{meta.asset_id}/download"
    mp4_path_obj = creative_asset_manager.get_asset_path(meta.asset_id, "default_tenant")
    receipt = build_render_receipt(
        renderer="local_keyframe_fx",
        probe={
            **probe,
            "width": int(probe.get("width") or meta.width or params.width),
            "height": int(probe.get("height") or meta.height or params.height),
            "fps": float(probe.get("fps") or meta.fps or params.fps),
            "duration_sec": float(probe.get("duration_sec") or meta.duration_seconds or params.duration_seconds),
            "video_codec": probe.get("video_codec") or meta.codec or "h264",
            "size_bytes": int(meta.file_size_bytes or probe.get("size_bytes") or len(mp4_bytes)),
            "checksum_sha256": meta.sha256_hash or probe.get("checksum_sha256") or "",
        },
        asset_id=meta.asset_id,
        mp4_path=str(mp4_path_obj) if mp4_path_obj is not None else None,
        download_url=download_url,
        frame_count=int(probe.get("frame_count") or max(2, int(round(params.duration_seconds * params.fps)))),
        audio_source_kind=probe.get("audio_source_kind", "none"),
        audio_preset=probe.get("audio_preset_used"),
    )
    res_payload: dict[str, Any] = {
        "status": "success",
        "stage": "final_render",
        "renderer": "local_keyframe_fx",
        "render_method": "local procedural keyframe FX (PIL + NumPy + FFmpeg, non-neural)",
        "presets_applied": params.presets,
        "external_video_api_calls": 0,
        "asset_id": meta.asset_id,
        "filename": meta.filename,
        "download_url": download_url,
        "url": download_url,
        "mime_type": "video/mp4",
        "output": {
            "asset_id": meta.asset_id,
            "download_url": download_url,
            "size_bytes": meta.file_size_bytes,
            "duration_sec": meta.duration_seconds,
            "resolution": f"{meta.width}x{meta.height}",
            "fps": meta.fps,
            "video_codec": probe.get("video_codec") or meta.codec or "h264",
            "qc": probe.get("qc"),
            "checksum_sha256": meta.sha256_hash,
        },
        "receipt": receipt.model_dump(mode="json"),
        "summary": summarize_receipt(receipt),
        "limitations": "Local procedural camera/VFX motion over a still image (not cloud Higgsfield/Kling neural diffusion).",
    }
    if probe.get("_vision_preview_path"):
        res_payload["_vision_preview_path"] = probe["_vision_preview_path"]
    return res_payload


registry.register(ToolDefinition(
    name="animate_keyframe_motion",
    display_name="Studio: Animate Image with Keyframe Motion FX",
    description=(
        "Animate any still image (image_path or asset_id) locally into a verified H.264 MP4 using procedural camera & anime FX presets: "
        f"{', '.join(PRESET_NAMES)}. Runs 100% locally with optional studio audio synthesis and zero paid video API credits (non-neural)."
    ),
    parameters={
        "title": {"type": "string"},
        "image_path": {"type": "string", "description": "Relative workspace image path (.png/.jpg/.webp)."},
        "asset_id": {"type": "string", "description": "Existing generated creative asset_id."},
        "presets": {"type": "array", "items": {"type": "string"}, "description": f"1-6 presets from: {', '.join(PRESET_NAMES)}."},
        "duration_seconds": {"type": "number", "description": "1.0 to 15.0 seconds."},
        "fps": {"type": "integer", "description": "12 to 30 fps."},
        "width": {"type": "integer"},
        "height": {"type": "integer"},
        "intensity": {"type": "number"},
        "ease": {"type": "string", "enum": ["linear", "cubic", "expo", "sine"]},
        "audio_preset": {"type": "string", "description": "auto, melodic_piano, cinematic_strings, kinetic_pulse, cyber_bass, none."},
        "normalize_audio": {"type": "boolean"},
    },
    required_parameters=[],
    requires_confirmation=False,
    risk_level=RiskTier.READ_ONLY.value if hasattr(RiskTier, "READ_ONLY") else "low",
    effects=ToolEffect.WRITE if hasattr(ToolEffect, "WRITE") else None,
    timeout_seconds=180,
    is_long_running=True,
    is_concurrency_safe=False,
    max_retries=0,
), animate_keyframe_motion_handler)
