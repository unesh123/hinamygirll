"""FastAPI routes for Universal File Intelligence, Persistent Resource Library & Skill Registry."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..persistence.resource_auth import resolve_verified_owner
from ..resources import InsufficientStorageError, SkillActivationState, SkillUsageStage, get_resource_library

router = APIRouter(tags=["Universal Resources"])


class SkillActivatePayload(BaseModel):
    scope: str = "library"  # "conversation" | "project" | "library"
    project_id: Optional[str] = None
    conversation_id: Optional[str] = None


class SkillProposePayload(BaseModel):
    name: str
    description: str = ""
    resource_ids: list[str]
    scope: str = "library"
    project_id: Optional[str] = None
    conversation_id: Optional[str] = None


class SkillUpdatePayload(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    content: Optional[str] = None


class SkillRollbackPayload(BaseModel):
    target_version: Optional[int] = None


class SkillOutcomeVerifyPayload(BaseModel):
    resource_id: str
    output_text: str = ""
    artifact_paths: Optional[list[str]] = None
    conversation_id: Optional[str] = None
    project_id: Optional[str] = None


class ResourceComparePayload(BaseModel):
    resource_ids: list[str]


class QuotaConfigPayload(BaseModel):
    quota_bytes: int


class ResumableUploadInitPayload(BaseModel):
    filename: str
    total_bytes: int
    media_type: str = ""
    expected_sha256: Optional[str] = None
    project_id: Optional[str] = None
    conversation_id: Optional[str] = None


def _identity(request: Request) -> tuple[str, str]:
    return resolve_verified_owner(request)


def _lib(request: Request):
    return getattr(request.app.state, "resource_library", None) or get_resource_library()


@router.post("/api/resources/upload")
@router.post("/v1/resources/upload")
async def upload_resource(
    request: Request,
    file: UploadFile = File(...),
    workspace_id: str = Form("default"),
    project_id: Optional[str] = Form(None),
    conversation_id: Optional[str] = Form(None),
) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    data = await file.read()
    try:
        rec = _lib(request).ingest(
            data=data,
            filename=file.filename or "upload",
            media_type=file.content_type or "",
            tenant_id=tenant_id,
            user_id=user_id,
            workspace_id=workspace_id,
            project_id=project_id,
            conversation_id=conversation_id,
        )
    except InsufficientStorageError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        **rec.summary_dict(),
        "download_url": f"/v1/resources/{rec.resource_id}/download",
        "content_url": f"/v1/resources/{rec.resource_id}/content",
    }


@router.get("/api/resources")
@router.get("/v1/resources")
async def list_resources(
    request: Request,
    category: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    skill_only: bool = Query(False),
    limit: int = Query(100, ge=1, le=500),
) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    items = _lib(request).list_resources(
        tenant_id=tenant_id, user_id=user_id, category=category, query=q, skill_only=skill_only, limit=limit
    )
    return {"status": "ok", "count": len(items), "resources": [r.summary_dict() for r in items]}


@router.get("/api/resources/{resource_id}")
@router.get("/v1/resources/{resource_id}")
async def get_resource(resource_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        rec = _lib(request).get(resource_id, tenant_id=tenant_id, user_id=user_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return rec.summary_dict()


@router.get("/api/resources/{resource_id}/content")
@router.get("/v1/resources/{resource_id}/content")
async def get_resource_content(
    resource_id: str,
    request: Request,
    path: Optional[str] = Query(None, description="Optional file path inside a ZIP resource"),
    offset: int = Query(0, ge=0, description="Character offset for bounded section reads"),
    limit: int = Query(16_000, ge=100, le=100_000, description="Maximum characters to return"),
) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    lib = _lib(request)
    try:
        full = (
            lib.read_archive_file(resource_id, path, tenant_id=tenant_id, user_id=user_id)
            if path
            else lib.read_content(resource_id, tenant_id=tenant_id, user_id=user_id)
        )
        total = len(full)
        sliced = full[offset : offset + limit]
        return {
            "resource_id": resource_id,
            "path": path,
            "content": sliced,
            "offset": offset,
            "limit": limit,
            "total_length": total,
            "has_more": (offset + len(sliced)) < total,
            "untrusted": True,
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/resources/skills/propose")
@router.post("/v1/resources/skills/propose")
async def propose_skill_from_resources(request: Request, payload: SkillProposePayload) -> dict[str, Any]:
    """Bundle related authorized Markdown/instruction files into a draft SKILL.md package for user review."""
    tenant_id, user_id = _identity(request)
    lib = _lib(request)
    if not payload.resource_ids:
        raise HTTPException(status_code=422, detail="Provide at least one resource_id.")
    clean_name = payload.name.strip()[:80]
    if not clean_name:
        raise HTTPException(status_code=422, detail="Skill name is required.")

    sections: list[str] = [
        "---",
        f"name: {clean_name}",
        f"description: {payload.description.strip()[:240] or 'Draft skill composed from uploaded resources.'}",
        "version: 0.1.0",
        "---",
        "",
        f"# {clean_name}",
        "",
        "> Draft skill compiled from authorized library resources. Review before activating.",
        "",
    ]
    sources: list[str] = []
    for rid in payload.resource_ids[:20]:
        try:
            rec = lib.get(rid, tenant_id=tenant_id, user_id=user_id)
            body = lib.read_content(rid, tenant_id=tenant_id, user_id=user_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        sources.append(f"{rec.original_filename} ({rec.resource_id})")
        sections.append(f"## Source: {rec.original_filename}\n\n{body[:20_000]}\n")

    draft_md = "\n".join(sections).encode("utf-8")
    rec = lib.ingest(
        data=draft_md,
        filename="SKILL.md",
        media_type="text/markdown",
        tenant_id=tenant_id,
        user_id=user_id,
    )
    rec.skill_meta["source_resources"] = sources
    rec.skill_scope = payload.scope if payload.scope in {"conversation", "project", "library"} else "library"
    if payload.project_id:
        rec.project_id = payload.project_id
    if payload.conversation_id:
        rec.conversation_id = payload.conversation_id
    with lib._lock:
        lib._save_meta(rec)
    return {"status": "ok", "resource": rec.summary_dict(), "sources": sources}


@router.get("/api/resources/{resource_id}/download")
@router.get("/v1/resources/{resource_id}/download")
async def download_resource(resource_id: str, request: Request):
    tenant_id, user_id = _identity(request)
    lib = _lib(request)
    try:
        rec = lib.get(resource_id, tenant_id=tenant_id, user_id=user_id)
        blob = lib.read_blob_path(resource_id, tenant_id=tenant_id, user_id=user_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return FileResponse(blob, filename=rec.original_filename, media_type=rec.media_type)


@router.get("/api/resources/skills/discover")
@router.get("/v1/resources/skills/discover")
async def discover_skills_metadata(
    request: Request,
    conversation_id: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None),
    query: Optional[str] = Query(None),
) -> dict[str, Any]:
    """Stage 1 progressive discovery: lightweight metadata only (records DISCOVERED stage)."""
    tenant_id, user_id = _identity(request)
    res = _lib(request).load_skills_progressive(
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=conversation_id,
        project_id=project_id,
        query=query,
        context_budget_chars=2000,
        stage=SkillUsageStage.DISCOVERED,
    )
    lightweight = [
        {
            "resource_id": s["resource_id"],
            "filename": s["filename"],
            "version": s["version"],
            "stage": s["stage"],
            "skill_scope": s["skill_scope"],
            "relevance_score": s["relevance_score"],
            "name": (s.get("skill_meta") or {}).get("name"),
            "description": (s.get("skill_meta") or {}).get("description"),
            "depends_on": (s.get("skill_meta") or {}).get("depends_on", []),
            "full_length": s.get("full_length", 0),
        }
        for s in res["skills"]
    ]
    return {
        "status": "ok",
        "count": len(lightweight),
        "conflicts": res["conflicts"],
        "missing_dependencies": res["missing_dependencies"],
        "skills": lightweight,
    }


@router.get("/api/resources/skills/active")
@router.get("/v1/resources/skills/active")
async def list_active_skills(
    request: Request,
    conversation_id: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None),
    query: Optional[str] = Query(None),
    context_budget_chars: int = Query(8000, ge=500, le=32000),
) -> dict[str, Any]:
    """Stage 2 progressive load: returns active skills within explicit context_budget_chars (records LOADED stage)."""
    tenant_id, user_id = _identity(request)
    return _lib(request).load_skills_progressive(
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=conversation_id,
        project_id=project_id,
        query=query,
        context_budget_chars=context_budget_chars,
        stage=SkillUsageStage.LOADED,
    )


@router.post("/api/resources/skills/verify-outcome")
@router.post("/v1/resources/skills/verify-outcome")
async def verify_skill_outcome_endpoint(request: Request, payload: SkillOutcomeVerifyPayload) -> dict[str, Any]:
    """Observably verify whether output satisfies the skill's post-conditions (records VERIFIED | EXECUTED | FAILED)."""
    tenant_id, user_id = _identity(request)
    try:
        return _lib(request).verify_skill_outcome(
            payload.resource_id,
            tenant_id=tenant_id,
            user_id=user_id,
            output_text=payload.output_text,
            artifact_paths=payload.artifact_paths,
            conversation_id=payload.conversation_id,
            project_id=payload.project_id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/api/resources/skills/history")
@router.get("/v1/resources/skills/history")
async def get_skill_usage_history(request: Request, limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    rows = _lib(request).list_skill_usage_history(tenant_id=tenant_id, user_id=user_id, limit=limit)
    return {"status": "ok", "count": len(rows), "history": rows}


@router.get("/api/resources/storage/status")
@router.get("/v1/resources/storage/status")
async def get_resource_storage_status(request: Request) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    return {"status": "ok", **_lib(request).storage_status(tenant_id=tenant_id, user_id=user_id)}


@router.patch("/api/resources/storage/quota")
@router.patch("/v1/resources/storage/quota")
async def update_resource_storage_quota(request: Request, payload: QuotaConfigPayload) -> dict[str, Any]:
    tenant_id, _ = _identity(request)
    try:
        return {"status": "ok", **_lib(request).configure_quota(tenant_id=tenant_id, quota_bytes=payload.quota_bytes)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/resources/storage/cleanup-temp")
@router.post("/v1/resources/storage/cleanup-temp")
async def cleanup_temp_render_storage(request: Request, max_age_seconds: float = Query(0.0, ge=0.0)) -> dict[str, Any]:
    _identity(request)
    return {"status": "ok", **_lib(request).cleanup_temp_renders(max_age_seconds=max_age_seconds)}


@router.post("/api/resources/uploads/init")
@router.post("/v1/resources/uploads/init")
async def init_resumable_upload_endpoint(request: Request, payload: ResumableUploadInitPayload) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        return _lib(request).init_resumable_upload(
            tenant_id=tenant_id,
            user_id=user_id,
            filename=payload.filename,
            total_bytes=payload.total_bytes,
            media_type=payload.media_type,
            expected_sha256=payload.expected_sha256,
            project_id=payload.project_id,
            conversation_id=payload.conversation_id,
        )
    except InsufficientStorageError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/api/resources/uploads/{upload_id}")
@router.patch("/v1/resources/uploads/{upload_id}")
async def append_resumable_upload_chunk_endpoint(
    upload_id: str,
    request: Request,
    offset: int = Query(..., ge=0),
) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    chunk = await request.body()
    try:
        return _lib(request).append_upload_chunk(
            upload_id,
            tenant_id=tenant_id,
            user_id=user_id,
            offset=offset,
            chunk=chunk,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/api/resources/uploads/{upload_id}/complete")
@router.post("/v1/resources/uploads/{upload_id}/complete")
async def complete_resumable_upload_endpoint(upload_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        rec = _lib(request).complete_resumable_upload(upload_id, tenant_id=tenant_id, user_id=user_id)
        return {"status": "ok", "resource": rec.summary_dict()}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/resources/compare")
@router.post("/v1/resources/compare")
async def compare_resources_endpoint(request: Request, payload: ResourceComparePayload) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        return {"status": "ok", **_lib(request).compare_resources(payload.resource_ids, tenant_id=tenant_id, user_id=user_id)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/resources/{resource_id}/sections")
@router.get("/v1/resources/{resource_id}/sections")
async def list_resource_sections_endpoint(resource_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        secs = _lib(request).list_sections(resource_id, tenant_id=tenant_id, user_id=user_id)
        return {"status": "ok", "resource_id": resource_id, "count": len(secs), "sections": secs}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/api/computer/runtimes")
@router.get("/v1/computer/runtimes")
async def get_local_runtimes() -> dict[str, Any]:
    """Honest probe of local computing runtimes (never installs, never fabricates availability)."""
    import shutil
    import subprocess

    specs = [
        ("python", ["python", "--version"]),
        ("node", ["node", "--version"]),
        ("npm", ["npm", "--version"]),
        ("git", ["git", "--version"]),
        ("ffmpeg", ["ffmpeg", "-version"]),
        ("ffprobe", ["ffprobe", "-version"]),
        ("docker", ["docker", "--version"]),
        ("blender", ["blender", "--version"]),
    ]
    items: list[dict[str, Any]] = []
    for name, cmd in specs:
        exe = shutil.which(cmd[0])
        if not exe:
            items.append({"name": name, "installed": False, "version": None, "status": "unavailable"})
            continue
        try:
            proc = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=4, check=False)
            first_line = ((proc.stdout or proc.stderr) or "").splitlines()[0].strip()[:120]
            items.append({
                "name": name,
                "installed": proc.returncode == 0,
                "version": first_line if proc.returncode == 0 else None,
                "status": "ready" if proc.returncode == 0 else "error",
            })
        except Exception as exc:
            items.append({"name": name, "installed": False, "version": None, "status": f"error: {type(exc).__name__}"})
    return {
        "status": "ok",
        "installed_count": sum(1 for i in items if i["installed"]),
        "total": len(items),
        "runtimes": items,
    }


@router.post("/api/resources/{resource_id}/skill/activate")
@router.post("/v1/resources/{resource_id}/skill/activate")
async def activate_skill(resource_id: str, request: Request, payload: SkillActivatePayload) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        lib = _lib(request)
        rec = lib.set_skill_state(
            resource_id, tenant_id=tenant_id, user_id=user_id, state=SkillActivationState.ACTIVE, scope=payload.scope
        )
        if payload.project_id:
            rec.project_id = payload.project_id
        if payload.conversation_id:
            rec.conversation_id = payload.conversation_id
        if payload.project_id or payload.conversation_id:
            with lib._lock:
                lib._save_meta(rec)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "resource": rec.summary_dict()}


@router.post("/api/resources/{resource_id}/skill/disable")
@router.post("/v1/resources/{resource_id}/skill/disable")
async def disable_skill(resource_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        rec = _lib(request).set_skill_state(
            resource_id, tenant_id=tenant_id, user_id=user_id, state=SkillActivationState.DISABLED
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "resource": rec.summary_dict()}


@router.patch("/api/resources/{resource_id}/skill")
@router.patch("/v1/resources/{resource_id}/skill")
async def update_skill(resource_id: str, request: Request, payload: SkillUpdatePayload) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        rec = _lib(request).update_skill(
            resource_id,
            tenant_id=tenant_id,
            user_id=user_id,
            name=payload.name,
            description=payload.description,
            content=payload.content,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "resource": rec.summary_dict()}


@router.post("/api/resources/{resource_id}/skill/rollback")
@router.post("/v1/resources/{resource_id}/skill/rollback")
async def rollback_skill(resource_id: str, request: Request, payload: SkillRollbackPayload) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        rec = _lib(request).rollback_skill(
            resource_id,
            tenant_id=tenant_id,
            user_id=user_id,
            target_version=payload.target_version,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "resource": rec.summary_dict()}


@router.delete("/api/resources/{resource_id}")
@router.delete("/v1/resources/{resource_id}")
async def delete_resource(resource_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        _lib(request).delete(resource_id, tenant_id=tenant_id, user_id=user_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {"status": "ok", "deleted": resource_id}
