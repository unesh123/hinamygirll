"""Phase 22: Unified Typed Event Bus for HINA Core Engine.

Provides pub/sub event distribution across run.*, thought.*, tool.*, approval.*,
artifact.*, job.*, voice.*, and avatar.* domains with thread-safe history replay.
"""
from __future__ import annotations

import fnmatch
import logging
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

logger = logging.getLogger("hinaa.cognitive.event_bus")


@dataclass
class EngineEvent:
    event_id: str
    event_type: str  # run.*, thought.*, tool.*, approval.*, artifact.*, job.*, voice.*, avatar.*
    run_id: str
    source: str = "engine"
    step_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class EventBus:
    """Thread-safe publish/subscribe event bus with wildcard topic matching."""

    def __init__(self, max_history: int = 1000) -> None:
        self.max_history = max_history
        self._lock = threading.RLock()
        self._subscribers: dict[str, list[Callable[[EngineEvent], None]]] = {}
        self._history: list[EngineEvent] = []

    def subscribe(self, topic_pattern: str, handler: Callable[[EngineEvent], None]) -> None:
        """Subscribe a callback to an event pattern (e.g. 'tool.*', 'thought.*', '*')."""
        with self._lock:
            if topic_pattern not in self._subscribers:
                self._subscribers[topic_pattern] = []
            self._subscribers[topic_pattern].append(handler)

    def unsubscribe(self, topic_pattern: str, handler: Callable[[EngineEvent], None]) -> None:
        with self._lock:
            if topic_pattern in self._subscribers:
                self._subscribers[topic_pattern] = [
                    h for h in self._subscribers[topic_pattern] if h != handler
                ]

    def publish(
        self,
        event_type: str,
        run_id: str,
        payload: dict[str, Any] | None = None,
        step_id: str | None = None,
        source: str = "engine",
    ) -> EngineEvent:
        """Publish an event to all matching pattern subscribers and record in history."""
        payload = payload or {}
        event = EngineEvent(
            event_id=f"evt_{uuid.uuid4().hex[:8]}",
            event_type=event_type,
            run_id=run_id,
            step_id=step_id,
            source=source,
            payload=payload,
        )

        callbacks_to_invoke: list[Callable[[EngineEvent], None]] = []
        with self._lock:
            self._history.append(event)
            if len(self._history) > self.max_history:
                self._history = self._history[-self.max_history:]

            for pattern, handlers in self._subscribers.items():
                if fnmatch.fnmatch(event_type, pattern):
                    callbacks_to_invoke.extend(handlers)

        # Invoke callbacks outside lock to prevent deadlocks
        for cb in callbacks_to_invoke:
            try:
                cb(event)
            except Exception as e:
                logger.error("Error in event subscriber (%s) for %s: %s", cb, event_type, e)

        return event

    def get_events(
        self,
        run_id: str | None = None,
        event_prefix: str | None = None,
        limit: int = 50,
    ) -> list[EngineEvent]:
        """Query historical events matching run_id and/or prefix."""
        with self._lock:
            matched = self._history
            if run_id:
                matched = [e for e in matched if e.run_id == run_id]
            if event_prefix:
                matched = [e for e in matched if e.event_type.startswith(event_prefix)]
            return matched[-limit:]


_global_event_bus: EventBus | None = None
_global_bus_lock = threading.Lock()


def get_event_bus() -> EventBus:
    global _global_event_bus
    with _global_bus_lock:
        if _global_event_bus is None:
            _global_event_bus = EventBus()
        return _global_event_bus
