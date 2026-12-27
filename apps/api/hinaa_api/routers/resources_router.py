"""FastAPI routes for Universal File Intelligence, Persistent Resource Library & Skill Registry."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..resources import SkillActivationState, get_resource_library

router = APIRouter(tags=["Universal Resources"])


class SkillActivatePayload(BaseModel):
    scope: str = "library"  # "conversation" | "project" | "library"


def _identity(request: Request) -> tuple[str, str]:
    tenant_id = request.headers.get("X-Tenant-ID", "default_tenant")
    user_id = request.headers.get("X-User-ID", "default_user")
    return tenant_id, user_id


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
) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    lib = _lib(request)
    try:
        if path:
            content = lib.read_archive_file(resource_id, path, tenant_id=tenant_id, user_id=user_id)
            return {"resource_id": resource_id, "path": path, "content": content, "untrusted": True}
        content = lib.read_content(resource_id, tenant_id=tenant_id, user_id=user_id)
        return {"resource_id": resource_id, "content": content, "untrusted": True}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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


@router.post("/api/resources/{resource_id}/skill/activate")
@router.post("/v1/resources/{resource_id}/skill/activate")
async def activate_skill(resource_id: str, request: Request, payload: SkillActivatePayload) -> dict[str, Any]:
    tenant_id, user_id = _identity(request)
    try:
        rec = _lib(request).set_skill_state(
            resource_id, tenant_id=tenant_id, user_id=user_id, state=SkillActivationState.ACTIVE, scope=payload.scope
        )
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
