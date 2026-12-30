"""M2 Agent Tools for Motion Code Mode registered in existing AgenticLoopRunner registry."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat
from pydantic import BaseModel, Field

from ..motion_code_mode.audio_inputs import build_audio_analysis_bundle
from ..motion_code_mode.qc_inspector import run_winrt_ocr
from ..motion_code_mode.workspace import (
    build_contact_sheet,
    create_motion_workspace,
    edit_job_file,
    extract_frames_from_video,
    list_job_files,
    read_job_file,
    render_final_video,
    render_preview_clip,
    render_still_frame,
    resolve_job_dir,
    run_typecheck,
    write_job_file,
)
from ..tools.registry import RiskTier, ToolDefinition, ToolEffect, registry


class MotionWriteFileParams(BaseModel):
    job_id: str = Field(..., description="Motion workspace jobId under jobs/{jobId}/")
    path: str = Field(..., description="Relative path inside workspace, e.g. src/Main.tsx")
    content: str = Field(..., description="Complete file contents")


class MotionEditFileParams(BaseModel):
    job_id: str
    path: str
    target: str
    replacement: str


class MotionReadFileParams(BaseModel):
    job_id: str
    path: str
    start_line: int | None = None
    end_line: int | None = None


class MotionListFilesParams(BaseModel):
    job_id: str
    rel_dir: str = ""


class MotionTypecheckParams(BaseModel):
    job_id: str


class MotionRenderStillParams(BaseModel):
    job_id: str
    frame: int = 0
    scale: float = 1.0
    out_path: str | None = None


class MotionRenderPreviewParams(BaseModel):
    job_id: str
    start_frame: int | None = None
    end_frame: int | None = None
    scale: float = 0.5
    out_path: str = "out/preview.mp4"


class MotionRenderFinalParams(BaseModel):
    job_id: str
    out_path: str = "out/final.mp4"
    target_lufs: float = -14.0


class MotionViewImageParams(BaseModel):
    job_id: str
    path: str


class MotionExtractFramesParams(BaseModel):
    job_id: str
    video_path: str = "out/preview.mp4"
    timestamps_sec: list[float] | None = None


class MotionContactSheetParams(BaseModel):
    job_id: str
    frame_paths: list[str]
    out_path: str = "out/contact_sheet.png"
    columns: int = 4


class MotionGetAudioAnalysisParams(BaseModel):
    job_id: str
    audio_path: str | None = None
    duration: float = 15.0
    fps: int = 60


class MotionGetLyricsTimingParams(BaseModel):
    job_id: str
    lyrics: str | list[dict[str, Any]]
    audio_path: str | None = None
    duration: float = 15.0
    fps: int = 60


async def _write_file_handler(p: MotionWriteFileParams) -> dict[str, Any]:
    return write_job_file(p.job_id, p.path, p.content)


async def _edit_file_handler(p: MotionEditFileParams) -> dict[str, Any]:
    return edit_job_file(p.job_id, p.path, p.target, p.replacement)


async def _read_file_handler(p: MotionReadFileParams) -> dict[str, Any]:
    return read_job_file(p.job_id, p.path, start_line=p.start_line, end_line=p.end_line)


async def _list_files_handler(p: MotionListFilesParams) -> dict[str, Any]:
    return {"files": list_job_files(p.job_id, p.rel_dir)}


async def _typecheck_handler(p: MotionTypecheckParams) -> dict[str, Any]:
    return await asyncio.to_thread(run_typecheck, p.job_id)


async def _render_still_handler(p: MotionRenderStillParams) -> dict[str, Any]:
    return await asyncio.to_thread(render_still_frame, p.job_id, frame=p.frame, out_rel=p.out_path, scale=p.scale)


async def _render_preview_handler(p: MotionRenderPreviewParams) -> dict[str, Any]:
    fr = (p.start_frame, p.end_frame) if (p.start_frame is not None and p.end_frame is not None) else None
    return await asyncio.to_thread(render_preview_clip, p.job_id, frame_range=fr, scale=p.scale, out_rel=p.out_path)


async def _render_final_handler(p: MotionRenderFinalParams) -> dict[str, Any]:
    return await asyncio.to_thread(render_final_video, p.job_id, out_rel=p.out_path, target_lufs=p.target_lufs)


async def _view_image_handler(p: MotionViewImageParams) -> dict[str, Any]:
    job_dir = resolve_job_dir(p.job_id)
    img_path = (job_dir / p.path).resolve()
    if not str(img_path).startswith(str(job_dir)) or not img_path.is_file():
        return {"ok": False, "error": f"Image not found: {p.path}"}
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        st = ImageStat.Stat(rgb)
        w, h = rgb.size
    ocr = await asyncio.to_thread(run_winrt_ocr, img_path)
    return {
        "ok": True,
        "path": p.path,
        "width": w,
        "height": h,
        "luma_stddev": round(max(st.stddev), 2),
        "ocr_text": ocr.get("text", ""),
        "ocr_words": ocr.get("words", []),
    }


async def _extract_frames_handler(p: MotionExtractFramesParams) -> dict[str, Any]:
    frames = await asyncio.to_thread(
        extract_frames_from_video, p.job_id, video_rel=p.video_path, timestamps_sec=p.timestamps_sec
    )
    return {"frames": frames}


async def _contact_sheet_handler(p: MotionContactSheetParams) -> dict[str, Any]:
    items = [{"rel_path": rp, "label": Path(rp).stem} for rp in p.frame_paths]
    return await asyncio.to_thread(build_contact_sheet, p.job_id, frame_paths=items, out_rel=p.out_path, columns=p.columns)


async def _get_audio_analysis_handler(p: MotionGetAudioAnalysisParams) -> dict[str, Any]:
    bundle = await asyncio.to_thread(
        build_audio_analysis_bundle,
        audio_path=p.audio_path,
        duration=p.duration,
        fps=p.fps,
    )
    create_motion_workspace(p.job_id, fps=p.fps, duration=p.duration, audio_path=p.audio_path, audio_bundle=bundle)
    return {
        "bpm": bundle["beats"]["bpm"],
        "confidence": bundle["beats"]["confidence"],
        "beats_count": len(bundle["beats"]["beats"]),
        "beats": bundle["beats"]["beats"],
        "downbeats": bundle["downbeats"]["downbeats"],
        "onsets": bundle["onsets"]["onsets"],
        "drops": bundle["sections"]["drops"],
        "sections": bundle["sections"]["sections"],
        "energy_frames_count": len(bundle["energy"]["frames"]),
    }


async def _get_lyrics_timing_handler(p: MotionGetLyricsTimingParams) -> dict[str, Any]:
    job_dir = resolve_job_dir(p.job_id)
    audio_src = p.audio_path
    meta_file = job_dir / "job_meta.json"
    if not audio_src and meta_file.is_file():
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        audio_src = meta.get("audio_source_path")
    bundle = await asyncio.to_thread(
        build_audio_analysis_bundle,
        audio_path=audio_src,
        duration=p.duration,
        fps=p.fps,
        lyrics=p.lyrics,
    )
    if (job_dir / "src" / "data").is_dir():
        (job_dir / "src" / "data" / "lyrics.json").write_text(json.dumps(bundle["lyrics"], indent=2), encoding="utf-8")
    return bundle["lyrics"]


def _pydantic_props(model_cls: type[BaseModel]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    schema = model_cls.model_json_schema()
    props = dict(schema.get("properties") or {})
    required = list(schema.get("required") or [])
    return props, required


def _wrap_handler(model_cls: type[BaseModel], fn: Any):
    async def _wrapped(**kwargs: Any) -> dict[str, Any]:
        parsed = model_cls.model_validate(kwargs)
        return await fn(parsed)

    return _wrapped


def register_motion_workspace_tools() -> None:
    specs: list[tuple[str, str, type[BaseModel], Any, ToolEffect, bool]] = [
        ("write_file", "Write a file inside a Remotion motion workspace jobs/{jobId}/.", MotionWriteFileParams, _write_file_handler, ToolEffect.MUTATE_WORKSPACE, False),
        ("edit_file", "Patch a target snippet inside a Remotion motion workspace file.", MotionEditFileParams, _edit_file_handler, ToolEffect.MUTATE_WORKSPACE, False),
        ("read_file", "Read a file from a Remotion motion workspace.", MotionReadFileParams, _read_file_handler, ToolEffect.READ, True),
        ("list_files", "List files inside a Remotion motion workspace.", MotionListFilesParams, _list_files_handler, ToolEffect.READ, True),
        ("typecheck", "Run tsc --noEmit + sandbox audit inside jobs/{jobId}/.", MotionTypecheckParams, _typecheck_handler, ToolEffect.READ, True),
        ("render_still", "Render a single PNG frame in the sandboxed Remotion workspace.", MotionRenderStillParams, _render_still_handler, ToolEffect.EXECUTE_PROCESS, False),
        ("render_preview", "Render a 0.5x preview MP4 clip in the sandboxed Remotion workspace.", MotionRenderPreviewParams, _render_preview_handler, ToolEffect.EXECUTE_PROCESS, False),
        ("render_final", "Render full 1080x1920 60fps MP4 with -14 LUFS audio normalization.", MotionRenderFinalParams, _render_final_handler, ToolEffect.EXECUTE_PROCESS, False),
        ("view_image", "Inspect dimensions, contrast stddev, and OCR words on a rendered frame.", MotionViewImageParams, _view_image_handler, ToolEffect.READ, True),
        ("extract_frames", "Extract PNG frames at specific timestamps from a rendered video.", MotionExtractFramesParams, _extract_frames_handler, ToolEffect.EXECUTE_PROCESS, False),
        ("contact_sheet", "Assemble extracted frames into a labeled contact sheet PNG.", MotionContactSheetParams, _contact_sheet_handler, ToolEffect.EXECUTE_PROCESS, False),
        ("get_audio_analysis", "Compute M5 beats/downbeats/onsets/sections/per-frame band energy JSON inputs.", MotionGetAudioAnalysisParams, _get_audio_analysis_handler, ToolEffect.READ, True),
        ("get_lyrics_timing", "Compute word-level lyrics timing JSON snapped to audio beats/onsets.", MotionGetLyricsTimingParams, _get_lyrics_timing_handler, ToolEffect.READ, True),
    ]
    for name, desc, schema, handler, effect, ro in specs:
        if registry.get(name) is None:
            props, req = _pydantic_props(schema)
            tdef = ToolDefinition(
                name=name,
                display_name=name.replace("_", " ").title(),
                description=desc,
                parameters=props,
                required_parameters=req,
                is_read_only=ro,
                risk_level="low",
                risk_tier=int(RiskTier.TIER_0_READ_ONLY if ro else RiskTier.TIER_1_REVERSIBLE),
                tool_effect=effect,
                audit_category="media",
            )
            registry.register(tdef, _wrap_handler(schema, handler))


register_motion_workspace_tools()
