"""TrendClip Studio FastAPI Router (Phases 59-92)."""
from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..jobs.manager import JobManager
from ..jobs.models import JobRecord, JobStatus
from ..routers.cognitive_os_router import _require_hina_token
from ..tools.workspace_coding_tools import _resolve_inside_workspace, _resolve_workspace_root
from ..trendclip import (
    BatchSliceConfig,
    discover_youtube_trends,
    download_source_video,
    package_clip_folder,
    score_and_select_moments,
    slice_clips_batch,
    transcribe_media,
    trendclip_doctor,
)
from ..trendclip.downloader import sanitize_project_slug

router = APIRouter(prefix="/trendclip", tags=["TrendClip Studio"], dependencies=[Depends(_require_hina_token)])

_ACTIVE_TRENDCLIP_TASKS: dict[str, asyncio.Task[Any]] = {}


def _ws_root(request: Request) -> Path:
    settings = getattr(getattr(request.app, "state", None), "settings", None)
    return _resolve_workspace_root(getattr(settings, "workspace_root", None))


def _trendclip_base(root: Path) -> Path:
    base = root / "data" / "trendclip" / "projects"
    base.mkdir(parents=True, exist_ok=True)
    return base


class DiscoverRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=240)
    max_results: int = Field(8, ge=1, le=20)
    use_chrome_cookies: bool = False


class BatchSliceRequest(BaseModel):
    source_path: str = Field(..., min_length=1, max_length=500)
    project_name: str = Field("trendclip_project", min_length=1, max_length=120)
    query: str = Field("", max_length=240)
    output_dir: str | None = Field(None, max_length=400)
    clip_count: int = Field(12, ge=1, le=30)
    clip_duration_s: float = Field(20.0, ge=5.0, le=60.0)
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    reframe_mode: Literal["crop", "pillarbox"] = "crop"
    burn_captions: bool = False
    normalize_audio: bool = True
    async_job: bool = False
    session_id: str = "default"


class PipelineRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=240)
    url: str | None = Field(None, max_length=500)
    project_name: str = Field("", max_length=120)
    output_folder: str | None = Field(None, max_length=240)
    clip_count: int = Field(12, ge=1, le=30)
    clip_duration_s: float = Field(20.0, ge=5.0, le=60.0)
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    burn_captions: bool = False
    use_chrome_cookies: bool = False
    async_job: bool = True
    session_id: str = "default"


@router.get("/doctor")
async def get_trendclip_doctor() -> dict[str, Any]:
    return trendclip_doctor()


@router.post("/discover")
async def post_trendclip_discover(body: DiscoverRequest) -> dict[str, Any]:
    res = await discover_youtube_trends(
        body.query,
        max_results=body.max_results,
        use_chrome_cookies=body.use_chrome_cookies,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=502 if res.get("code") == "DISCOVERY_FAILED" else 400, detail=res.get("error"))
    return res


@router.post("/analyze-local")
async def post_trendclip_analyze_local(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    root = _ws_root(request)
    raw_src = str(body.get("source_path") or "").strip()
    if not raw_src:
        raise HTTPException(status_code=400, detail="source_path is required")
    src = _resolve_inside_workspace(root, raw_src)
    if not src.is_file():
        raise HTTPException(status_code=404, detail=f"Source video not found: {raw_src}")

    clip_count = max(1, min(int(body.get("clip_count", 12)), 30))
    clip_duration_s = max(5.0, min(float(body.get("clip_duration_s", 20.0)), 60.0))
    transcript = await asyncio.to_thread(
        transcribe_media,
        src,
        prefer_whisper=bool(body.get("prefer_whisper", True)),
    )
    moments = await asyncio.to_thread(
        score_and_select_moments,
        src,
        segments=transcript.get("segments", []),
        clip_duration_s=clip_duration_s,
        target_clips=clip_count,
        duration_seconds=transcript.get("duration_seconds"),
    )
    return {
        "ok": True,
        "source_path": str(src),
        "transcription_engine": transcript.get("engine"),
        "duration_seconds": transcript.get("duration_seconds"),
        "segments_count": len(transcript.get("segments", [])),
        "moments": [m.to_dict() for m in moments],
    }


async def _execute_batch_slice_work(
    *,
    root: Path,
    src: Path,
    out_dir: Path,
    req: BatchSliceRequest,
    job_id: str | None = None,
    jm: JobManager | None = None,
) -> dict[str, Any]:
    async def _prog(pct: int, msg: str, status: JobStatus = JobStatus.RUNNING, error: str | None = None, outs: list[str] | None = None) -> None:
        if jm and job_id:
            await jm.report_progress(job_id, pct, msg, status=status, error=error, output_paths=outs or [])

    await _prog(15, f"Transcribing {src.name}...")
    transcript = await asyncio.to_thread(transcribe_media, src)
    await _prog(35, f"Scoring top {req.clip_count} moments...")
    moments = await asyncio.to_thread(
        score_and_select_moments,
        src,
        segments=transcript.get("segments", []),
        clip_duration_s=req.clip_duration_s,
        target_clips=req.clip_count,
        duration_seconds=transcript.get("duration_seconds"),
    )
    if not moments:
        msg = "No clip windows available for source video duration."
        await _prog(100, msg, status=JobStatus.FAILED, error=msg)
        return {"ok": False, "code": "NO_MOMENTS", "error": msg}

    async def _on_clip_prog(pct: int, text: str) -> None:
        scaled = 40 + int(pct * 0.52)
        await _prog(scaled, text)

    cfg = BatchSliceConfig(
        aspect_ratio=req.aspect_ratio,
        reframe_mode=req.reframe_mode,
        normalize_audio=req.normalize_audio,
        burn_captions=req.burn_captions,
    )
    sliced = await slice_clips_batch(
        src,
        out_dir,
        moments,
        config=cfg,
        segments=transcript.get("segments", []),
        clip_prefix=sanitize_project_slug(req.query or req.project_name),
        on_progress=_on_clip_prog,
    )
    if not sliced.get("ok"):
        err = "; ".join(sliced.get("errors", [])) or sliced.get("error", "Slicing failed")
        await _prog(100, err, status=JobStatus.FAILED, error=err)
        return {"ok": False, "code": "SLICE_FAILED", "error": err, **sliced}

    pkg = package_clip_folder(
        output_dir=out_dir,
        project_name=req.project_name,
        query=req.query or req.project_name,
        source_path=src,
        clips=sliced["clips"],
        workspace_root=root,
        session_id=req.session_id,
    )
    out_paths = [c["path"] for c in sliced["clips"]] + [pkg["index_path"], pkg["manifest_path"]]
    await _prog(100, f"Generated {sliced['rendered_count']} clips in {out_dir.name}", status=JobStatus.SUCCEEDED, outs=out_paths)
    return {
        "ok": True,
        "output_dir": str(out_dir.resolve()),
        "rendered_count": sliced["rendered_count"],
        "failed_count": sliced["failed_count"],
        "index_path": pkg["index_path"],
        "manifest_path": pkg["manifest_path"],
        "clips": sliced["clips"],
        "moments": [m.to_dict() for m in moments],
    }


@router.post("/batch-slice")
async def post_trendclip_batch_slice(request: Request, body: BatchSliceRequest) -> dict[str, Any]:
    root = _ws_root(request)
    try:
        src = _resolve_inside_workspace(root, body.source_path)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    if not src.is_file():
        raise HTTPException(status_code=404, detail=f"Source video not found: {body.source_path}")

    slug = sanitize_project_slug(body.project_name)
    out_dir = _resolve_inside_workspace(root, body.output_dir) if body.output_dir else (_trendclip_base(root) / slug / "clips")

    if not body.async_job:
        return await _execute_batch_slice_work(root=root, src=src, out_dir=out_dir, req=body)

    jm = JobManager.get_instance(root / ".hina" / "jobs.db")
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    jm.storage.save_job(
        JobRecord(
            job_id=job_id,
            tool_name="trendclip_batch_slice",
            status=JobStatus.RUNNING,
            progress=5,
            message=f"Starting batch clip generation ({body.clip_count} clips)...",
            parameters=body.model_dump(),
            output_paths=[str(out_dir)],
        )
    )

    async def _runner() -> None:
        try:
            await _execute_batch_slice_work(root=root, src=src, out_dir=out_dir, req=body, job_id=job_id, jm=jm)
        except Exception as exc:
            await jm.report_progress(job_id, 100, f"Batch slice failed: {exc}", status=JobStatus.FAILED, error=str(exc))

    _ACTIVE_TRENDCLIP_TASKS[job_id] = asyncio.create_task(_runner())
    return {
        "ok": True,
        "status": "running",
        "job_id": job_id,
        "output_dir": str(out_dir.resolve()),
        "statusUrl": f"/v1/jobs/{job_id}",
        "eventsUrl": f"/v1/jobs/{job_id}/events",
    }


@router.post("/pipeline")
async def post_trendclip_pipeline(request: Request, body: PipelineRequest) -> dict[str, Any]:
    root = _ws_root(request)
    slug = sanitize_project_slug(body.project_name or body.query)
    proj_dir = _trendclip_base(root) / slug
    out_dir = _resolve_inside_workspace(root, body.output_folder) if body.output_folder else (proj_dir / "clips")

    async def _full_run(job_id: str | None = None, jm: JobManager | None = None) -> dict[str, Any]:
        target_url = body.url
        if not target_url:
            if jm and job_id:
                await jm.report_progress(job_id, 8, f"Discovering trending videos for '{body.query}'...")
            disc = await discover_youtube_trends(body.query, max_results=5, use_chrome_cookies=body.use_chrome_cookies)
            stories = disc.get("stories") or []
            if not disc.get("ok") or not stories:
                err = disc.get("error") or f"No discoverable videos found for '{body.query}'."
                if jm and job_id:
                    await jm.report_progress(job_id, 100, err, status=JobStatus.FAILED, error=err)
                return {"ok": False, "code": "NO_DISCOVERY_MATCHES", "error": err}
            target_url = stories[0]["url"]

        if jm and job_id:
            await jm.report_progress(job_id, 18, "Downloading 1080p source video cleanly...")
        dl = await download_source_video(
            target_url,
            proj_dir,
            source_basename=slug,
            use_chrome_cookies=body.use_chrome_cookies,
        )
        if not dl.get("ok"):
            err = dl.get("error") or "Download failed"
            if jm and job_id:
                await jm.report_progress(job_id, 100, err, status=JobStatus.FAILED, error=err)
            return dl

        slice_req = BatchSliceRequest(
            source_path=dl["source_path"],
            project_name=slug,
            query=body.query,
            output_dir=str(out_dir),
            clip_count=body.clip_count,
            clip_duration_s=body.clip_duration_s,
            aspect_ratio=body.aspect_ratio,
            burn_captions=body.burn_captions,
            session_id=body.session_id,
        )
        res = await _execute_batch_slice_work(
            root=root,
            src=Path(dl["source_path"]),
            out_dir=out_dir,
            req=slice_req,
            job_id=job_id,
            jm=jm,
        )
        res["source_video"] = dl["source_path"]
        return res

    if not body.async_job:
        return await _full_run()

    jm = JobManager.get_instance(root / ".hina" / "jobs.db")
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    jm.storage.save_job(
        JobRecord(
            job_id=job_id,
            tool_name="trendclip_pipeline",
            status=JobStatus.RUNNING,
            progress=5,
            message=f"Starting TrendClip pipeline for '{body.query}'...",
            parameters={"query": body.query, "project": slug, "clip_count": body.clip_count},
            output_paths=[str(out_dir)],
        )
    )

    async def _runner() -> None:
        try:
            await _full_run(job_id=job_id, jm=jm)
        except Exception as exc:
            await jm.report_progress(job_id, 100, f"Pipeline error: {exc}", status=JobStatus.FAILED, error=str(exc))

    _ACTIVE_TRENDCLIP_TASKS[job_id] = asyncio.create_task(_runner())
    return {
        "ok": True,
        "status": "running",
        "job_id": job_id,
        "project": slug,
        "output_dir": str(out_dir.resolve()),
        "statusUrl": f"/v1/jobs/{job_id}",
        "eventsUrl": f"/v1/jobs/{job_id}/events",
    }


@router.get("/projects")
async def list_trendclip_projects(request: Request) -> dict[str, Any]:
    root = _ws_root(request)
    base = _trendclip_base(root)
    projects: list[dict[str, Any]] = []
    for pdir in sorted(base.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not pdir.is_dir():
            continue
        manifest_file = pdir / "clips" / "clips_manifest.json"
        if manifest_file.is_file():
            try:
                manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
                projects.append(manifest)
                continue
            except Exception:
                pass
        clips = [f.name for f in sorted((pdir / "clips").glob("*.mp4"))] if (pdir / "clips").is_dir() else []
        projects.append({"project": pdir.name, "clip_count": len(clips), "clips": [{"filename": c} for c in clips]})
    return {"ok": True, "projects": projects}


@router.get("/projects/{project_slug}/clip/{filename}")
async def serve_trendclip_asset(request: Request, project_slug: str, filename: str) -> FileResponse:
    root = _ws_root(request)
    clean_slug = sanitize_project_slug(project_slug)
    clean_name = Path(filename).name
    target = (_trendclip_base(root) / clean_slug / "clips" / clean_name).resolve()
    base = (_trendclip_base(root) / clean_slug / "clips").resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise HTTPException(status_code=404, detail=f"Clip artifact '{clean_name}' not found.")
    mime = (
        "video/mp4"
        if target.suffix == ".mp4"
        else ("application/json" if target.suffix == ".json" else "text/markdown; charset=utf-8")
    )
    return FileResponse(target, media_type=mime, filename=clean_name)
