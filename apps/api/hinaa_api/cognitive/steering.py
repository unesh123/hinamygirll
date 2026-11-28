from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Union

logger = logging.getLogger("hinaa.cognitive.steering")

ClarificationStatus = Literal["pending", "answered", "expired"]


@dataclass
class ClarificationQuestion:
    question_id: str
    session_id: str
    prompt: str
    options: List[str]
    allow_multiple: bool = False
    status: ClarificationStatus = "pending"
    selected_answers: List[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    answered_at: Optional[str] = None


@dataclass
class SteerableSessionState:
    session_id: str
    is_interrupted: bool = False
    interrupt_reason: Optional[str] = None
    interrupt_timestamp: Optional[str] = None
    injected_redirection: Optional[str] = None
    pending_questions: List[ClarificationQuestion] = field(default_factory=list)


class SteeringController:
    """Manages real-time human-in-the-loop barge-in, interrupts, and interactive clarification cards."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: Dict[str, SteerableSessionState] = {}
        self._questions_by_id: Dict[str, ClarificationQuestion] = {}

    def _get_or_create(self, session_id: str) -> SteerableSessionState:
        if session_id not in self._sessions:
            self._sessions[session_id] = SteerableSessionState(session_id=session_id)
        return self._sessions[session_id]

    def interrupt(self, session_id: str, reason: str = "User barge-in") -> bool:
        """Signal an immediate interrupt on an active session or run."""
        with self._lock:
            state = self._get_or_create(session_id)
            state.is_interrupted = True
            state.interrupt_reason = reason
            state.interrupt_timestamp = datetime.now(timezone.utc).isoformat()
            logger.info("Session %s interrupted: %s", session_id, reason)
            return True

    def is_interrupted(self, session_id: str) -> bool:
        """Check whether an interrupt has been signaled for this session."""
        with self._lock:
            if session_id in self._sessions:
                return self._sessions[session_id].is_interrupted
            return False

    def resume(self, session_id: str, redirection: Optional[str] = None) -> bool:
        """Clear interrupt and resume execution, optionally injecting user redirection."""
        with self._lock:
            state = self._get_or_create(session_id)
            state.is_interrupted = False
            state.interrupt_reason = None
            state.injected_redirection = redirection.strip() if redirection else None
            logger.info("Session %s resumed with redirection: %s", session_id, redirection)
            return True

    def get_redirection(self, session_id: str) -> Optional[str]:
        """Fetch and consume any pending user redirection for the session."""
        with self._lock:
            if session_id in self._sessions:
                redir = self._sessions[session_id].injected_redirection
                self._sessions[session_id].injected_redirection = None
                return redir
            return None

    def ask_clarification(
        self,
        session_id: str,
        prompt: str,
        options: List[str],
        allow_multiple: bool = False,
    ) -> ClarificationQuestion:
        """Spawn a non-blocking multiple-choice question card for the user."""
        with self._lock:
            state = self._get_or_create(session_id)
            qid = f"clar_{uuid.uuid4().hex[:10]}"
            q = ClarificationQuestion(
                question_id=qid,
                session_id=session_id,
                prompt=prompt.strip(),
                options=options,
                allow_multiple=allow_multiple,
            )
            state.pending_questions.append(q)
            self._questions_by_id[qid] = q
            logger.info("Clarification question %s created for session %s: %s", qid, session_id, prompt[:60])
            return q

    def get_pending_clarifications(self, session_id: str) -> List[ClarificationQuestion]:
        with self._lock:
            if session_id in self._sessions:
                return [q for q in self._sessions[session_id].pending_questions if q.status == "pending"]
            return []

    def answer_clarification(
        self,
        question_id: str,
        answers: Union[str, List[str]],
    ) -> bool:
        """User responds to a clarification question card."""
        with self._lock:
            q = self._questions_by_id.get(question_id)
            if not q or q.status != "pending":
                return False

            if isinstance(answers, str):
                ans_list = [answers.strip()]
            else:
                ans_list = [str(a).strip() for a in answers if str(a).strip()]

            q.selected_answers = ans_list
            q.status = "answered"
            q.answered_at = datetime.now(timezone.utc).isoformat()
            logger.info("Clarification %s answered: %s", question_id, ans_list)
            return True


# Global singleton
_GLOBAL_STEERING_CONTROLLER: Optional[SteeringController] = None
_GLOBAL_STEERING_LOCK = threading.RLock()


def get_steering_controller() -> SteeringController:
    global _GLOBAL_STEERING_CONTROLLER
    if _GLOBAL_STEERING_CONTROLLER is None:
        with _GLOBAL_STEERING_LOCK:
            if _GLOBAL_STEERING_CONTROLLER is None:
                _GLOBAL_STEERING_CONTROLLER = SteeringController()
    return _GLOBAL_STEERING_CONTROLLER
