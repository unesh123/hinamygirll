"""FastAPI routes for Durable Parallel Workers / Subagent Orchestration (`/v1/workers/*`)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from ..persistence.resource_auth import resolve_verified_owner
from ..workers import DurableWorkerOrchestrator, get_worker_orchestrator
from ..workers.orchestrator import WorkerRunCreateSpec

router = APIRouter(tags=["Parallel Workers"])


def _orch(request: Request) -> DurableWorkerOrchestrator:
    return getattr(request.app.state, "worker_orchestrator", None) or get_worker_orchestrator()


@router.get("/api/workers/runs")
@router.get("/v1/workers/runs")
async def list_worker_runs(request: Request, limit: int = Query(30, ge=1, le=100)) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    runs = _orch(request).list_runs(tenant_id=tenant_id, user_id=user_id, limit=limit)
    return {"status": "ok", "count": len(runs), "runs": runs}


@router.post("/api/workers/runs")
@router.post("/v1/workers/runs")
async def start_worker_run(
    request: Request,
    spec: WorkerRunCreateSpec,
    wait: bool = Query(False, description="Wait synchronously for completion (useful for benchmarks)"),
) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        doc = await _orch(request).start_run(tenant_id=tenant_id, user_id=user_id, spec=spec, wait=wait)
        return {"status": "ok", "run": doc}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/workers/runs/{run_id}")
@router.get("/v1/workers/runs/{run_id}")
async def get_worker_run(run_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        return {"status": "ok", "run": _orch(request).get_run(tenant_id=tenant_id, user_id=user_id, run_id=run_id)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/api/workers/runs/{run_id}/pause")
@router.post("/v1/workers/runs/{run_id}/pause")
async def pause_worker_run(run_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        return {"status": "ok", "run": _orch(request).pause_run(tenant_id=tenant_id, user_id=user_id, run_id=run_id)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/api/workers/runs/{run_id}/resume")
@router.post("/v1/workers/runs/{run_id}/resume")
async def resume_worker_run(run_id: str, request: Request, wait: bool = Query(False)) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        doc = await _orch(request).resume_run(tenant_id=tenant_id, user_id=user_id, run_id=run_id, wait=wait)
        return {"status": "ok", "run": doc}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/api/workers/runs/{run_id}/cancel")
@router.post("/v1/workers/runs/{run_id}/cancel")
async def cancel_worker_run(run_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    try:
        return {"status": "ok", "run": _orch(request).cancel_run(tenant_id=tenant_id, user_id=user_id, run_id=run_id)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
