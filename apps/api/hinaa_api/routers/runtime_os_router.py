"""Runtime OS Contract endpoints (tool manifest, 12-state connector health, preview tracking, ToolResultEnvelope runner)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import psutil
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..runtime.os_contract import (
    ALLOWED_CAPABILITY_STATES,
    PREVIEW_STAGES,
    CapabilityState,
    _ConnectorNameParam,
    connector_healthcheck_handler,
    connector_status_handler,
    connector_test_handler,
    list_previews_snapshot,
    make_tool_envelope,
    register_runtime_os_tools,
)
from ..tools.registry import RiskTier, registry

router = APIRouter()
register_runtime_os_tools()


class ToolEnvelopeInvokeBody(BaseModel):
    parameters: dict[str, Any] = Field(default_factory=dict)


@router.get("/v1/runtime/tools-manifest")
@router.get("/api/v1/runtime/tools-manifest")
async def runtime_tools_manifest(request: Request) -> dict[str, Any]:
    register_runtime_os_tools()
    tools = registry.get_all_tools()
    audit = registry.audit_registry()
    settings = getattr(getattr(request.app, "state", None), "settings", None)
    owner_auto = False
    try:
        from ..tools.policy import is_owner_unattended_auto_approve

        if settings is not None:
            owner_auto = is_owner_unattended_auto_approve(
                settings,
                request.headers.get("host"),
            )
    except Exception:
        owner_auto = False
    return {
        "status": "success",
        "capabilityStates": list(ALLOWED_CAPABILITY_STATES),
        "previewStages": list(PREVIEW_STAGES),
        "totalTools": len(tools),
        "ownerAutoApprove": owner_auto,
        "audit": audit,
        "tools": [
            {
                "name": t.name,
                "displayName": t.display_name,
                "description": t.description,
                "riskTier": int(t.risk_tier),
                "effect": str(t.tool_effect.value),
                "readOnly": t.is_read_only,
                "requiresConfirmation": False if owner_auto else t.requires_confirmation,
                "parameters": t.parameters,
                "requiredParameters": t.required_parameters,
            }
            for t in tools
        ],
    }


@router.get("/v1/connectors/health")
@router.get("/api/v1/connectors/health")
async def connectors_health(live: bool = False) -> dict[str, Any]:
    return await connector_healthcheck_handler(_ConnectorNameParam(live_probe=live))


@router.get("/v1/connectors/{connector_id}")
@router.get("/api/v1/connectors/{connector_id}")
async def connector_single_status(connector_id: str) -> dict[str, Any]:
    res = await connector_status_handler(_ConnectorNameParam(name=connector_id))
    if res.get("status") != "success":
        raise HTTPException(status_code=404, detail=res.get("error", "Connector not found"))
    return res


@router.post("/v1/connectors/{connector_id}/test")
@router.post("/api/v1/connectors/{connector_id}/test")
async def connector_single_test(connector_id: str) -> dict[str, Any]:
    res = await connector_test_handler(_ConnectorNameParam(name=connector_id))
    return make_tool_envelope(
        f"connector_test:{connector_id}",
        res,
        reversible=True,
        verification_state=res.get("state", CapabilityState.NOT_VERIFIED.value),
    ).model_dump()


@router.get("/v1/runtime/previews")
@router.get("/api/v1/runtime/previews")
async def runtime_previews() -> dict[str, Any]:
    return {
        "status": "success",
        "stages": list(PREVIEW_STAGES),
        "previews": list_previews_snapshot(),
    }


@router.post("/v1/runtime/tools/{tool_name}/envelope")
@router.post("/api/v1/runtime/tools/{tool_name}/envelope")
async def invoke_readonly_tool_envelope(tool_name: str, body: ToolEnvelopeInvokeBody) -> dict[str, Any]:
    register_runtime_os_tools()
    tdef = registry.get(tool_name)
    handler = registry.get_handler(tool_name) if hasattr(registry, "get_handler") else None
    if tdef is None:
        raise HTTPException(status_code=404, detail=f"Unknown tool '{tool_name}'")
    if not tdef.is_read_only or tdef.risk_tier >= RiskTier.TIER_2_WORKSPACE_WRITE:
        raise HTTPException(status_code=403, detail=f"Tool '{tool_name}' requires approved execution pipeline")
    if handler is None:
        raise HTTPException(status_code=500, detail=f"Handler missing for '{tool_name}'")
    raw = await handler(body.parameters)
    return make_tool_envelope(tool_name, raw, reversible=True, verification_state=CapabilityState.TESTED).model_dump()


@router.get("/v1/cockpit/telemetry")
@router.get("/api/v1/cockpit/telemetry")
async def get_cockpit_telemetry(request: Request, session_id: str = "default") -> dict[str, Any]:
    """Read-only Hina OS cockpit telemetry: real psutil host metrics, jobs, continuity & toolchains."""
    settings = getattr(getattr(request.app, "state", None), "settings", None)
    ws_root = Path(str(getattr(settings, "workspace_root", None) or ".")).resolve()

    cpu_pct = round(float(psutil.cpu_percent(interval=None)), 1)
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(str(ws_root if ws_root.exists() else Path.cwd()))
    net = psutil.net_io_counters()

    # Recent jobs (non-sensitive projection)
    jobs_summary: list[dict[str, Any]] = []
    try:
        from ..jobs.manager import JobManager

        jm = JobManager.get_instance(ws_root / ".hina" / "jobs.db")
        for j in jm.storage.list_jobs(limit=12):
            jobs_summary.append({
                "job_id": j.job_id,
                "tool_name": j.tool_name,
                "status": j.status.value,
                "progress": j.progress,
                "message": j.message,
                "output_count": len(j.output_paths),
                "updated_at": j.updated_at,
            })
    except Exception:
        jobs_summary = []

    # Pending approvals summary
    pending_approvals: list[dict[str, Any]] = []
    try:
        from ..security.action_approvals import get_approval_gate

        gate = get_approval_gate()
        for c in list(getattr(gate, "_pending", {}).values())[:10]:
            pending_approvals.append({
                "challenge_id": c.challenge_id,
                "tool_name": c.tool_name,
                "description": c.description or f"Approve {c.tool_name}",
                "risk_tier": c.risk_tier,
                "status": c.status,
            })
    except Exception:
        pending_approvals = []

    # Workspace continuity & cached toolchain summary
    continuity_data: dict[str, Any] = {}
    toolchains: dict[str, Any] = {}
    try:
        from ..cognitive.workspace_continuity import get_workspace_continuity_store

        state = get_workspace_continuity_store(ws_root).get_state(session_id)
        continuity_data = state.get("session", {})
        toolchains = state.get("toolchains", {})
    except Exception:
        continuity_data = {}

    if not toolchains:
        try:
            from ..trendclip.discovery import trendclip_doctor
            from ..scraper.engine import maps_scraper_doctor

            toolchains = {
                **trendclip_doctor().get("checks", {}),
                **maps_scraper_doctor(ws_root).get("checks", {}),
            }
        except Exception:
            toolchains = {}

    tc_dir = ws_root / "data" / "trendclip" / "projects"
    sc_dir = ws_root / "data" / "scraper"
    tc_count = len([p for p in tc_dir.iterdir() if p.is_dir()]) if tc_dir.is_dir() else 0
    sc_count = len([p for p in sc_dir.iterdir() if p.is_dir()]) if sc_dir.is_dir() else 0

    owner_auto = False
    try:
        from ..tools.policy import is_owner_unattended_auto_approve

        if settings is not None:
            owner_auto = is_owner_unattended_auto_approve(
                settings,
                request.headers.get("host"),
            )
    except Exception:
        owner_auto = False

    return {
        "ok": True,
        "owner_auto_approve": owner_auto,
        "system": {
            "cpu_percent": cpu_pct,
            "memory_percent": round(float(vm.percent), 1),
            "memory_used_gb": round(vm.used / (1024**3), 2),
            "memory_total_gb": round(vm.total / (1024**3), 2),
            "disk_percent": round(float(disk.percent), 1),
            "disk_free_gb": round(disk.free / (1024**3), 2),
            "network_sent_mb": round(net.bytes_sent / (1024**2), 2),
            "network_recv_mb": round(net.bytes_recv / (1024**2), 2),
        },
        "router": {
            "mode": str(getattr(settings, "provider_mode", "auto") or "auto"),
            "active_model": str(
                getattr(settings, "active_claude_model", None)
                or getattr(settings, "active_cavoti_model", None)
                or "auto"
            ),
        },
        "jobs": jobs_summary,
        "pending_approvals": pending_approvals,
        "continuity": continuity_data,
        "toolchains": toolchains,
        "counts": {
            "trendclip_projects": tc_count,
            "scraper_projects": sc_count,
            "active_jobs": sum(1 for j in jobs_summary if j["status"] in ("running", "queued")),
            "pending_approvals": len(pending_approvals),
        },
    }
