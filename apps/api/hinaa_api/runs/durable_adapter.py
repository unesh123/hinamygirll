"""Legacy fixed-workflow adapter backed by the canonical SQL journal."""

from __future__ import annotations
import hashlib
from datetime import datetime, timezone
import json
import logging
import time
import uuid
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from pydantic import BaseModel, Field
from .standalone import isolated_store
from .store import encode

logger = logging.getLogger(__name__)


class WorkflowStatus(str, Enum):
    INITIALIZED = "initialized"
    RUNNING = "running"
    CHECKPOINTED = "checkpointed"
    COMPLETED = "completed"
    FAILED = "failed"
    COMPENSATING = "compensating"


class DurableEvent(BaseModel):
    event_id: str
    run_id: str
    sequence: int
    event_type: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    pre_state_hash: str = ""
    post_state_hash: str = ""
    timestamp: float = Field(default_factory=time.time)


class WorkflowCheckpoint(BaseModel):
    checkpoint_id: str
    workflow_id: str
    run_id: str
    completed_step_index: int
    state_variables: Dict[str, Any] = Field(default_factory=dict)
    last_event_hash: str = ""
    idempotency_keys: List[str] = Field(default_factory=list)
    timestamp: float = Field(default_factory=time.time)


class WorkflowStep(BaseModel):
    step_id: str
    name: str
    idempotency_key: str
    handler_name: str
    params: Dict[str, Any] = Field(default_factory=dict)


class DurableRuntime:
    def __init__(self, checkpoint_dir=None):
        self.storage_dir = Path(checkpoint_dir or ".hina/checkpoints")
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.events_dir = self.storage_dir / "events"
        self.events_dir.mkdir(exist_ok=True)
        self.store = isolated_store(
            "sqlite+pysqlite:///" + str((self.storage_dir / "runs.db").resolve())
        )
        self._handlers = {}
        self.owner = "legacy:durable"
        self._import_legacy()

    def _key(self, workflow_id):
        return hashlib.sha256(workflow_id.encode()).hexdigest()

    def _import_legacy(self):
        imported = [
            (DurableEvent.model_validate_json(path.read_text(encoding="utf8")), path)
            for path in self.events_dir.glob("*.json")
        ]
        for event, path in sorted(imported, key=lambda item: (item[0].run_id, item[0].sequence)):
            if (
                self._hash_event(
                    event.pre_state_hash, event.event_type, event.payload, event.timestamp
                )
                != event.post_state_hash
            ):
                raise ValueError("Legacy event hash mismatch: " + path.name)
            self.store.create(self.owner, "Imported durable workflow", run_id=event.run_id)
            self.store.append(
                self.owner,
                event.run_id,
                event.event_type,
                {"legacyDurable": event.model_dump(mode="json")},
                event_id=event.event_id,
                ts=datetime.fromtimestamp(event.timestamp, timezone.utc).isoformat(),
            )
        for path in sorted(self.storage_dir.glob("chk_*.json")):
            checkpoint = WorkflowCheckpoint.model_validate_json(path.read_text(encoding="utf8"))
            if self.store.get_value("workflow", self._key(checkpoint.workflow_id)) is None:
                self.store.create(self.owner, "Imported durable workflow", run_id=checkpoint.run_id)
                self.save_checkpoint(checkpoint)

    def register_step_handler(self, name, handler):
        self._handlers[name] = handler

    def _hash_event(self, prev_hash, event_type, payload, ts):
        raw = f"{prev_hash}:{event_type}:{json.dumps(payload, sort_keys=True)}:{ts}"
        return hashlib.sha256(raw.encode("utf8")).hexdigest()

    def record_event(self, run_id, sequence, event_type, payload, prev_hash):
        ts = time.time()
        event = DurableEvent(
            event_id="ev_" + uuid.uuid4().hex[:12],
            run_id=run_id,
            sequence=sequence,
            event_type=event_type,
            payload=payload,
            pre_state_hash=prev_hash,
            post_state_hash=self._hash_event(prev_hash, event_type, payload, ts),
            timestamp=ts,
        )
        self.store.append(
            self.owner,
            run_id,
            event_type,
            {"legacyDurable": event.model_dump(mode="json")},
            event_id=event.event_id,
        )
        return event

    def save_checkpoint(self, checkpoint):
        self.store.put_value(
            "workflow",
            self._key(checkpoint.workflow_id),
            checkpoint.model_dump(mode="json"),
            checkpoint.run_id,
        )

    def load_latest_checkpoint(self, workflow_id):
        data = self.store.get_value("workflow", self._key(workflow_id))
        return WorkflowCheckpoint.model_validate(data) if data else None

    async def execute_workflow(
        self, workflow_id, steps, initial_state=None, simulate_crash_at_step=None
    ):
        checkpoint = self.load_latest_checkpoint(workflow_id)
        run_id = checkpoint.run_id if checkpoint else "run_" + uuid.uuid4().hex[:24]
        self.store.create(self.owner, workflow_id, run_id=run_id)
        self.store.set_status(self.owner, run_id, "running")
        state = dict(initial_state or {})
        completed_keys = []
        last_hash = "GENESIS"
        start = 0
        if checkpoint:
            state.update(checkpoint.state_variables)
            completed_keys = list(checkpoint.idempotency_keys)
            last_hash = checkpoint.last_event_hash
            start = checkpoint.completed_step_index + 1
        sequence = self.store.get(self.owner, run_id)["lastSeq"]
        event = self.record_event(
            run_id,
            sequence,
            "workflow_started",
            {"workflow_id": workflow_id, "resumed_from": start},
            last_hash,
        )
        sequence += 1
        last_hash = event.post_state_hash
        for index in range(start, len(steps)):
            step = steps[index]
            if simulate_crash_at_step is not None and index == simulate_crash_at_step:
                self.store.set_status(self.owner, run_id, "paused")
                raise RuntimeError(f"Simulated Process Crash at step {index} ({step.name})")
            if step.idempotency_key in completed_keys:
                continue
            effect, status, result = self.store.reserve_effect(
                self.owner,
                run_id,
                "durable:" + step.handler_name,
                step.params,
                run_id + ":" + step.idempotency_key,
                uuid.uuid4().hex,
            )
            if status not in {"claimed", "completed"}:
                self.store.set_status(self.owner, run_id, "paused")
                raise RuntimeError(
                    "Effect outcome uncertain; reconciliation is required before retry"
                )
            event = self.record_event(
                run_id,
                sequence,
                "step_started",
                {"step_id": step.step_id, "name": step.name},
                last_hash,
            )
            sequence += 1
            last_hash = event.post_state_hash
            if status != "completed":
                handler = self._handlers.get(step.handler_name)
                if handler is None:
                    raise ValueError("No handler registered for " + step.handler_name)
                result = handler(step.params, state)
                self.store.complete_effect(self.owner, effect, result)
            state["result_" + step.step_id] = result
            completed_keys.append(step.idempotency_key)
            event = self.record_event(
                run_id,
                sequence,
                "step_completed",
                {"step_id": step.step_id, "result": str(result)},
                last_hash,
            )
            sequence += 1
            last_hash = event.post_state_hash
            self.save_checkpoint(
                WorkflowCheckpoint(
                    checkpoint_id="chk_" + uuid.uuid4().hex[:8],
                    workflow_id=workflow_id,
                    run_id=run_id,
                    completed_step_index=index,
                    state_variables=state,
                    last_event_hash=last_hash,
                    idempotency_keys=completed_keys,
                )
            )
        event = self.record_event(
            run_id, sequence, "workflow_completed", {"workflow_id": workflow_id}, last_hash
        )
        self.store.set_status(self.owner, run_id, "succeeded")
        return {
            "status": WorkflowStatus.COMPLETED,
            "workflow_id": workflow_id,
            "run_id": run_id,
            "final_state": state,
            "total_events": self.store.get(self.owner, run_id)["lastSeq"],
            "final_hash": event.post_state_hash,
        }
