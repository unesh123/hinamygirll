"""Durable wake-up tools exposing AutopilotService deferred work onto Runtime A (P29)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..autopilot.service import (
    MAX_WAKEUP_HORIZON_SECONDS,
    MIN_WAKEUP_DELAY_SECONDS,
    autopilot_service,
)
from .registry import RiskTier, ToolDefinition, ToolEffect, registry


class ScheduleWakeupParams(BaseModel):
    run_id: str = Field(..., min_length=1, max_length=120, description="Active run identifier (max 1 pending wake-up per run).")
    delay_seconds: int = Field(
        ...,
        ge=MIN_WAKEUP_DELAY_SECONDS,
        le=MAX_WAKEUP_HORIZON_SECONDS,
        description="Delay before firing in seconds (minimum 300s / 5m, maximum 30d).",
    )
    resume_goal: str = Field(..., min_length=1, max_length=1000, description="Goal text to resume when wake-up fires.")
    resume_payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Serializable JSON checkpoint payload passed back on resume.",
    )
    tenant_id: str = Field("default", max_length=120)
    owner_user_id: str = Field("owner", max_length=120)


class ListWakeupsParams(BaseModel):
    tenant_id: str = Field("default", max_length=120)
    run_id: str | None = Field(None, max_length=120)
    status: str | None = Field(None, max_length=32)


class CancelWakeupParams(BaseModel):
    wakeup_id: str = Field(..., min_length=1, max_length=120)
    tenant_id: str = Field("default", max_length=120)


async def schedule_wakeup_handler(params: ScheduleWakeupParams) -> dict[str, Any]:
    record = autopilot_service.schedule_wakeup(
        run_id=params.run_id,
        delay_seconds=params.delay_seconds,
        resume_goal=params.resume_goal,
        resume_payload=params.resume_payload,
        tenant_id=params.tenant_id,
        owner_user_id=params.owner_user_id,
    )
    return {"status": "success", "wakeup": record}


async def list_wakeups_handler(params: ListWakeupsParams) -> dict[str, Any]:
    items = autopilot_service.list_wakeups(
        tenant_id=params.tenant_id,
        run_id=params.run_id,
        status=params.status,
    )
    return {"status": "success", "count": len(items), "wakeups": items}


async def cancel_wakeup_handler(params: CancelWakeupParams) -> dict[str, Any]:
    cancelled = autopilot_service.cancel_wakeup(params.wakeup_id, tenant_id=params.tenant_id)
    return {"status": "success" if cancelled else "error", "cancelled": cancelled, "wakeup_id": params.wakeup_id}


registry.register(
    ToolDefinition(
        name="schedule_wakeup",
        display_name="Schedule Durable Wake-up",
        description=(
            "Schedule a durable SQLite-backed deferred wake-up for a run (min 300s / 5m, max 30d, "
            "max 1 pending wake-up per run) with a serializable JSON resume payload."
        ),
        parameters={
            "run_id": {"type": "string", "description": "Run ID owning the wake-up."},
            "delay_seconds": {"type": "integer", "description": "Seconds until wake-up (300..2592000)."},
            "resume_goal": {"type": "string", "description": "Objective summary to resume on wake-up."},
            "resume_payload": {"type": "object", "description": "JSON-serializable state to restore on wake-up."},
            "tenant_id": {"type": "string", "description": "Tenant ID (default 'default')."},
        },
        required_parameters=["run_id", "delay_seconds", "resume_goal"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_2_EXTERNAL,
        risk_level="medium",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
    ),
    schedule_wakeup_handler,
)

registry.register(
    ToolDefinition(
        name="list_wakeups",
        display_name="List Durable Wake-ups",
        description="Inspect persisted pending/fired/cancelled deferred wake-ups.",
        parameters={
            "tenant_id": {"type": "string", "description": "Tenant ID (default 'default')."},
            "run_id": {"type": "string", "description": "Optional run ID filter."},
            "status": {"type": "string", "description": "Optional status filter (PENDING, FIRED, CANCELLED)."},
        },
        required_parameters=[],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
    ),
    list_wakeups_handler,
)

registry.register(
    ToolDefinition(
        name="cancel_wakeup",
        display_name="Cancel Durable Wake-up",
        description="Cancel a pending deferred wake-up so another can be scheduled or the run can close cleanly.",
        parameters={
            "wakeup_id": {"type": "string", "description": "Wake-up ID to cancel."},
            "tenant_id": {"type": "string", "description": "Tenant ID (default 'default')."},
        },
        required_parameters=["wakeup_id"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_1_REVERSIBLE,
        risk_level="low",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
    ),
    cancel_wakeup_handler,
)
