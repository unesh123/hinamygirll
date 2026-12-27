"""REST API router for HINA Phase 4 Remotion Motion Graphics Studio."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..creative import CreativeOperation, creative_asset_manager
from ..errors import HinaaError
from ..jobs import routes as jobs_routes
from ..media.reference_analyzer import analyze_reference_video
from ..music.pipeline import analyze_music_track
from ..remotion import direct_remotion_plan, get_remotion_capabilities, remotion_job_service, render_remotion_video
from ..remotion.schema import comp_to_remotion_spec_dict
from ..remotion.self_review import critique_rendered_video, repair_spec_from_critique

router = APIRouter(tags=["remotion"])


class RemotionPlanBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    brief: str = Field(..., min_length=1, max_length=4000)
    music_asset_id: str | None = Field(None, max_length=120)
    music_path: str | None = Field(None, max_length=500)
    reference_asset_id: str | None = Field(None, max_length=120)
    reference_style: dict[str, Any] | None = None
    aspect: Literal["9:16", "16:9", "1:1"] | None = None
    width: int | None = Field(None, ge=160, le=3840)
    height: int | None = Field(None, ge=160, le=3840)
    duration_seconds: float | None = Field(None, ge=1.5, le=120.0)
    fps: int = Field(30, ge=24, le=60)
    grade: Literal["none", "tealOrange", "noir", "neon", "warmFilm"] | None = None
    transition_out: Literal["none", "flash", "lightLeak", "zoomThrough"] | None = None
    letterbox: bool = False
    use_llm_director: bool = True
    seed: str | None = Field(None, max_length=120)


class RemotionRenderBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = Field("HINA Remotion Studio Reel", max_length=120)
    creative_brief: str | None = Field(None, max_length=4000)
    spec_json: dict[str, Any] | None = None
    events: list[dict[str, Any]] | None = None
    music_asset_id: str | None = Field(None, max_length=120)
    music_path: str | None = Field(None, max_length=500)
    auto_music: bool = True
    music_preset: str = Field("kinetic_pulse", max_length=40)
    aspect: Literal["9:16", "16:9", "1:1"] = "9:16"
    width: int | None = Field(None, ge=160, le=3840)
    height: int | None = Field(None, ge=160, le=3840)
    duration_seconds: float | None = Field(None, ge=1.5, le=120.0)
    fps: int = Field(30, ge=24, le=60)
    grade: Literal["none", "tealOrange", "noir", "neon", "warmFilm"] | None = None
    transition_out: Literal["none", "flash", "lightLeak", "zoomThrough"] | None = None
    letterbox: bool = False
    mode: Literal["preview", "final", "h265"] = "final"
    include_sfx: bool = True
    normalize_audio: bool = True
    use_llm_director: bool = True
    seed: str | None = Field(None, max_length=120)
    background: bool = False
    composition: dict[str, Any] | None = None
    format: str | None = Field(None, max_length=16)


@router.get("/api/v1/remotion/capabilities")
@router.get("/v1/remotion/capabilities")
async def remotion_capabilities() -> dict[str, Any]:
    return get_remotion_capabilities()


@router.post("/api/v1/remotion/plan")
@router.post("/v1/remotion/plan")
async def remotion_plan(body: RemotionPlanBody, request: Request) -> dict[str, Any]:
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    try:
        music_info: dict[str, Any] | None = None
        if body.music_asset_id:
            music_info = await asyncio.to_thread(
                analyze_music_track, asset_id=body.music_asset_id, tenant_id=tenant_id
            )
        elif body.music_path:
            music_info = await asyncio.to_thread(
                analyze_music_track, file_path=body.music_path, tenant_id=tenant_id
            )
        ref_style = body.reference_style
        if ref_style is None and body.reference_asset_id:
            ref_style = await asyncio.to_thread(
                analyze_reference_video, asset_id=body.reference_asset_id, tenant_id=tenant_id
            )
        plan = await direct_remotion_plan(
            body.brief,
            music=music_info,
            aspect=body.aspect,
            width=body.width,
            height=body.height,
            duration_seconds=body.duration_seconds,
            fps=body.fps,
            grade=body.grade,
            transition_out=body.transition_out,
            letterbox=body.letterbox,
            use_llm_director=body.use_llm_director,
            seed=body.seed,
            reference_style=ref_style,
        )
        return {"status": "ok", **plan}
    except HinaaError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


class RemotionCritiqueBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    mp4_path: str = Field(..., min_length=1, max_length=600)
    spec_json: dict[str, Any]
    music_asset_id: str | None = Field(None, max_length=120)
    reference_style: dict[str, Any] | None = None
    round_num: int = Field(1, ge=1, le=5)
    suggest_repair: bool = True


@router.post("/api/v1/reference/analyze")
@router.post("/v1/reference/analyze")
async def reference_analyze_endpoint(
    request: Request,
    file: UploadFile | None = File(None),
    asset_id: str | None = Form(None),
    file_path: str | None = Form(None),
    scene_threshold: float = Form(0.28),
    sample_count: int = Form(24),
) -> dict[str, Any]:
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    user_id = request.headers.get("X-User-ID", "default_user")
    try:
        resolved_asset_id = (asset_id or "").strip() or None
        if file is not None:
            raw = await file.read()
            if not raw:
                raise HinaaError("EMPTY_UPLOAD", "Uploaded reference video file is empty.", 400, False)
            stored = await asyncio.to_thread(
                creative_asset_manager.store_asset,
                data=raw,
                filename=file.filename or "reference.mp4",
                operation=CreativeOperation.TIMELINE_EXPORT,
                provider="user_upload",
                model_version="1.0",
                tenant_id=tenant_id,
                user_id=user_id,
                prompt="Reference video upload for style analysis",
            )
            resolved_asset_id = stored.asset_id
        profile = await asyncio.to_thread(
            analyze_reference_video,
            asset_id=resolved_asset_id,
            file_path=(file_path or "").strip() or None,
            scene_threshold=scene_threshold,
            sample_count=sample_count,
            tenant_id=tenant_id,
        )
        return {**profile, "uploaded_asset_id": resolved_asset_id}
    except HinaaError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.post("/api/v1/remotion/critique")
@router.post("/v1/remotion/critique")
async def remotion_critique_endpoint(body: RemotionCritiqueBody, request: Request) -> dict[str, Any]:
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    try:
        music_info: dict[str, Any] | None = None
        if body.music_asset_id:
            music_info = await asyncio.to_thread(
                analyze_music_track, asset_id=body.music_asset_id, tenant_id=tenant_id
            )
        critique = await asyncio.to_thread(
            critique_rendered_video,
            body.mp4_path,
            body.spec_json,
            music=music_info,
            reference_style=body.reference_style,
            round_num=body.round_num,
        )
        out: dict[str, Any] = {"status": "ok", **critique}
        if body.suggest_repair and critique["issues"]:
            repaired, actions = repair_spec_from_critique(
                body.spec_json,
                critique["issues"],
                music=music_info,
                reference_style=body.reference_style,
            )
            out["repaired_spec"] = repaired
            out["repair_actions"] = actions
        return out
    except HinaaError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.post("/api/v1/remotion/render")
@router.post("/v1/remotion/render")
async def remotion_render(body: RemotionRenderBody, request: Request) -> dict[str, Any]:
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    user_id = request.headers.get("X-User-ID", "default_user")
    if not body.creative_brief and not body.spec_json and not body.title:
        raise HTTPException(
            status_code=400,
            detail={"code": "MISSING_REMOTION_BRIEF", "message": "Provide creative_brief or spec_json."},
        )
    if body.background:
        job = remotion_job_service.submit(
            params=body.model_dump(exclude={"background"}),
            tenant_id=tenant_id,
            user_id=user_id,
        )
        return {"status": "queued", **job}
    try:
        res = await render_remotion_video(
            title=body.title,
            creative_brief=body.creative_brief,
            spec_json=body.spec_json,
            events=body.events,
            music_asset_id=body.music_asset_id,
            music_path=body.music_path,
            auto_music=body.auto_music,
            music_preset=body.music_preset,
            aspect=body.aspect,
            width=body.width,
            height=body.height,
            duration_seconds=body.duration_seconds,
            fps=body.fps,
            grade=body.grade,
            transition_out=body.transition_out,
            letterbox=body.letterbox,
            mode=body.mode,
            include_sfx=body.include_sfx,
            normalize_audio=body.normalize_audio,
            use_llm_director=body.use_llm_director,
            tenant_id=tenant_id,
            user_id=user_id,
            seed=body.seed,
        )
        return {"status": "ok", **res}
    except HinaaError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.post("/api/v1/render", status_code=202)
@router.post("/v1/render", status_code=202)
async def submit_background_render(body: RemotionRenderBody, request: Request) -> dict[str, Any]:
    """Queue a background Remotion render job immediately and return { jobId, ... }."""
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    user_id = request.headers.get("X-User-ID", "default_user")
    params = body.model_dump(exclude={"background", "composition", "format"})
    if body.composition and not params.get("spec_json"):
        comp = body.composition
        comp_music_aid = str(comp.get("musicAssetId") or comp.get("music_asset_id") or "").strip()
        if comp_music_aid and not params.get("music_asset_id"):
            params["music_asset_id"] = comp_music_aid
        if isinstance(comp.get("shots"), list):
            params["spec_json"] = comp
        else:
            params["spec_json"] = comp_to_remotion_spec_dict(
                comp,
                width=body.width or (int(comp["width"]) if isinstance(comp.get("width"), (int, float)) else None),
                height=body.height or (int(comp["height"]) if isinstance(comp.get("height"), (int, float)) else None),
                fps=body.fps if "fps" in body.model_fields_set else (int(comp["fps"]) if isinstance(comp.get("fps"), (int, float)) else None),
                duration_seconds=body.duration_seconds or (float(comp["duration"]) if isinstance(comp.get("duration"), (int, float)) else None),
            )
            params["fps"] = int(params["spec_json"]["fps"])
            params["width"] = int(params["spec_json"]["width"])
            params["height"] = int(params["spec_json"]["height"])
            params["duration_seconds"] = float(params["spec_json"]["duration"])
        if not params.get("creative_brief"):
            params["creative_brief"] = str(comp.get("title") or comp.get("text") or body.title or "HINA Motion Export")
    if not params.get("creative_brief") and not params.get("spec_json") and not params.get("title"):
        raise HTTPException(
            status_code=400,
            detail={"code": "MISSING_REMOTION_BRIEF", "message": "Provide creative_brief, spec_json, or composition."},
        )
    job = remotion_job_service.submit(
        params=params,
        tenant_id=tenant_id,
        user_id=user_id,
    )
    return {"status": "queued", **job}


@router.post("/api/v1/remotion/jobs")
@router.post("/v1/remotion/jobs")
@router.post("/api/v1/jobs")
async def remotion_submit_job(body: RemotionRenderBody, request: Request) -> dict[str, Any]:
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    user_id = request.headers.get("X-User-ID", "default_user")
    if not body.creative_brief and not body.spec_json and not body.title:
        raise HTTPException(
            status_code=400,
            detail={"code": "MISSING_REMOTION_BRIEF", "message": "Provide creative_brief or spec_json."},
        )
    job = remotion_job_service.submit(
        params=body.model_dump(exclude={"background"}),
        tenant_id=tenant_id,
        user_id=user_id,
    )
    return {"status": "queued", **job}


@router.get("/api/v1/remotion/jobs")
@router.get("/v1/remotion/jobs")
@router.get("/api/v1/jobs")
async def remotion_list_jobs(limit: int = Query(30, ge=1, le=200)) -> dict[str, Any]:
    return {"jobs": remotion_job_service.list_jobs(limit=limit)}


@router.get("/api/v1/remotion/jobs/{job_id}")
@router.get("/v1/remotion/jobs/{job_id}")
async def remotion_get_job(job_id: str) -> dict[str, Any]:
    job = remotion_job_service.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "REMOTION_JOB_NOT_FOUND", "message": "Remotion job not found."})
    return job


@router.get("/api/v1/jobs/{job_id}")
@router.get("/v1/jobs/{job_id}")
async def unified_get_job(job_id: str) -> dict[str, Any]:
    job = remotion_job_service.get(job_id)
    if job is not None:
        return job
    return await jobs_routes.get_job_status(job_id)


@router.get("/api/v1/remotion/jobs/{job_id}/events")
@router.get("/v1/remotion/jobs/{job_id}/events")
async def remotion_job_events(job_id: str) -> StreamingResponse:
    if remotion_job_service.get(job_id) is None:
        raise HTTPException(status_code=404, detail={"code": "REMOTION_JOB_NOT_FOUND", "message": "Remotion job not found."})
    return StreamingResponse(
        remotion_job_service.stream_events(job_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/v1/jobs/{job_id}/events")
@router.get("/v1/jobs/{job_id}/events")
async def unified_job_events(
    job_id: str,
    request: Request,
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    from_id: int | None = Query(None, alias="from_id"),
) -> StreamingResponse:
    if remotion_job_service.get(job_id) is not None:
        return StreamingResponse(
            remotion_job_service.stream_events(job_id),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    return await jobs_routes.stream_job_events(
        job_id,
        request=request,
        last_event_id=last_event_id,
        from_id=from_id,
    )


@router.post("/api/v1/remotion/jobs/{job_id}/cancel")
@router.post("/v1/remotion/jobs/{job_id}/cancel")
async def remotion_cancel_job(job_id: str) -> dict[str, Any]:
    job = await remotion_job_service.cancel(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "REMOTION_JOB_NOT_FOUND", "message": "Remotion job not found."})
    return job


@router.post("/api/v1/jobs/{job_id}/cancel")
@router.post("/v1/jobs/{job_id}/cancel")
async def unified_cancel_job(job_id: str) -> dict[str, Any]:
    job = await remotion_job_service.cancel(job_id)
    if job is not None:
        return job
    return await jobs_routes.cancel_job(job_id)


@router.post("/api/v1/remotion/jobs/{job_id}/resume")
@router.post("/v1/remotion/jobs/{job_id}/resume")
@router.post("/api/v1/jobs/{job_id}/resume")
@router.post("/v1/jobs/{job_id}/resume")
async def remotion_resume_job(job_id: str) -> dict[str, Any]:
    job = remotion_job_service.resume(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "REMOTION_JOB_NOT_FOUND", "message": "Remotion job not found."})
    return job


# ---------------------------------------------------------------------------
# Anime Lip-Sync Studio & Untouched Audio Endpoints
# ---------------------------------------------------------------------------


class AudioExtractBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    action: Literal["extract", "md5", "mux_verify", "download"] = "extract"
    source_path: str | None = Field(None, max_length=500)
    video_path: str | None = Field(None, max_length=500)
    output_path: str | None = Field(None, max_length=500)
    url: str | None = Field(None, max_length=1000)
    mode: Literal["copy", "mp3", "wav"] = "copy"
    audio_only: bool = False


class AnimeLipsyncRenderBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    rig_dir: str = Field(..., max_length=500)
    audio_source_path: str = Field(..., max_length=500)
    shots_spec: list[dict[str, Any]]
    words: list[list[Any]] = Field(default_factory=list)
    duration_sec: float = Field(..., gt=0.5, le=300.0)
    output_mp4: str = Field(..., max_length=500)
    refs_dir: str | None = Field(None, max_length=500)
    title: str | None = Field(None, max_length=120)
    ring_times: list[float] | None = None
    shake_times: list[float] | None = None
    heart_time: float | None = None
    petals_enabled: bool = True
    fps: int = Field(30, ge=24, le=60)
    auto_transcribe: bool = False
    language: str | None = Field(None, max_length=16)
    whisper_model: str = Field("tiny", max_length=32)


@router.get("/api/v1/anime/capabilities")
@router.get("/v1/anime/capabilities")
async def anime_capabilities() -> dict[str, Any]:
    from ..anime_studio import DEFAULT_FONT_PATH, asr_and_stems_status, check_image_edit_capability

    return {
        "ok": True,
        "font_available": DEFAULT_FONT_PATH.exists(),
        "font_path": str(DEFAULT_FONT_PATH),
        "layout": {"canvas": [1080, 1920], "picture": [1080, 1350], "pic_y": 285, "fps": 30},
        "local_media_stack": asr_and_stems_status(),
        **check_image_edit_capability(),
    }


@router.post("/api/v1/audio/transcribe")
@router.post("/v1/audio/transcribe")
async def audio_transcribe_endpoint(body: dict[str, Any]) -> dict[str, Any]:
    from ..tools.anime_studio_tools import AudioTranscribeParams, audio_transcribe_words_handler

    params = AudioTranscribeParams.model_validate(body)
    return await audio_transcribe_words_handler(params)


@router.post("/api/v1/audio/separate")
@router.post("/v1/audio/separate")
async def audio_separate_endpoint(body: dict[str, Any]) -> dict[str, Any]:
    from ..tools.anime_studio_tools import AudioSeparateParams, audio_separate_stems_handler

    params = AudioSeparateParams.model_validate(body)
    return await audio_separate_stems_handler(params)


@router.get("/api/v1/anime/providers/probe")
@router.get("/v1/anime/providers/probe")
async def anime_providers_probe() -> dict[str, Any]:
    from ..anime_studio.provider_probe import probe_media_providers

    return await asyncio.to_thread(probe_media_providers)


@router.post("/api/v1/film/custom/render")
@router.post("/v1/film/custom/render")
async def custom_film_render_endpoint(body: dict[str, Any]) -> dict[str, Any]:
    from ..tools.custom_film_tools import CustomFilmCreateParams, custom_film_create_handler

    params = CustomFilmCreateParams.model_validate(body)
    return await custom_film_create_handler(params)


@router.post("/api/v1/audio/extract")
@router.post("/v1/audio/extract")
async def audio_extract_endpoint(body: AudioExtractBody) -> dict[str, Any]:
    from ..tools.anime_studio_tools import AudioExtractVerifyParams, audio_extract_verify_handler

    params = AudioExtractVerifyParams(**body.model_dump())
    return await audio_extract_verify_handler(params)


@router.post("/api/v1/anime/lipsync/render")
@router.post("/v1/anime/lipsync/render")
async def anime_lipsync_render_endpoint(body: AnimeLipsyncRenderBody) -> dict[str, Any]:
    from ..tools.anime_studio_tools import AnimeLipsyncRenderParams, anime_lipsync_render_handler

    params = AnimeLipsyncRenderParams(**body.model_dump())
    return await anime_lipsync_render_handler(params)
