"""Unified router for Full-Stack Scaffolding, Durable Async Job Queue, and Deploy Adapters."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..builder.fullstack_scaffold import scaffold_fullstack_project
from ..computer.service import get_computer_service
from ..deploy.adapters import DeployTarget, build_deploy_manifest, list_deploy_providers
from ..jobs.queue_service import JobKind, get_job_queue
from ..persistence.resource_auth import resolve_verified_owner

router = APIRouter(tags=["Full-Stack Builder, Queue & Deploy"])


class ScaffoldIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    projectId: str | None = None
    appName: str = Field(..., min_length=1, max_length=80)
    tagline: str = Field(default="Modern full-stack web application built with HINA.", max_length=200)
    accent: str = Field(default="#38bdf8", max_length=16)
    pages: list[str] = Field(default_factory=lambda: ["Home", "Catalog", "About", "Contact"])
    entities: list[str] = Field(default_factory=lambda: ["items", "inquiries"])
    conversationId: str | None = None


class EnqueueJobIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: JobKind
    payload: dict[str, Any] = Field(default_factory=dict)


class DeployPreviewIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    target: DeployTarget = "cloudflare-pages"
    projectId: str = Field(..., min_length=1, max_length=80)
    live: bool = False


# ── Multi-File Full-Stack Project Scaffolder ──────────────────────────────────
@router.post("/api/v1/build/scaffold")
@router.post("/v1/build/scaffold")
async def build_scaffold(request: Request, body: ScaffoldIn) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    res = scaffold_fullstack_project(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=body.projectId or body.appName,
        app_name=body.appName,
        tagline=body.tagline,
        accent=body.accent,
        pages=body.pages,
        entities=body.entities,
        conversation_id=body.conversationId,
    )
    return {"status": "ok", **res}


# ── Durable Async Background Job Queue (`/api/v1/queue/jobs*`) ────────────────
@router.post("/api/v1/queue/jobs")
@router.post("/v1/queue/jobs")
async def enqueue_queue_job(request: Request, body: EnqueueJobIn) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    q = getattr(request.app.state, "durable_job_queue", None) or get_job_queue()
    try:
        job = q.enqueue(tenant_id=tenant_id, user_id=user_id, kind=body.kind, payload=body.payload)
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    return {"status": "ok", "job": job}


@router.get("/api/v1/queue/jobs")
@router.get("/v1/queue/jobs")
async def list_queue_jobs(request: Request, limit: int = Query(30, ge=1, le=100)) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    q = getattr(request.app.state, "durable_job_queue", None) or get_job_queue()
    return {"status": "ok", "jobs": q.list_jobs(tenant_id=tenant_id, user_id=user_id, limit=limit)}


@router.get("/api/v1/queue/jobs/{job_id}")
@router.get("/v1/queue/jobs/{job_id}")
async def get_queue_job(request: Request, job_id: str) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    q = getattr(request.app.state, "durable_job_queue", None) or get_job_queue()
    try:
        job = q.get(job_id, tenant_id=tenant_id, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return {"status": "ok", "job": job}


@router.get("/api/v1/queue/jobs/{job_id}/events")
@router.get("/v1/queue/jobs/{job_id}/events")
async def stream_queue_job_events(request: Request, job_id: str) -> StreamingResponse:
    tenant_id, user_id = resolve_verified_owner(request)
    q = getattr(request.app.state, "durable_job_queue", None) or get_job_queue()

    async def _gen():
        last_key = ""
        for _ in range(180):
            if await request.is_disconnected():
                return
            try:
                job = q.get(job_id, tenant_id=tenant_id, user_id=user_id)
            except PermissionError as exc:
                yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
                return
            if job is None:
                yield f"data: {json.dumps({'type': 'error', 'message': 'Job not found'})}\n\n"
                return
            cur_key = f"{job.get('status')}:{job.get('progress')}:{job.get('phase')}"
            if cur_key != last_key:
                last_key = cur_key
                yield f"data: {json.dumps({'type': 'job', 'job': job})}\n\n"
            if job.get("status") in {"completed", "failed", "cancelled", "interrupted"}:
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(_gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/api/v1/queue/jobs/{job_id}/artifact")
@router.get("/v1/queue/jobs/{job_id}/artifact")
async def download_queue_job_artifact(request: Request, job_id: str) -> FileResponse:
    tenant_id, user_id = resolve_verified_owner(request)
    q = getattr(request.app.state, "durable_job_queue", None) or get_job_queue()
    try:
        path, media_type = q.get_artifact_path(job_id, tenant_id=tenant_id, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path=str(path), media_type=media_type, filename=path.name)


@router.post("/api/v1/queue/jobs/{job_id}/cancel")
@router.post("/v1/queue/jobs/{job_id}/cancel")
async def cancel_queue_job(request: Request, job_id: str) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    q = getattr(request.app.state, "durable_job_queue", None) or get_job_queue()
    try:
        job = q.cancel(job_id, tenant_id=tenant_id, user_id=user_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "ok", "job": job}


# ── One-Click Deploy Adapters (Dry-Run Ready, Fail-Closed Without Tokens) ─────
@router.get("/api/v1/deploy/providers")
@router.get("/v1/deploy/providers")
async def deploy_providers() -> dict[str, Any]:
    return {"status": "ok", "providers": list_deploy_providers()}


@router.post("/api/v1/deploy/preview")
@router.post("/v1/deploy/preview")
async def deploy_preview(request: Request, body: DeployPreviewIn) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    comp = get_computer_service()
    listing = comp.list_files(tenant_id=tenant_id, user_id=user_id, project_id=body.projectId)
    manifest = build_deploy_manifest(
        target=body.target,
        project_id=body.projectId,
        files=listing.get("files") or [],
    )
    if body.live:
        if not manifest["configured"]:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"Live deploy to {manifest['targetName']} requires credentials in server environment: "
                    f"{', '.join(manifest['missingEnv'])}. Run with live=false for a dry-run bundle manifest."
                ),
            )
        raise HTTPException(
            status_code=501,
            detail=f"Live API upload for {manifest['targetName']} requires explicit staging approval. Dry-run manifest verified.",
        )
    return {"status": "ok", "manifest": manifest}
