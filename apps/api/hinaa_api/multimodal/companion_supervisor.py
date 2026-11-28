"""Phase 20: Always-On Companion & Background Supervisor Daemon for HINA.

Supervises always-on background presence, tracks companion mood and energy levels,
dispatches proactive check-ins (milestones, health/wellness, task alerts),
and maintains daemon heartbeats.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("hinaa.multimodal.companion_supervisor")


@dataclass
class ProactiveNotification:
    notification_id: str
    kind: str  # milestone, wellness, system_alert, task_completion
    title: str
    message: str
    urgency: str = "normal"  # low, normal, urgent
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    dismissed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CompanionSupervisorState:
    companion_id: str = "hina_main"
    status: str = "alive"  # alive, idle, sleeping, busy
    mood: str = "curious"  # happy, curious, focused, sleepy
    energy_level: int = 100  # 0 to 100
    last_heartbeat: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    uptime_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CompanionSupervisor:
    """Supervises always-on companion daemon health, proactive check-ins, and notifications."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._start_time = time.time()
        self._state = CompanionSupervisorState()
        self._notifications: dict[str, ProactiveNotification] = {}

    def heartbeat(self, client_state: str = "alive") -> dict[str, Any]:
        """Record a daemon heartbeat ping and refresh liveness."""
        with self._lock:
            now = datetime.now(timezone.utc).isoformat()
            self._state.last_heartbeat = now
            self._state.status = client_state
            self._state.uptime_seconds = round(time.time() - self._start_time, 1)
            return {
                "ok": True,
                "status": self._state.status,
                "uptime_seconds": self._state.uptime_seconds,
                "last_heartbeat": now,
            }

    def dispatch_notification(
        self,
        kind: str,
        title: str,
        message: str,
        urgency: str = "normal",
    ) -> ProactiveNotification:
        """Create and queue a proactive companion notification."""
        with self._lock:
            notif_id = f"notif_{uuid.uuid4().hex[:8]}"
            notif = ProactiveNotification(
                notification_id=notif_id,
                kind=kind,
                title=title,
                message=message,
                urgency=urgency,
            )
            self._notifications[notif_id] = notif
            logger.info("Dispatched proactive notification %s: '%s'", notif_id, title)
            return notif

    def dismiss_notification(self, notification_id: str) -> bool:
        """Mark notification as acknowledged and dismissed."""
        with self._lock:
            notif = self._notifications.get(notification_id)
            if not notif:
                return False
            notif.dismissed = True
            return True

    def get_notifications(self, unread_only: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            results = list(self._notifications.values())
            if unread_only:
                results = [n for n in results if not n.dismissed]
            return [n.to_dict() for n in results]

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            self._state.uptime_seconds = round(time.time() - self._start_time, 1)
            return {
                "ok": True,
                "state": self._state.to_dict(),
                "pending_notifications_count": len([n for n in self._notifications.values() if not n.dismissed]),
            }


_global_companion_supervisor: CompanionSupervisor | None = None


def get_companion_supervisor() -> CompanionSupervisor:
    global _global_companion_supervisor
    if _global_companion_supervisor is None:
        _global_companion_supervisor = CompanionSupervisor()
    return _global_companion_supervisor
