"""Phase 12: Subagent Swarm and Orchestration Engine.

Manages autonomous multi-agent swarms collaborating via a shared public message board
(Blackboard Architecture), role-based specialization, model pinning, and strict recursion limits.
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

logger = logging.getLogger("hinaa.cognitive.subagent_swarm")


class WorkerState(str, Enum):
    WAITING = "waiting"
    WORKING = "working"
    COMPLETED = "completed"
    FAILED = "failed"
    KILLED = "killed"


@dataclass
class BoardMessage:
    id: str
    author: str
    content: str
    recipient: str = "all"
    kind: str = "update"  # brief, update, finding, question, verdict
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SwarmWorker:
    id: str
    name: str
    role: str
    brief: str
    model_tier: str = "balanced"  # fast, balanced, deep
    workspace_mode: str = "inherit"  # inherit, share, branch
    state: WorkerState = WorkerState.WAITING
    depth: int = 1
    parent_worker_id: str | None = None
    max_turns: int = 10
    turns_used: int = 0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    completed_at: str | None = None
    error: str | None = None
    output_summary: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["state"] = self.state.value
        return data


class SubagentSwarmCoordinator:
    """Thread-safe subagent swarm coordinator with blackboard communication and safety bounds."""

    def __init__(self, max_concurrent: int = 5, max_depth: int = 3) -> None:
        self.max_concurrent = max_concurrent
        self.max_depth = max_depth
        self._lock = threading.RLock()
        self._workers: dict[str, SwarmWorker] = {}
        self._messages: list[BoardMessage] = []

    def spawn_worker(
        self,
        name: str,
        role: str,
        brief: str,
        model_tier: str = "balanced",
        workspace_mode: str = "inherit",
        parent_id: str | None = None,
        max_turns: int = 10,
    ) -> SwarmWorker:
        """Spawn a new worker ensuring recursion depth and concurrency invariants."""
        with self._lock:
            # 1. Enforce depth constraint
            parent_depth = 0
            if parent_id and parent_id in self._workers:
                parent_depth = self._workers[parent_id].depth

            current_depth = parent_depth + 1
            if current_depth > self.max_depth:
                raise ValueError(
                    f"Subagent recursion depth limit exceeded: depth {current_depth} > max {self.max_depth}"
                )

            # 2. Enforce concurrency limits
            active_count = sum(
                1
                for w in self._workers.values()
                if w.state in (WorkerState.WAITING, WorkerState.WORKING)
            )
            if active_count >= self.max_concurrent:
                raise ValueError(
                    f"Maximum concurrent swarm workers reached: {active_count} >= {self.max_concurrent}"
                )

            worker_id = f"worker_{uuid.uuid4().hex[:8]}"
            clean_name = name.strip().lower().replace(" ", "_") or f"agent_{worker_id}"

            worker = SwarmWorker(
                id=worker_id,
                name=clean_name,
                role=role,
                brief=brief,
                model_tier=model_tier,
                workspace_mode=workspace_mode,
                state=WorkerState.WAITING,
                depth=current_depth,
                parent_worker_id=parent_id,
                max_turns=max_turns,
            )
            self._workers[worker_id] = worker

            # Post assignment to the public blackboard
            self.post_message(
                author="coordinator",
                recipient=clean_name,
                kind="brief",
                content=f"[@{clean_name}] Task Assignment ({role}): {brief}",
            )

            logger.info("Spawned swarm worker %s (%s, tier=%s, depth=%d)", worker_id, role, model_tier, current_depth)
            return worker

    def post_message(
        self,
        author: str,
        content: str,
        recipient: str = "all",
        kind: str = "update",
    ) -> BoardMessage:
        """Post a public or directed message to the shared swarm message board."""
        with self._lock:
            msg = BoardMessage(
                id=f"msg_{uuid.uuid4().hex[:8]}",
                author=author,
                recipient=recipient,
                kind=kind,
                content=content,
            )
            self._messages.append(msg)
            # Bound messages memory
            if len(self._messages) > 500:
                self._messages = self._messages[-500:]
            return msg

    def get_messages(self, recipient: str | None = None, limit: int = 50) -> list[BoardMessage]:
        with self._lock:
            if not recipient or recipient == "all":
                return self._messages[-limit:]
            return [
                m for m in self._messages
                if m.recipient in ("all", recipient) or m.author == recipient
            ][-limit:]

    def get_worker(self, worker_id: str) -> SwarmWorker | None:
        with self._lock:
            return self._workers.get(worker_id)

    def update_worker_state(
        self,
        worker_id: str,
        state: WorkerState,
        output_summary: str | None = None,
        error: str | None = None,
    ) -> bool:
        with self._lock:
            worker = self._workers.get(worker_id)
            if not worker:
                return False
            worker.state = state
            if output_summary is not None:
                worker.output_summary = output_summary
            if error is not None:
                worker.error = error
            if state in (WorkerState.COMPLETED, WorkerState.FAILED, WorkerState.KILLED):
                worker.completed_at = datetime.now(timezone.utc).isoformat()
                self.post_message(
                    author=worker.name,
                    recipient="all",
                    kind="verdict",
                    content=f"Worker {worker.name} finished with state {state.value}. Summary: {output_summary or error or 'Done'}",
                )
            return True

    def terminate_worker(self, worker_id: str) -> bool:
        with self._lock:
            worker = self._workers.get(worker_id)
            if not worker:
                return False
            worker.state = WorkerState.KILLED
            worker.completed_at = datetime.now(timezone.utc).isoformat()
            self.post_message(
                author="coordinator",
                recipient="all",
                kind="update",
                content=f"Worker {worker.name} ({worker_id}) terminated.",
            )
            return True

    def terminate_all(self) -> int:
        with self._lock:
            count = 0
            for w in self._workers.values():
                if w.state in (WorkerState.WAITING, WorkerState.WORKING):
                    w.state = WorkerState.KILLED
                    w.completed_at = datetime.now(timezone.utc).isoformat()
                    count += 1
            if count > 0:
                self.post_message(
                    author="coordinator",
                    recipient="all",
                    kind="update",
                    content=f"Terminated all {count} active swarm workers.",
                )
            return count

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            workers = [w.to_dict() for w in self._workers.values()]
            active_count = sum(
                1 for w in self._workers.values()
                if w.state in (WorkerState.WAITING, WorkerState.WORKING)
            )
            return {
                "ok": True,
                "total_workers": len(self._workers),
                "active_workers": active_count,
                "max_concurrent": self.max_concurrent,
                "max_depth": self.max_depth,
                "workers": workers,
                "message_count": len(self._messages),
                "recent_messages": [m.to_dict() for m in self._messages[-20:]],
            }


_global_swarm: SubagentSwarmCoordinator | None = None
_global_swarm_lock = threading.Lock()


def get_swarm_coordinator() -> SubagentSwarmCoordinator:
    global _global_swarm
    with _global_swarm_lock:
        if _global_swarm is None:
            _global_swarm = SubagentSwarmCoordinator()
        return _global_swarm
