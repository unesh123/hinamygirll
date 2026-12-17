from __future__ import annotations
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    PAUSED = "paused"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    BUDGET_EXHAUSTED = "budget_exhausted"


EventType = Literal[
    "run.started",
    "plan.created",
    "step.started",
    "step.finished",
    "tool.call",
    "tool.result",
    "agent.spawned",
    "agent.finished",
    "approval.requested",
    "approval.resolved",
    "artifact.created",
    "verify.passed",
    "verify.failed",
    "text.delta",
    "budget.update",
    "memory.created",
    "run.finished",
    "error",
]


class Budget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    maxSteps: int = Field(default=100, ge=1, le=10000)
    maxWallMs: int = Field(default=300000, ge=1)
    maxCostUsd: float = Field(default=0, ge=0, allow_inf_nan=False)
    maxParallel: int = Field(default=1, ge=1, le=128)
    maxDepth: int = Field(default=4, ge=0, le=32)


class Usage(BaseModel):
    inputTokens: int | None = Field(default=None, ge=0)
    cachedInputTokens: int | None = Field(default=None, ge=0)
    outputTokens: int | None = Field(default=None, ge=0)
    costUsd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    latencyMs: float | None = Field(default=None, ge=0)


class RunEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(default_factory=lambda: str(uuid4()))
    runId: str
    parentRunId: str | None = None
    seq: int = Field(ge=1)
    ts: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    type: EventType
    role: str | None = None
    model: str | None = None
    batchId: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    usage: Usage | None = None
    previousHash: str = "GENESIS"
    hash: str = ""


TERMINAL = {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.BUDGET_EXHAUSTED}
LEGACY_TO_STATUS = {
    "queued": RunStatus.QUEUED,
    "understanding": RunStatus.RUNNING,
    "planning": RunStatus.RUNNING,
    "executing": RunStatus.RUNNING,
    "verifying": RunStatus.RUNNING,
    "completed": RunStatus.SUCCEEDED,
    "failed": RunStatus.FAILED,
    "cancelled": RunStatus.CANCELLED,
    "interrupted": RunStatus.PAUSED,
    "awaiting_confirmation": RunStatus.WAITING_APPROVAL,
}
STATUS_TO_LEGACY = {
    RunStatus.QUEUED: "queued",
    RunStatus.RUNNING: "executing",
    RunStatus.WAITING_APPROVAL: "awaiting_confirmation",
    RunStatus.PAUSED: "interrupted",
    RunStatus.SUCCEEDED: "completed",
    RunStatus.FAILED: "failed",
    RunStatus.CANCELLED: "cancelled",
    RunStatus.BUDGET_EXHAUSTED: "failed",
}


def event_type(legacy: str) -> EventType:
    if legacy in RunEvent.model_fields["type"].annotation.__args__:
        return legacy
    if "approval" in legacy or "confirmation" in legacy:
        return (
            "approval.resolved"
            if any(x in legacy for x in ("resolved", "confirmed", "approved"))
            else "approval.requested"
        )
    if legacy in {"workflow_started", "run_started"}:
        return "run.started"
    if "created" in legacy and "run" in legacy:
        return "run.started"
    if "plan" in legacy:
        return "plan.created"
    if "step" in legacy or "node" in legacy:
        return "step.started" if "started" in legacy else "step.finished"
    if "finished" in legacy or "completed" in legacy or "cancelled" in legacy or "failed" in legacy:
        return "run.finished"
    return "error"
