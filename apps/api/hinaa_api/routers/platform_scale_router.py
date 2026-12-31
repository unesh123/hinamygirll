"""Unified router for Full-Stack Scaffolding, Durable Async Job Queue, and Deploy Adapters."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..builder.fullstack_runtime import detect_project_stack, verify_fullstack_project
from ..builder.fullstack_scaffold import scaffold_fullstack_project
from ..builder.game_scaffold import scaffold_playable_game
from ..builder.project_runner import verify_computer_project
from ..computer.service import get_computer_service
from ..deploy.adapters import (
    DeployTarget,
    build_deploy_manifest,
    collect_workspace_files,
    deploy_cloudflare_pages_live,
    deploy_github_pr_live,
    deploy_vercel_live,
    list_deploy_providers,
    poll_vercel_deployment,
)
from ..deploy.harness_checkpoint import get_checkpoint_store
from ..deploy.sftp_adapter import Protocol as SftpProtocol, build_local_sync_plan, execute_sync
from ..deploy.vault import get_deploy_vault
from ..jobs.queue_service import JobKind, get_job_queue
from ..media.deep_video_analyzer import (
    analyze_video_deep,
    download_and_analyze_url,
    get_analysis_contact_sheet_path,
    probe_video_ml_capabilities,
)
from ..memory.lessons import LessonsStore
from ..music.pipeline import resolve_confined_media_path, resolve_media_asset_path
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
    target: DeployTarget = "vercel"
    projectId: str = Field(..., min_length=1, max_length=80)
    live: bool = False
    approved: bool = False
    environment: Literal["preview", "production"] = "preview"
    githubOwner: str | None = None
    githubRepo: str | None = None
    baseBranch: str = "main"
    prTitle: str | None = None


class DeployCredentialIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str = Field(..., min_length=2, max_length=64)
    value: str = Field(..., min_length=1, max_length=4096)


class SftpPlanIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    projectId: str = Field(..., min_length=1, max_length=80)
    remoteDir: str = Field(default="/public_html/app", min_length=1, max_length=240)
    protocol: SftpProtocol = "ftps"
    allowInsecureFtp: bool = False


class SftpSyncIn(SftpPlanIn):
    host: str | None = None
    port: int | None = None
    username: str | None = None
    password: str | None = None
    approved: bool = False


class FullstackVerifyIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    projectId: str = Field(..., min_length=1, max_length=80)
    highSecurity: bool = False
    runPlaywright: bool = False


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


# ── Encrypted Deploy Vault, Real Vercel/GitHub/Cloudflare & SFTP/FTPS ────────
@router.get("/api/v1/deploy/providers")
@router.get("/v1/deploy/providers")
async def deploy_providers(request: Request) -> dict[str, Any]:
    vault_status = None
    try:
        tenant_id, user_id = resolve_verified_owner(request)
        vault_status = get_deploy_vault().list_status(tenant_id=tenant_id, user_id=user_id)
    except HTTPException:
        vault_status = None
    return {"status": "ok", "providers": list_deploy_providers(vault_status)}


@router.get("/api/v1/deploy/credentials")
@router.get("/v1/deploy/credentials")
async def get_deploy_credentials(request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    return {"status": "ok", "credentials": get_deploy_vault().list_status(tenant_id=tenant_id, user_id=user_id)}


@router.put("/api/v1/deploy/credentials")
@router.put("/v1/deploy/credentials")
async def put_deploy_credential(request: Request, body: DeployCredentialIn) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        saved = get_deploy_vault().set_secret(tenant_id=tenant_id, user_id=user_id, key_name=body.key, value=body.value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "credential": saved}


@router.delete("/api/v1/deploy/credentials/{key_name}")
@router.delete("/v1/deploy/credentials/{key_name}")
async def delete_deploy_credential(key_name: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    removed = get_deploy_vault().delete_secret(tenant_id=tenant_id, user_id=user_id, key_name=key_name)
    return {"status": "ok", "key": key_name.upper(), "deleted": removed}


@router.get("/api/v1/deploy/history")
@router.get("/v1/deploy/history")
async def get_deploy_history(request: Request, limit: int = Query(30, ge=1, le=100)) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    return {"status": "ok", "items": get_deploy_vault().list_history(tenant_id=tenant_id, user_id=user_id, limit=limit)}


async def _run_deploy_action(request: Request, body: DeployPreviewIn) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    comp = get_computer_service()
    vault = get_deploy_vault()
    vault_status = vault.list_status(tenant_id=tenant_id, user_id=user_id)
    listing = comp.list_files(tenant_id=tenant_id, user_id=user_id, project_id=body.projectId)
    manifest = build_deploy_manifest(
        target=body.target,
        project_id=body.projectId,
        files=listing.get("files") or [],
        vault_status=vault_status,
    )
    if not body.live:
        return {"status": "ok", "manifest": manifest}

    if not manifest["configured"]:
        raise HTTPException(
            status_code=503,
            detail=(
                f"Live deploy to {manifest['targetName']} requires credentials in your encrypted Vault or server env: "
                f"{', '.join(manifest['missingEnv'])}."
            ),
        )
    if not body.approved:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "approval_required",
                "message": f"Confirm approval (approved=true) before deploying '{body.projectId}' live to {manifest['targetName']}.",
                "manifest": manifest,
            },
        )

    fdir = comp._files_dir(tenant_id, user_id, body.projectId)
    files_with_bytes = collect_workspace_files(fdir)
    if not files_with_bytes:
        raise HTTPException(status_code=400, detail=f"Workspace '{body.projectId}' has no deployable files.")

    try:
        if body.target == "vercel":
            tok = vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="VERCEL_TOKEN") or ""
            team = vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="VERCEL_TEAM_ID")
            result = await deploy_vercel_live(
                token=tok,
                project_name=body.projectId,
                files=files_with_bytes,
                team_id=team,
                target_env=body.environment,
            )
        elif body.target == "github-pr":
            tok = vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="GITHUB_TOKEN") or ""
            owner = (body.githubOwner or vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="GITHUB_OWNER") or "").strip()
            repo = (body.githubRepo or vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="GITHUB_REPO") or "").strip()
            result = await deploy_github_pr_live(
                token=tok,
                owner=owner,
                repo=repo,
                project_id=body.projectId,
                files=files_with_bytes,
                base_branch=body.baseBranch or "main",
                title=body.prTitle,
            )
        else:
            tok = vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="CLOUDFLARE_API_TOKEN") or ""
            acct = vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="CLOUDFLARE_ACCOUNT_ID") or ""
            result = await deploy_cloudflare_pages_live(
                api_token=tok,
                account_id=acct,
                project_name=body.projectId,
                files=files_with_bytes,
            )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        vault.record_deploy(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=body.projectId,
            target=body.target,
            mode="live",
            status="failed",
            url=None,
            detail={"error": str(exc)[:400]},
        )
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    receipt = vault.record_deploy(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=body.projectId,
        target=body.target,
        mode="live",
        status=str(result.get("readyState") or "submitted"),
        url=result.get("url"),
        detail=result,
    )
    return {"status": "ok", "deploy": result, "receipt": receipt}


@router.post("/api/v1/deploy/preview")
@router.post("/v1/deploy/preview")
async def deploy_preview(request: Request, body: DeployPreviewIn) -> dict[str, Any]:
    return await _run_deploy_action(request, body)


@router.post("/api/v1/deploy/execute")
@router.post("/v1/deploy/execute")
async def deploy_execute(request: Request, body: DeployPreviewIn) -> dict[str, Any]:
    body.live = True
    return await _run_deploy_action(request, body)


@router.get("/api/v1/deploy/vercel/{deployment_id}")
@router.get("/v1/deploy/vercel/{deployment_id}")
async def vercel_deploy_status(deployment_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    vault = get_deploy_vault()
    tok = vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="VERCEL_TOKEN")
    team = vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="VERCEL_TEAM_ID")
    if not tok:
        raise HTTPException(status_code=503, detail="VERCEL_TOKEN is not configured in Vault or server env.")
    try:
        info = await poll_vercel_deployment(token=tok, deployment_id=deployment_id, team_id=team)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"status": "ok", "deployment": info}


@router.post("/api/v1/deploy/sftp/plan")
@router.post("/v1/deploy/sftp/plan")
async def sftp_plan(request: Request, body: SftpPlanIn) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    fdir = get_computer_service()._files_dir(tenant_id, user_id, body.projectId)
    files = collect_workspace_files(fdir)
    try:
        plan = build_local_sync_plan(
            files=files,
            remote_dir=body.remoteDir,
            protocol=body.protocol,
            allow_insecure_ftp=body.allowInsecureFtp,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "plan": plan}


@router.post("/api/v1/deploy/sftp/sync")
@router.post("/v1/deploy/sftp/sync")
async def sftp_sync(request: Request, body: SftpSyncIn) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    vault = get_deploy_vault()
    host = (body.host or vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="SFTP_HOST", env_fallback=False) or "").strip()
    user = (body.username or vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="SFTP_USER", env_fallback=False) or "").strip()
    passwd = (body.password or vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="SFTP_PASSWORD", env_fallback=False) or "").strip()
    port_raw = body.port or int(vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="SFTP_PORT", env_fallback=False) or (22 if body.protocol == "sftp" else 21))
    remote_dir = (body.remoteDir or vault.get_secret(tenant_id=tenant_id, user_id=user_id, key_name="SFTP_REMOTE_DIR", env_fallback=False) or "/public_html/app").strip()
    if not body.approved:
        raise HTTPException(status_code=409, detail="Explicit approval (approved=true) is required before SFTP/FTPS upload.")
    if not host or not user or not passwd:
        raise HTTPException(status_code=503, detail="Save SFTP_HOST, SFTP_USER, and SFTP_PASSWORD in Vault (or pass explicitly) first.")
    fdir = get_computer_service()._files_dir(tenant_id, user_id, body.projectId)
    files = collect_workspace_files(fdir)
    try:
        res = execute_sync(
            host=host,
            port=int(port_raw),
            username=user,
            password=passwd,
            remote_dir=remote_dir,
            files=files,
            protocol=body.protocol,
            allow_insecure_ftp=body.allowInsecureFtp,
            approved=body.approved,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(exc)[:400]) from exc

    receipt = vault.record_deploy(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=body.projectId,
        target=f"{body.protocol}-sync",
        mode="live",
        status="uploaded",
        url=f"{body.protocol}://{host}{res['remoteDir']}",
        detail=res,
    )
    return {"status": "ok", "sync": res, "receipt": receipt}


# ── Full-Stack Stack Detection, Migration Validation & Replay Checkpoints ────
@router.get("/api/v1/fullstack/projects/{project_id}/stack")
@router.get("/v1/fullstack/projects/{project_id}/stack")
async def fullstack_detect(project_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    fdir = get_computer_service()._files_dir(tenant_id, user_id, project_id)
    return {"status": "ok", "projectId": project_id, **detect_project_stack(fdir)}


@router.post("/api/v1/fullstack/verify")
@router.post("/v1/fullstack/verify")
async def fullstack_verify(request: Request, body: FullstackVerifyIn) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    return verify_fullstack_project(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=body.projectId,
        high_security=body.highSecurity,
        run_playwright=body.runPlaywright,
    )


@router.get("/api/v1/harness/runs/{run_id}/checkpoints")
@router.get("/v1/harness/runs/{run_id}/checkpoints")
async def harness_run_checkpoints(run_id: str, request: Request) -> dict[str, Any]:
    resolve_verified_owner(request)
    items = get_checkpoint_store().list_run(run_id)
    return {"status": "ok", "runId": run_id, "count": len(items), "items": items}


# ── Playable Game Scaffolder & Real Build/Test/Playwright Runner ─────────────
class ScaffoldGameIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    projectId: str | None = None
    gameTitle: str = Field(default="NEON DRIFT", min_length=1, max_length=48)
    accent: str = Field(default="#38bdf8", max_length=16)
    secondary: str = Field(default="#a78bfa", max_length=16)
    conversationId: str | None = None


class VerifyProjectIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    projectId: str = Field(..., min_length=1, max_length=80)
    highSecurity: bool = False
    runPlaywright: bool = True
    isGame: bool = False


@router.post("/api/v1/build/scaffold-game")
@router.post("/v1/build/scaffold-game")
async def build_scaffold_game(request: Request, body: ScaffoldGameIn) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    res = scaffold_playable_game(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=body.projectId or body.gameTitle,
        game_title=body.gameTitle,
        accent=body.accent,
        secondary=body.secondary,
        conversation_id=body.conversationId,
    )
    return {"status": "ok", **res}


@router.post("/api/v1/build/verify-project")
@router.post("/v1/build/verify-project")
async def build_verify_project(request: Request, body: VerifyProjectIn) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    res = await asyncio.to_thread(
        verify_computer_project,
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=body.projectId,
        high_security=body.highSecurity,
        run_playwright=body.runPlaywright,
        is_game=body.isGame,
    )
    if res.get("status") == "blocked":
        raise HTTPException(status_code=503, detail=res.get("error") or "Docker sandbox unavailable.")
    if res.get("status") == "error":
        raise HTTPException(status_code=404, detail=res.get("error") or "Project not found.")
    preview = res.get("preview")
    if isinstance(preview, dict) and str(preview.get("liveUrl") or "").startswith("/"):
        preview["liveUrl"] = f"{str(request.base_url).rstrip('/')}{preview['url']}"
    return res


# ── Deep Video Analyzer (FFmpeg + OpenCV + Librosa + Faster-Whisper) ─────────
class AnalyzeVideoIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    assetId: str | None = None
    filePath: str | None = None
    transcribe: bool = False
    whisperModel: str = Field(default="tiny", max_length=24)
    sceneThreshold: float = Field(default=0.28, ge=0.1, le=0.8)


@router.get("/api/v1/video/capabilities")
@router.get("/v1/video/capabilities")
async def video_capabilities() -> dict[str, Any]:
    return {"status": "ok", "capabilities": probe_video_ml_capabilities()}


@router.post("/api/v1/video/analyze-deep")
@router.post("/v1/video/analyze-deep")
async def video_analyze_deep(request: Request, body: AnalyzeVideoIn) -> dict[str, Any]:
    tenant_id, _user_id = resolve_verified_owner(request)
    target = None
    if body.assetId:
        target, _ = resolve_media_asset_path(body.assetId, tenant_id)
        if not target:
            raise HTTPException(status_code=404, detail=f"Video asset '{body.assetId}' not found.")
    elif body.filePath:
        target = resolve_confined_media_path(body.filePath, code="BAD_VIDEO_PATH", label="Video")
    else:
        raise HTTPException(status_code=400, detail="Provide assetId or filePath.")
    try:
        return await asyncio.to_thread(
            analyze_video_deep,
            video_path=target,
            transcribe=body.transcribe,
            whisper_model=body.whisperModel,
            scene_threshold=body.sceneThreshold,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/api/v1/video/analyses/{analysis_id}/contact-sheet")
@router.get("/v1/video/analyses/{analysis_id}/contact-sheet")
async def video_analysis_contact_sheet(analysis_id: str) -> FileResponse:
    try:
        path = get_analysis_contact_sheet_path(analysis_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path=str(path), media_type="image/png", filename=f"{analysis_id}-contact-sheet.png")


class DownloadAnalyzeIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = Field(..., min_length=8, max_length=2000)
    transcribe: bool = False
    whisperModel: str = Field(default="tiny", max_length=24)


@router.post("/api/v1/video/download-and-analyze")
@router.post("/v1/video/download-and-analyze")
async def video_download_and_analyze(body: DownloadAnalyzeIn) -> dict[str, Any]:
    from .web_tools_router import WebToolError, assert_public_url

    try:
        safe_url = await assert_public_url(body.url)
    except WebToolError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    res = await asyncio.to_thread(
        download_and_analyze_url,
        url=safe_url,
        transcribe=body.transcribe,
        whisper_model=body.whisperModel,
    )
    if res.get("status") == "unavailable":
        raise HTTPException(status_code=503, detail=res.get("reason") or "yt-dlp unavailable")
    if res.get("status") == "blocked_or_failed":
        raise HTTPException(status_code=422, detail=res.get("error") or "Could not download public video from URL.")
    return res


# ── Continuous Learning Lessons (wraps existing SQLite FTS5 LessonsStore) ────
class LessonIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    topic: str = Field(..., min_length=1, max_length=120)
    failurePattern: str = Field(..., min_length=1, max_length=600)
    fixPattern: str = Field(..., min_length=1, max_length=800)


@router.get("/api/v1/skills/builtin")
@router.get("/v1/skills/builtin")
async def get_builtin_skills() -> dict[str, Any]:
    from ..skills_registry import list_builtin_skills

    items = list_builtin_skills()
    return {"status": "ok", "count": len(items), "items": items}


@router.get("/api/v1/learning/lessons")
@router.get("/v1/learning/lessons")
async def list_learning_lessons(q: str = Query("", max_length=200), limit: int = Query(25, ge=1, le=100)) -> dict[str, Any]:
    store = LessonsStore()
    if q.strip():
        records = store.retrieve_lessons(q.strip(), k=limit)
    else:
        records = store.list_recent(limit=limit)
    items = [
        {
            "id": r.id,
            "topic": r.topic,
            "failure_pattern": r.failure_pattern,
            "fix_pattern": r.fix_pattern,
            "hits": r.hits,
            "score": round(float(r.score), 3),
            "created_at": r.created_at,
            "last_used_at": r.last_used_at,
        }
        for r in records
    ]
    return {"status": "ok", "items": items}


@router.post("/api/v1/learning/lessons", status_code=201)
@router.post("/v1/learning/lessons", status_code=201)
async def capture_learning_lesson(body: LessonIn) -> dict[str, Any]:
    store = LessonsStore()
    lesson_id = store.record_lesson(
        topic=body.topic,
        failure_pattern=body.failurePattern,
        fix_pattern=body.fixPattern,
    )
    return {"status": "ok", "id": lesson_id}


@router.delete("/api/v1/learning/lessons/{lesson_id}")
@router.delete("/v1/learning/lessons/{lesson_id}")
async def delete_learning_lesson(lesson_id: int) -> dict[str, Any]:
    store = LessonsStore()
    with store._connect() as conn:
        cur = conn.execute("DELETE FROM lessons WHERE id = ?", (lesson_id,))
        deleted = cur.rowcount
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Lesson {lesson_id} not found.")
    return {"status": "ok", "deleted": lesson_id}
