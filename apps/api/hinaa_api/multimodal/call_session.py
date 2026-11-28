"""Phase 18: Real-Time Full-Duplex Voice Pipeline & Call Mode for HINA.

Implements full-duplex conversational voice sessions, Voice Activity Detection (VAD)
state tracking, barge-in interrupt handling, and sub-second turn latency tracking.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("hinaa.multimodal.call_session")


@dataclass
class VoiceCallSession:
    session_id: str
    user_id: str
    state: str = "IDLE"  # IDLE, LISTENING, USER_SPEAKING, THINKING, AGENT_SPEAKING, INTERRUPTED, CLOSED
    current_turn_id: str | None = None
    barge_in_count: int = 0
    total_turns: int = 0
    last_user_speech_at: float = 0.0
    last_agent_speech_at: float = 0.0
    average_turn_latency_ms: float = 0.0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CallSessionManager:
    """Orchestrates full-duplex voice call sessions and barge-in state machines."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, VoiceCallSession] = {}

    def start_call(self, user_id: str = "local_user") -> VoiceCallSession:
        """Initialize a new full-duplex voice call session."""
        with self._lock:
            session_id = f"call_{uuid.uuid4().hex[:8]}"
            session = VoiceCallSession(
                session_id=session_id,
                user_id=user_id,
                state="LISTENING",
            )
            self._sessions[session_id] = session
            logger.info("Started voice call session %s for user %s", session_id, user_id)
            return session

    def process_vad_event(self, session_id: str, event_type: str) -> dict[str, Any]:
        """Process real-time VAD state transitions (speech_start, speech_stop, silence_timeout)."""
        with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise KeyError(f"Session {session_id} not found")

            now = time.time()
            if event_type == "speech_start":
                # If agent was speaking and user starts talking, handle barge-in interrupt!
                if session.state == "AGENT_SPEAKING":
                    session.barge_in_count += 1
                    session.state = "INTERRUPTED"
                    logger.info("Barge-in interrupt triggered in session %s (count: %d)", session_id, session.barge_in_count)
                else:
                    session.state = "USER_SPEAKING"
                session.last_user_speech_at = now

            elif event_type == "speech_stop":
                session.state = "THINKING"

            elif event_type == "agent_started_speaking":
                session.state = "AGENT_SPEAKING"
                session.last_agent_speech_at = now

            elif event_type == "agent_finished_speaking":
                session.state = "LISTENING"

            return {
                "ok": True,
                "session_id": session_id,
                "state": session.state,
                "barge_in_count": session.barge_in_count,
            }

    def trigger_barge_in(self, session_id: str) -> dict[str, Any]:
        """Explicitly interrupt current agent utterance when user interrupts."""
        with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise KeyError(f"Session {session_id} not found")

            session.barge_in_count += 1
            session.state = "INTERRUPTED"
            logger.info("Explicit barge-in cancelled agent speech stream in session %s", session_id)
            return {
                "ok": True,
                "interrupted": True,
                "session_id": session_id,
                "state": session.state,
                "barge_in_count": session.barge_in_count,
            }

    def record_turn(
        self,
        session_id: str,
        user_text: str,
        response_text: str,
        latency_ms: float = 120.0,
    ) -> dict[str, Any]:
        """Record completed conversational turn in voice session."""
        with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise KeyError(f"Session {session_id} not found")

            session.total_turns += 1
            session.current_turn_id = f"turn_{uuid.uuid4().hex[:6]}"
            # Update moving average turn latency
            if session.total_turns == 1:
                session.average_turn_latency_ms = latency_ms
            else:
                session.average_turn_latency_ms = (session.average_turn_latency_ms * 0.7) + (latency_ms * 0.3)

            session.state = "AGENT_SPEAKING"
            return {
                "ok": True,
                "session_id": session_id,
                "turn_id": session.current_turn_id,
                "user_text": user_text,
                "response_text": response_text,
                "latency_ms": latency_ms,
                "average_latency_ms": round(session.average_turn_latency_ms, 1),
            }

    def end_call(self, session_id: str) -> bool:
        """Close full-duplex call session."""
        with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                return False
            session.state = "CLOSED"
            return True

    def get_session(self, session_id: str) -> VoiceCallSession | None:
        with self._lock:
            return self._sessions.get(session_id)


_global_call_manager: CallSessionManager | None = None


def get_call_session_manager() -> CallSessionManager:
    global _global_call_manager
    if _global_call_manager is None:
        _global_call_manager = CallSessionManager()
    return _global_call_manager
