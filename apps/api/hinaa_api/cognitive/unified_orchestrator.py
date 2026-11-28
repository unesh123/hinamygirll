"""Phase 22: Unified Task Orchestrator for HINA Core Engine.

Unifies goals, multi-step plans, subagents, jobs, artifacts, reasoning effort control,
and live steering/pause/resume controls with full typed Event Bus integration.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from .event_bus import get_event_bus

logger = logging.getLogger("hinaa.cognitive.unified_orchestrator")


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class OrchestratedStep:
    step_id: str
    title: str
    status: str = "pending"  # pending, running, completed, failed
    tool_name: str | None = None
    reasoning_effort: str = "balanced"  # fast, balanced, deep
    parameters: dict[str, Any] = field(default_factory=dict)
    result: Any | None = None
    error: str | None = None
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class OrchestratedTask:
    task_id: str
    goal: str
    session_id: str = "default"
    status: TaskStatus = TaskStatus.PENDING
    reasoning_effort: str = "balanced"
    plan_id: str | None = None
    budget_tokens: int = 100_000
    tokens_used: int = 0
    steps: list[OrchestratedStep] = field(default_factory=list)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    paused_at: str | None = None
    completed_at: str | None = None
    redirection: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        data["steps"] = [s.to_dict() for s in self.steps]
        return data


class UnifiedTaskOrchestrator:
    """Thread-safe unified task orchestrator controlling full lifecycle and reasoning budgets."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._tasks: dict[str, OrchestratedTask] = {}
        self.bus = get_event_bus()

    def create_task(
        self,
        goal: str,
        reasoning_effort: str = "balanced",
        session_id: str = "default",
        budget_tokens: int = 100_000,
    ) -> OrchestratedTask:
        with self._lock:
            task_id = f"task_{uuid.uuid4().hex[:8]}"
            task = OrchestratedTask(
                task_id=task_id,
                goal=goal,
                session_id=session_id,
                status=TaskStatus.RUNNING,
                reasoning_effort=reasoning_effort,
                budget_tokens=budget_tokens,
            )
            self._tasks[task_id] = task

            # Publish run.started event
            self.bus.publish(
                event_type="run.started",
                run_id=task_id,
                payload={"goal": goal, "effort": reasoning_effort, "session_id": session_id},
            )

            logger.info("Created orchestrated task %s (effort=%s)", task_id, reasoning_effort)
            return task

    def add_step(
        self,
        task_id: str,
        title: str,
        tool_name: str | None = None,
        reasoning_effort: str | None = None,
        parameters: dict[str, Any] | None = None,
    ) -> OrchestratedStep:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                raise ValueError(f"Task {task_id} not found")

            step_id = f"step_{uuid.uuid4().hex[:6]}"
            step = OrchestratedStep(
                step_id=step_id,
                title=title,
                tool_name=tool_name,
                reasoning_effort=reasoning_effort or task.reasoning_effort,
                parameters=parameters or {},
            )
            task.steps.append(step)

            if tool_name:
                self.bus.publish(
                    event_type="tool.call",
                    run_id=task_id,
                    step_id=step_id,
                    payload={"tool": tool_name, "parameters": parameters or {}},
                )

            return step

    def update_step(
        self,
        task_id: str,
        step_id: str,
        status: str,
        result: Any | None = None,
        error: str | None = None,
        duration_ms: float = 0.0,
    ) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False

            for s in task.steps:
                if s.step_id == step_id:
                    s.status = status
                    s.result = result
                    s.error = error
                    s.duration_ms = duration_ms

                    ev_type = "tool.result" if status == "completed" else "tool.error"
                    self.bus.publish(
                        event_type=ev_type,
                        run_id=task_id,
                        step_id=step_id,
                        payload={"status": status, "result": result, "error": error},
                    )
                    return True
            return False

    def pause_task(self, task_id: str, reason: str = "User requested pause") -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status != TaskStatus.RUNNING:
                return False
            task.status = TaskStatus.PAUSED
            task.paused_at = datetime.now(timezone.utc).isoformat()

            self.bus.publish(
                event_type="run.paused",
                run_id=task_id,
                payload={"reason": reason},
            )
            return True

    def resume_task(self, task_id: str, redirection: str | None = None) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status != TaskStatus.PAUSED:
                return False
            task.status = TaskStatus.RUNNING
            task.paused_at = None
            if redirection:
                task.redirection = redirection

            self.bus.publish(
                event_type="run.resumed",
                run_id=task_id,
                payload={"redirection": redirection},
            )
            return True

    def stop_task(self, task_id: str, reason: str = "User cancelled task") -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED):
                return False
            task.status = TaskStatus.CANCELLED
            task.completed_at = datetime.now(timezone.utc).isoformat()
            task.error = reason

            self.bus.publish(
                event_type="run.failed",
                run_id=task_id,
                payload={"cancelled": True, "reason": reason},
            )
            return True

    def complete_task(self, task_id: str, summary: str | None = None) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return False
            task.status = TaskStatus.COMPLETED
            task.completed_at = datetime.now(timezone.utc).isoformat()

            self.bus.publish(
                event_type="run.completed",
                run_id=task_id,
                payload={"summary": summary or "Task completed successfully"},
            )
            return True

    def attach_artifact(self, task_id: str, artifact_type: str, title: str, uri: str) -> dict[str, Any]:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                raise ValueError(f"Task {task_id} not found")

            art = {
                "id": f"art_{uuid.uuid4().hex[:6]}",
                "type": artifact_type,
                "title": title,
                "uri": uri,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            task.artifacts.append(art)

            self.bus.publish(
                event_type="artifact.created",
                run_id=task_id,
                payload=art,
            )
            return art

    def get_task(self, task_id: str) -> OrchestratedTask | None:
        with self._lock:
            return self._tasks.get(task_id)

    def list_tasks(self, session_id: str | None = None) -> list[OrchestratedTask]:
        with self._lock:
            if not session_id:
                return list(self._tasks.values())
            return [t for t in self._tasks.values() if t.session_id == session_id]


_global_orchestrator: UnifiedTaskOrchestrator | None = None
_global_orch_lock = threading.Lock()


def get_task_orchestrator() -> UnifiedTaskOrchestrator:
    global _global_orchestrator
    with _global_orch_lock:
        if _global_orchestrator is None:
            _global_orchestrator = UnifiedTaskOrchestrator()
        return _global_orchestrator
