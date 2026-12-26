"""REST API router for HINA Phase 3 Music & Beat Pipeline."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..creative import CreativeOperation, creative_asset_manager
from ..errors import HinaaError
from ..music.pipeline import (
    analyze_music_track,
    generate_music_track,
    get_music_capabilities,
    list_music_tracks,
    prepare_soundtrack,
)

router = APIRouter(tags=["music"])

_MAX_UPLOAD_BYTES = 250 * 1024 * 1024
_ALLOWED_UPLOAD_EXTS = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".mp4", ".webm", ".mov"}


class MusicGenerateBody(BaseModel):
    prompt: str = Field("", max_length=2000)
    preset: str = Field("kinetic_pulse", max_length=40)
    duration_seconds: float = Field(15.0, ge=1.0, le=90.0)
    bpm: float | None = Field(None, ge=55.0, le=190.0)
    key: str | None = Field(None, max_length=32)
    seed: int | None = None
    output_format: Literal["mp3", "wav"] = "mp3"
    normalize_lufs: bool = True
    target_lufs: float = Field(-14.0, ge=-24.0, le=-6.0)
    provider: Literal["auto", "local_dsp", "elevenlabs"] = "auto"
    title: str | None = Field(None, max_length=120)


class MusicPrepareBody(BaseModel):
    music_asset_id: str | None = Field(None, max_length=120)
    music_path: str | None = Field(None, max_length=500)
    voiceover_asset_id: str | None = Field(None, max_length=120)
    voiceover_path: str | None = Field(None, max_length=500)
    start_seconds: float = Field(0.0, ge=0.0, le=3600.0)
    duration_seconds: float | None = Field(None, ge=0.5, le=90.0)
    fade_in_sec: float = Field(0.35, ge=0.0, le=5.0)
    fade_out_sec: float = Field(1.2, ge=0.0, le=8.0)
    music_gain_db: float = Field(0.0, ge=-24.0, le=12.0)
    ducking_db: float = Field(-10.0, ge=-24.0, le=-2.0)
    target_lufs: float = Field(-14.0, ge=-24.0, le=-6.0)
    output_format: Literal["mp3", "wav"] = "mp3"
    lyrics: list[str] | None = None


@router.get("/api/v1/music/capabilities")
@router.get("/v1/music/capabilities")
async def music_capabilities() -> dict[str, Any]:
    return get_music_capabilities()


@router.get("/api/v1/music/tracks")
@router.get("/v1/music/tracks")
async def music_tracks(request: Request, limit: int = Query(30, ge=1, le=100)) -> dict[str, Any]:
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    tracks = list_music_tracks(tenant_id=tenant_id, limit=limit)
    return {"tracks": tracks, "count": len(tracks)}


@router.post("/api/v1/music/generate")
@router.post("/v1/music/generate")
async def music_generate(body: MusicGenerateBody, request: Request) -> dict[str, Any]:
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    user_id = request.headers.get("X-User-ID", "default_user")
    try:
        res = await generate_music_track(
            prompt=body.prompt,
            preset=body.preset,
            duration_seconds=body.duration_seconds,
            bpm=body.bpm,
            key=body.key,
            seed=body.seed,
            output_format=body.output_format,
            normalize_lufs=body.normalize_lufs,
            target_lufs=body.target_lufs,
            provider=body.provider,
            title=body.title,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        return {"status": "ok", **res}
    except HinaaError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.post("/api/v1/music/analyze")
@router.post("/v1/music/analyze")
async def music_analyze(request: Request) -> dict[str, Any]:
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    user_id = request.headers.get("X-User-ID", "default_user")
    ctype = (request.headers.get("content-type") or "").lower()

    try:
        if "multipart/form-data" in ctype:
            form = await request.form()
            up = form.get("file")
            if up is None or not hasattr(up, "read"):
                raise HTTPException(status_code=400, detail="Missing 'file' upload in multipart form.")
            raw_bytes = await up.read()
            if not raw_bytes:
                raise HTTPException(status_code=400, detail="Uploaded media file is empty.")
            if len(raw_bytes) > _MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Uploaded media exceeds 40 MB limit.")
            fname = Path(getattr(up, "filename", None) or "upload.mp3").name
            ext = Path(fname).suffix.lower()
            if ext not in _ALLOWED_UPLOAD_EXTS:
                raise HTTPException(status_code=415, detail=f"Unsupported audio/video extension '{ext}'.")
            target_scenes = int(form.get("target_scenes") or 4)
            extract_flag = str(form.get("extract_video_audio_asset") or "").lower() in ("1", "true", "yes")
            stored = creative_asset_manager.store_asset(
                raw_bytes,
                filename=fname,
                operation=CreativeOperation.AUDIO_EXTRACT if ext in (".mp4", ".webm", ".mov") else CreativeOperation.AUDIO_MASTER,
                provider="user_upload",
                model_version="1.0",
                tenant_id=tenant_id,
                user_id=user_id,
            )
            res = await asyncio.to_thread(
                analyze_music_track,
                asset_id=stored.asset_id,
                target_scenes=target_scenes,
                extract_video_audio_asset=extract_flag,
                tenant_id=tenant_id,
                user_id=user_id,
                extra_meta={"title": fname, "provider": "user_upload"},
            )
            return {
                "status": "ok",
                "uploaded_asset_id": stored.asset_id,
                "download_url": f"/v1/creative/assets/{res.get('asset_id') or stored.asset_id}/download",
                **res,
            }

        payload = await request.json()
        res = await asyncio.to_thread(
            analyze_music_track,
            asset_id=payload.get("asset_id"),
            file_path=payload.get("file_path"),
            target_scenes=int(payload.get("target_scenes") or 4),
            extract_video_audio_asset=bool(payload.get("extract_video_audio_asset", False)),
            tenant_id=tenant_id,
            user_id=user_id,
        )
        return {"status": "ok", **res}
    except HTTPException:
        raise
    except HinaaError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/api/v1/music/prepare")
@router.post("/v1/music/prepare")
async def music_prepare(body: MusicPrepareBody, request: Request) -> dict[str, Any]:
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    user_id = request.headers.get("X-User-ID", "default_user")
    try:
        res = await asyncio.to_thread(
            prepare_soundtrack,
            music_asset_id=body.music_asset_id,
            music_path=body.music_path,
            voiceover_asset_id=body.voiceover_asset_id,
            voiceover_path=body.voiceover_path,
            start_seconds=body.start_seconds,
            duration_seconds=body.duration_seconds,
            fade_in_sec=body.fade_in_sec,
            fade_out_sec=body.fade_out_sec,
            music_gain_db=body.music_gain_db,
            ducking_db=body.ducking_db,
            target_lufs=body.target_lufs,
            output_format=body.output_format,
            lyrics=body.lyrics,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        return {"status": "ok", **res}
    except HinaaError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc
