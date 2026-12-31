"""FastAPI routes for HINA's Persistent Personal Computer (`/v1/computer/*`)."""
from __future__ import annotations

import shlex
from typing import Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from ..computer import PersistentComputerService, get_computer_service
from ..persistence.resource_auth import resolve_verified_owner
from ..resources import InsufficientStorageError, get_resource_library

router = APIRouter(tags=["Persistent Computer"])


def _svc(request: Request) -> PersistentComputerService:
    return getattr(request.app.state, "computer_service", None) or get_computer_service()


def _lib(request: Request):
    return getattr(request.app.state, "resource_library", None) or get_resource_library()


class ProjectCreatePayload(BaseModel):
    project_id: str
    title: Optional[str] = None
    conversation_id: Optional[str] = None


class FileWritePayload(BaseModel):
    path: str
    content: str = ""
    conversation_id: Optional[str] = None


class FileEditPayload(BaseModel):
    path: str
    target: str
    replacement: str = ""
    replace_all: bool = False
    conversation_id: Optional[str] = None


class MkdirPayload(BaseModel):
    path: str


class ExecPayload(BaseModel):
    command: list[str] | str
    cwd: str = "."
    require_high_security: bool = True
    docker_image: str = "python:3.11-slim"
    timeout_seconds: int = Field(default=30, ge=2, le=300)


class SnapshotCreatePayload(BaseModel):
    label: str = ""


class LibraryImportPayload(BaseModel):
    resource_id: str
    target_subdir: str = ""


class LibraryPublishPayload(BaseModel):
    path: str
    conversation_id: Optional[str] = None


class ProjectPolicyPayload(BaseModel):
    quota_bytes: Optional[int] = None
    max_snapshots: Optional[int] = None


class TerminalTabCreatePayload(BaseModel):
    title: Optional[str] = None


class TerminalExecPayload(BaseModel):
    command: str
    require_high_security: bool = True
    timeout_seconds: int = Field(default=30, ge=2, le=300)


@router.get("/api/computer/projects")
@router.get("/v1/computer/projects")
async def list_computer_projects(request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    projects = _svc(request).list_projects(tenant_id=tenant_id, user_id=user_id)
    return {"status": "ok", "count": len(projects), "projects": projects}


@router.post("/api/computer/projects")
@router.post("/v1/computer/projects")
async def create_computer_project(request: Request, payload: ProjectCreatePayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    meta = _svc(request).ensure_project(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=payload.project_id,
        title=payload.title,
        conversation_id=payload.conversation_id,
    )
    return {"status": "ok", "project": meta}


@router.get("/api/computer/projects/{project_id}/files")
@router.get("/v1/computer/projects/{project_id}/files")
async def list_project_files(project_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    return {"status": "ok", **_svc(request).list_files(tenant_id=tenant_id, user_id=user_id, project_id=project_id)}


@router.get("/api/computer/projects/{project_id}/file")
@router.get("/v1/computer/projects/{project_id}/file")
async def read_project_file(project_id: str, request: Request, path: str = Query(...)) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        return {"status": "ok", **_svc(request).read_file(tenant_id=tenant_id, user_id=user_id, project_id=project_id, rel_path=path)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/api/computer/projects/{project_id}/file")
@router.put("/v1/computer/projects/{project_id}/file")
async def write_project_file(project_id: str, request: Request, payload: FileWritePayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        saved = _svc(request).write_file(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            rel_path=payload.path,
            content=payload.content,
            conversation_id=payload.conversation_id,
        )
        return {"status": "ok", "file": saved}
    except InsufficientStorageError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/api/computer/projects/{project_id}/file")
@router.patch("/v1/computer/projects/{project_id}/file")
async def edit_project_file(project_id: str, request: Request, payload: FileEditPayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        saved = _svc(request).edit_file(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            rel_path=payload.path,
            target=payload.target,
            replacement=payload.replacement,
            replace_all=payload.replace_all,
            conversation_id=payload.conversation_id,
        )
        return {"status": "ok", "file": saved}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InsufficientStorageError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/computer/projects/{project_id}/grep")
@router.get("/v1/computer/projects/{project_id}/grep")
async def grep_project_files(
    project_id: str,
    request: Request,
    q: str = Query(..., min_length=1),
    regex: bool = Query(False),
    limit: int = Query(80, ge=1, le=200),
) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        res = _svc(request).grep_files(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            pattern=q,
            is_regex=regex,
            max_results=limit,
        )
        return {"status": "ok", **res}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/computer/projects/{project_id}/upload")
@router.post("/v1/computer/projects/{project_id}/upload")
async def upload_project_file(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
    target_path: Optional[str] = Form(None),
) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    data = await file.read()
    rel = (target_path or file.filename or "upload.bin").strip()
    try:
        saved = _svc(request).write_file(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            rel_path=rel,
            content=data,
        )
        return {"status": "ok", "file": saved}
    except InsufficientStorageError as exc:
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/computer/projects/{project_id}/mkdir")
@router.post("/v1/computer/projects/{project_id}/mkdir")
async def mkdir_project(project_id: str, request: Request, payload: MkdirPayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        return {"status": "ok", **_svc(request).mkdir(tenant_id=tenant_id, user_id=user_id, project_id=project_id, rel_path=payload.path)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/api/computer/projects/{project_id}/file")
@router.delete("/v1/computer/projects/{project_id}/file")
async def delete_project_path(project_id: str, request: Request, path: str = Query(...)) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        return {"status": "ok", **_svc(request).delete_path(tenant_id=tenant_id, user_id=user_id, project_id=project_id, rel_path=path)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/computer/projects/{project_id}/export.zip")
@router.get("/v1/computer/projects/{project_id}/export.zip")
async def export_project_zip(project_id: str, request: Request) -> Response:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        zip_bytes = _svc(request).export_zip(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    safe_name = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in project_id).strip("-") or "project"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}.zip"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/api/computer/projects/{project_id}/import-library")
@router.post("/v1/computer/projects/{project_id}/import-library")
async def import_library_resource_to_project(project_id: str, request: Request, payload: LibraryImportPayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        res = _svc(request).import_from_library(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            resource_id=payload.resource_id,
            target_subdir=payload.target_subdir,
            library=_lib(request),
        )
        return {"status": "ok", **res}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/computer/projects/{project_id}/publish-library")
@router.post("/v1/computer/projects/{project_id}/publish-library")
async def publish_project_file_to_library(project_id: str, request: Request, payload: LibraryPublishPayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        rec = _svc(request).publish_to_library(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            rel_path=payload.path,
            conversation_id=payload.conversation_id,
            library=_lib(request),
        )
        return {"status": "ok", "resource": rec}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/computer/projects/{project_id}/exec")
@router.post("/v1/computer/projects/{project_id}/exec")
async def execute_in_project_sandbox(project_id: str, request: Request, payload: ExecPayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    cmd = shlex.split(payload.command) if isinstance(payload.command, str) else list(payload.command)
    try:
        receipt = await _svc(request).execute_command(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=cmd,
            cwd_rel=payload.cwd,
            require_high_security=payload.require_high_security,
            docker_image=payload.docker_image,
            timeout_seconds=payload.timeout_seconds,
        )
        return {"status": "ok", "receipt": receipt}
    except PermissionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/computer/projects/{project_id}/history")
@router.get("/v1/computer/projects/{project_id}/history")
async def get_project_exec_history(project_id: str, request: Request, limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    rows = _svc(request).list_history(tenant_id=tenant_id, user_id=user_id, project_id=project_id, limit=limit)
    return {"status": "ok", "count": len(rows), "history": rows}


@router.get("/api/computer/processes")
@router.get("/v1/computer/processes")
async def list_running_processes(request: Request, project_id: Optional[str] = Query(None)) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    procs = _svc(request).list_processes(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
    return {"status": "ok", "count": len(procs), "processes": procs}


@router.post("/api/computer/processes/{exec_id}/stop")
@router.post("/v1/computer/processes/{exec_id}/stop")
async def stop_running_process(exec_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        return {"status": "ok", **_svc(request).stop_process(tenant_id=tenant_id, user_id=user_id, exec_id=exec_id)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/api/computer/projects/{project_id}/snapshots")
@router.get("/v1/computer/projects/{project_id}/snapshots")
async def list_project_snapshots(project_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    snaps = _svc(request).list_snapshots(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
    return {"status": "ok", "count": len(snaps), "snapshots": snaps}


@router.post("/api/computer/projects/{project_id}/snapshots")
@router.post("/v1/computer/projects/{project_id}/snapshots")
async def create_project_snapshot(project_id: str, request: Request, payload: SnapshotCreatePayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    snap = _svc(request).create_snapshot(tenant_id=tenant_id, user_id=user_id, project_id=project_id, label=payload.label)
    return {"status": "ok", "snapshot": snap}


@router.post("/api/computer/projects/{project_id}/snapshots/{snapshot_id}/restore")
@router.post("/v1/computer/projects/{project_id}/snapshots/{snapshot_id}/restore")
async def restore_project_snapshot(project_id: str, snapshot_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        res = _svc(request).restore_snapshot(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            snapshot_id=snapshot_id,
        )
        return {"status": "ok", **res}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/api/computer/projects/{project_id}/policy")
@router.patch("/v1/computer/projects/{project_id}/policy")
async def update_computer_project_policy(project_id: str, request: Request, payload: ProjectPolicyPayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        meta = _svc(request).update_project_policy(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            quota_bytes=payload.quota_bytes,
            max_snapshots=payload.max_snapshots,
        )
        return {"status": "ok", "project": meta}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/computer/projects/{project_id}/terminals")
@router.get("/v1/computer/projects/{project_id}/terminals")
async def list_project_terminals(project_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    tabs = _svc(request).list_terminal_tabs(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
    return {"status": "ok", "count": len(tabs), "terminals": tabs}


@router.post("/api/computer/projects/{project_id}/terminals")
@router.post("/v1/computer/projects/{project_id}/terminals")
async def create_project_terminal(project_id: str, request: Request, payload: TerminalTabCreatePayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    tab = _svc(request).create_terminal_tab(tenant_id=tenant_id, user_id=user_id, project_id=project_id, title=payload.title)
    return {"status": "ok", "terminal": tab}


@router.delete("/api/computer/projects/{project_id}/terminals/{tab_id}")
@router.delete("/v1/computer/projects/{project_id}/terminals/{tab_id}")
async def delete_project_terminal(project_id: str, tab_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    tabs = _svc(request).close_terminal_tab(tenant_id=tenant_id, user_id=user_id, project_id=project_id, tab_id=tab_id)
    return {"status": "ok", "terminals": tabs}


@router.post("/api/computer/projects/{project_id}/terminals/{tab_id}/exec")
@router.post("/v1/computer/projects/{project_id}/terminals/{tab_id}/exec")
async def exec_in_project_terminal(project_id: str, tab_id: str, request: Request, payload: TerminalExecPayload) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        res = await _svc(request).execute_in_terminal_tab(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            tab_id=tab_id,
            command_line=payload.command,
            require_high_security=payload.require_high_security,
            timeout_seconds=payload.timeout_seconds,
        )
        return {"status": "ok", "entry": res}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/computer/projects/{project_id}/exec/stream")
@router.post("/v1/computer/projects/{project_id}/exec/stream")
async def exec_project_stream(project_id: str, request: Request, payload: ExecPayload):
    """Stream isolated sandbox stdout/stderr live over SSE (works cleanly behind HTTPS proxies)."""
    import json as _json
    import os as _os
    import httpx as _httpx
    from fastapi.responses import StreamingResponse

    tenant_id, user_id = resolve_verified_owner(request)
    cmd = shlex.split(payload.command) if isinstance(payload.command, str) else list(payload.command)
    if not cmd:
        raise HTTPException(status_code=400, detail="Command cannot be empty.")

    svc = _svc(request)
    fdir = svc._files_dir(tenant_id, user_id, project_id)
    files_payload: list[dict[str, str]] = []
    total_bytes = 0
    if fdir.exists():
        for fp in sorted(fdir.rglob("*")):
            if not fp.is_file() or fp.is_symlink():
                continue
            if any(part in {"node_modules", ".git", "__pycache__", ".venv"} for part in fp.parts):
                continue
            try:
                raw = fp.read_bytes()
            except Exception:
                continue
            if len(raw) > 2 * 1024 * 1024 or total_bytes + len(raw) > 28 * 1024 * 1024:
                continue
            total_bytes += len(raw)
            files_payload.append({"path": fp.relative_to(fdir).as_posix(), "content": raw.decode("utf-8", errors="replace")})
            if len(files_payload) >= 480:
                break

    sandbox_url = (_os.environ.get("HINAA_SANDBOX_URL") or "").strip().rstrip("/")
    secret = (_os.environ.get("SANDBOX_SECRET") or "").strip()
    headers = {"X-Sandbox-Token": secret} if secret else {}
    timeout = max(2, min(int(payload.timeout_seconds), 180))

    async def _gen():
        if sandbox_url:
            try:
                async with _httpx.AsyncClient(timeout=float(timeout) + 15.0) as client:
                    async with client.stream(
                        "POST",
                        f"{sandbox_url}/exec/stream",
                        json={
                            "project_id": project_id,
                            "cwd": payload.cwd or ".",
                            "files": files_payload,
                            "cmd": cmd,
                            "timeout": timeout,
                        },
                        headers=headers,
                    ) as resp:
                        if resp.status_code != 200:
                            yield f"data: {_json.dumps({'type': 'error', 'message': f'Sandbox HTTP {resp.status_code}'})}\n\n"
                            yield f"data: {_json.dumps({'type': 'done', 'exit_code': -1, 'status': 'error'})}\n\n"
                            return
                        async for line in resp.aiter_lines():
                            if line:
                                yield f"{line}\n\n"
                return
            except Exception as exc:  # noqa: BLE001
                if payload.require_high_security:
                    yield f"data: {_json.dumps({'type': 'error', 'message': f'Sandbox unreachable: {str(exc)[:200]}'})}\n\n"
                    yield f"data: {_json.dumps({'type': 'done', 'exit_code': -1, 'status': 'error'})}\n\n"
                    return
        if payload.require_high_security:
            yield f"data: {_json.dumps({'type': 'error', 'message': 'HINAA_SANDBOX_URL is not configured (fail-closed).'})}\n\n"
            yield f"data: {_json.dumps({'type': 'done', 'exit_code': -1, 'status': 'error'})}\n\n"
            return
        res = await svc.execute_command(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=cmd,
            cwd_rel=payload.cwd,
            require_high_security=False,
            timeout_seconds=timeout,
        )
        for ln in (res.get("stdout") or "").splitlines():
            yield f"data: {_json.dumps({'type': 'stdout', 'line': ln})}\n\n"
        for ln in (res.get("stderr") or "").splitlines():
            yield f"data: {_json.dumps({'type': 'stderr', 'line': ln})}\n\n"
        yield f"data: {_json.dumps({'type': 'done', 'exit_code': res.get('exit_code', -1), 'status': res.get('status', 'done')})}\n\n"

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.websocket("/api/computer/projects/{project_id}/terminals/{tab_id}/ws")
@router.websocket("/v1/computer/projects/{project_id}/terminals/{tab_id}/ws")
async def terminal_websocket(websocket: WebSocket, project_id: str, tab_id: str) -> None:
    """Stateful sandboxed terminal transport over WebSocket (fail-closed on edge traffic)."""
    from ..persistence.auth import _EDGE_MARKERS, _LOCAL_HOSTS

    host_hdr = (websocket.headers.get("host") or "").split(":", 1)[0].strip().lower()
    if any(websocket.headers.get(m) for m in _EDGE_MARKERS) or (host_hdr and host_hdr not in _LOCAL_HOSTS):
        await websocket.close(code=4401)
        return
    tenant_id = websocket.headers.get("x-tenant-id") or websocket.query_params.get("tenant_id") or "default_tenant"
    user_id = websocket.headers.get("x-user-id") or websocket.query_params.get("user_id") or "default_user"
    svc: PersistentComputerService = getattr(websocket.app.state, "computer_service", None) or get_computer_service()

    await websocket.accept()
    tabs = svc.list_terminal_tabs(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
    cur = next((t for t in tabs if t["tab_id"] == tab_id), None)
    if cur is None:
        await websocket.send_json({"type": "error", "message": f"Terminal tab '{tab_id}' not found."})
        await websocket.close(code=4404)
        return
    await websocket.send_json({"type": "ready", "tab": cur})
    try:
        while True:
            msg = await websocket.receive_json()
            cmd = str(msg.get("command") or "").strip()
            if not cmd:
                continue
            await websocket.send_json({"type": "running", "command": cmd})
            try:
                entry = await svc.execute_in_terminal_tab(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    tab_id=tab_id,
                    command_line=cmd,
                    require_high_security=bool(msg.get("require_high_security", True)),
                    timeout_seconds=int(msg.get("timeout_seconds") or 30),
                )
                await websocket.send_json({"type": "output", "entry": entry})
            except Exception as exc:
                await websocket.send_json({"type": "error", "message": str(exc)})
    except WebSocketDisconnect:
        return
