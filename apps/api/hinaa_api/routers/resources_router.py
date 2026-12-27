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
    project_id: Optional[str] = None
    conversation_id: Optional[str] = None


class SkillProposePayload(BaseModel):
    name: str
    description: str = ""
    resource_ids: list[str]
    scope: str = "library"
    project_id: Optional[str] = None
    conversation_id: Optional[str] = None


def _identity(request: Request) -> tuple[str, str]:
    """Derive resource ownership from server-verified identity; fail closed on edge traffic.

    When the request came through a public edge proxy (cf-connecting-ip, cf-ray,
    non-local Host), client-supplied X-Tenant-ID / X-User-ID headers are NEVER
    trusted and must be backed by server-verified AuthContext.
    """
    from ..persistence.auth import reached_through_edge, resolve_auth

    cached = getattr(getattr(request, "state", None), "hinaa_auth", None)
    if cached is not None and getattr(cached, "user_id", None):
        return (getattr(cached, "tenant_id", None) or cached.user_id), cached.user_id

    app_state = getattr(getattr(request, "app", None), "state", None)
    settings = getattr(app_state, "settings", None) if app_state is not None else None
    memory = getattr(app_state, "memory", None) if app_state is not None else None

    if reached_through_edge(request):
        if settings is None or memory is None:
            raise HTTPException(
                status_code=401,
                detail="Verified authentication is required for edge-routed resource access.",
            )
        try:
            ctx = resolve_auth(request, settings, memory, allow_default_subject=False)
            return ctx.tenant_id, ctx.user_id
        except Exception as exc:
            status_code = getattr(exc, "status_code", 401)
            raise HTTPException(status_code=status_code, detail="Authentication required.") from exc

    # On loopback/local dev, still prefer verified auth when configured in clerk/oidc mode.
    if settings is not None and memory is not None and getattr(settings, "auth_mode", "dev") in {"clerk", "oidc"}:
        try:
            ctx = resolve_auth(request, settings, memory, allow_default_subject=True)
            return ctx.tenant_id, ctx.user_id
        except Exception as exc:
            status_code = getattr(exc, "status_code", 401)
            raise HTTPException(status_code=status_code, detail="Authentication required.") from exc

    # Local loopback dev / isolated test fixture fallback.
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


@router.get("/api/resources/skills/active")
@router.get("/v1/resources/skills/active")
async def list_active_skills(
    request: Request,
    conversation_id: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None),
    query: Optional[str] = Query(None),
) -> dict[str, Any]:
    """Return ONLY active, authorized skills matching the caller's scope (library | project | conversation)."""
    tenant_id, user_id = _identity(request)
    lib = _lib(request)
    all_skills = lib.list_resources(tenant_id=tenant_id, user_id=user_id, skill_only=True, limit=200)
    q_tokens = [t for t in (query or "").lower().split() if len(t) >= 3]
    matched: list[dict[str, Any]] = []
    for rec in all_skills:
        if rec.skill_state != SkillActivationState.ACTIVE:
            continue
        scope = rec.skill_scope or "library"
        if scope == "conversation" and (not conversation_id or rec.conversation_id != conversation_id):
            continue
        if scope == "project" and (not project_id or rec.project_id != project_id):
            continue
        content = lib.read_content(rec.resource_id, tenant_id=tenant_id, user_id=user_id)
        hay = f"{rec.original_filename} {rec.skill_meta.get('name', '')} {rec.skill_meta.get('description', '')} {content[:4000]}".lower()
        score = sum(1 for tok in q_tokens if tok in hay) if q_tokens else 1
        if q_tokens and score == 0:
            continue
        matched.append({
            "resource_id": rec.resource_id,
            "filename": rec.original_filename,
            "skill_meta": rec.skill_meta,
            "skill_scope": scope,
            "project_id": rec.project_id,
            "conversation_id": rec.conversation_id,
            "relevance_score": score,
            "instructions": content[:8000],
            "untrusted": True,
        })
    matched.sort(key=lambda x: x["relevance_score"], reverse=True)
    return {"status": "ok", "count": len(matched), "skills": matched}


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
