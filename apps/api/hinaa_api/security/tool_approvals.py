"""Server-issued approval tokens for high-risk tool execution.

``/v1/tools/execute`` used to accept ``confirmed=true, approvalSource="user"``
from the request body as proof a human approved the action: any caller could
assert it. For high-risk tools the proof is now a token this server issued:

1. A call without a valid token answers ``approval_required`` with a token
   bound to (user, tool name, SHA-256 of the canonical arguments), valid for a
   short time. The token is pending: holding it proves nothing.
2. The client shows the action to the user and, on their approval, calls
   ``POST /v1/tools/approvals/confirm`` with the token (a separate authenticated request),
   then re-posts the same call with ``approvalToken``. The token is checked and consumed atomically, so
   it executes the call once; changed arguments, another user, another tool, an
   expired or a replayed token are all refused.

The token engine is the existing Phase 15 ``ApprovalCeremonyManager`` (HMAC
signature, nonce, TTL, parameter digest, atomic consumption). It is backed by
an in-process store here because the API runs as a single uvicorn worker and
the ceremony's SQLite default path is not writable in the container image.
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

from hinaa_api.security.approvals import ApprovalCeremonyManager
from hinaa_api.security.contracts import ApprovalCeremonyToken

# Tools that must never run on a caller's say-so, whatever the registry flags say.
ALWAYS_REQUIRE_APPROVAL: frozenset[str] = frozenset(
    {
        "full_pc_control",
        "hacker_agent",
        "bypass_engine",
        "uncensored_mode",
        "continuous_loop",
    }
)

# Registry rows flagged requires_confirmation but whose only effect is reading
# the public web. They are left on the existing confirmation path (standing
# consent) because the chat auto-runs them; they touch no account, file or
# device of the user.
PUBLIC_WEB_READ_TOOLS: frozenset[str] = frozenset(
    {
        "web_search",
        "web_answer",
        "web_research",
        "web_research_status",
        "web_extract",
        "image_search",
        "deep_research",
        "finance_research",
        "tinyfish_search",
        "tinyfish_fetch",
    }
)

DEFAULT_TTL_SECONDS = 300.0
_MAX_PENDING = 10_000
_IGNORED_ARGUMENT_KEYS = frozenset({"userId", "user_id"})

# Benign actions the chat runs on the owner's own machine without a ceremony.
# They reach no account, credential or third party: playback opens a tab in the
# browser HINAA already owns. Without this, "play that song" would answer with
# an approval card every single time.
SAFE_AUTORUN_TOOLS: frozenset[str] = PUBLIC_WEB_READ_TOOLS | {
    "youtube_playback_request",
}


def requires_server_approval(tool_def: Any) -> bool:
    """High-risk: tier >= 3, risk "high", or a mutating tool the registry gates."""
    name = str(getattr(tool_def, "name", "") or "")
    if name in ALWAYS_REQUIRE_APPROVAL:
        return True
    if int(getattr(tool_def, "risk_tier", 1) or 1) >= 3:
        return True
    if str(getattr(tool_def, "risk_level", "") or "").lower() == "high":
        return True
    if name in SAFE_AUTORUN_TOOLS:
        return False
    return bool(getattr(tool_def, "requires_confirmation", False)) and not bool(
        getattr(tool_def, "is_read_only", False)
    )


def canonical_arguments(parameters: dict[str, Any] | None) -> dict[str, Any]:
    """The arguments a token is bound to. Identity keys are server-set, so excluded."""
    return {
        key: value
        for key, value in (parameters or {}).items()
        if key not in _IGNORED_ARGUMENT_KEYS
    }


class InMemoryApprovalStore:
    """The three store methods ApprovalCeremonyManager uses, kept in process memory."""

    def __init__(self) -> None:
        self._tokens: dict[str, ApprovalCeremonyToken] = {}
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        expired = [tid for tid, tok in self._tokens.items() if tok.expires_at <= now or tok.status == "CONSUMED"]
        for tid in expired:
            self._tokens.pop(tid, None)
        while len(self._tokens) >= _MAX_PENDING:
            self._tokens.pop(next(iter(self._tokens)))

    def save_approval_token(self, token: ApprovalCeremonyToken) -> None:
        with self._lock:
            if token.token_id not in self._tokens:
                self._prune(time.time())
            self._tokens[token.token_id] = token.model_copy()

    def get_approval_token(self, token_id: str) -> Optional[ApprovalCeremonyToken]:
        with self._lock:
            token = self._tokens.get(token_id)
            return token.model_copy() if token else None

    def consume_approval_token(self, token_id: str, nonce: str) -> bool:
        with self._lock:
            now = time.time()
            token = self._tokens.get(token_id)
            if (
                token is None
                or token.nonce != nonce
                or token.status != "APPROVED"
                or token.consumed_at is not None
                or token.expires_at <= now
            ):
                return False
            token.status = "CONSUMED"
            token.consumed_at = now
            return True


@dataclass(frozen=True)
class ApprovalChallenge:
    token: str
    tool_name: str
    expires_at: float
    parameters_digest: str


class ToolApprovalService:
    def __init__(self, ttl_seconds: float = DEFAULT_TTL_SECONDS) -> None:
        self.ttl_seconds = ttl_seconds
        self.store = InMemoryApprovalStore()
        self.ceremony = ApprovalCeremonyManager(store=self.store, signing_key=secrets.token_bytes(32))

    @staticmethod
    def _tenant(user_id: str) -> str:
        return f"user:{user_id}"

    @staticmethod
    def _action(tool_name: str) -> str:
        return f"tool:{tool_name}"

    def issue(self, *, user_id: str, tool_name: str, parameters: dict[str, Any]) -> ApprovalChallenge:
        token = self.ceremony.create_challenge(
            tenant_id=self._tenant(user_id),
            action=self._action(tool_name),
            parameters=canonical_arguments(parameters),
            ttl_seconds=self.ttl_seconds,
        )
        return ApprovalChallenge(
            token=token.token_id,
            tool_name=tool_name,
            expires_at=token.expires_at,
            parameters_digest=token.parameters_digest,
        )

    def approve(self, *, token: str, user_id: str) -> tuple[bool, str, str]:
        """Record the user's sign-off on a pending challenge: (ok, reason, tool_name).

        This is the only way a challenge becomes redeemable. It is a separate
        request from execution, so a caller that merely received the token from
        /v1/tools/execute cannot run the tool in the same breath.
        """
        stored = self.store.get_approval_token(token)
        if stored is None:
            return False, "TOKEN_NOT_FOUND", ""
        if stored.tenant_id != self._tenant(user_id):
            return False, "CROSS_TENANT_REPLAY_BLOCKED", ""
        tool_name = stored.action.removeprefix("tool:")
        if stored.status == "APPROVED":
            return True, "ALREADY_APPROVED", tool_name
        try:
            self.ceremony.approve_challenge(token, approver_id=user_id, approver_role="user")
        except (KeyError, ValueError, TimeoutError):
            return False, "TOKEN_EXPIRED_OR_USED", tool_name
        return True, "APPROVED", tool_name

    def redeem(self, *, token: str, user_id: str, tool_name: str, parameters: dict[str, Any]) -> tuple[bool, str]:
        """Check and consume. True once, for the same user, tool and arguments."""
        stored = self.store.get_approval_token(token)
        if stored is None:
            return False, "TOKEN_NOT_FOUND"
        # Check ownership before approving, so a token holder who is not its
        # user cannot even flip its state.
        if stored.tenant_id != self._tenant(user_id):
            return False, "CROSS_TENANT_REPLAY_BLOCKED"
        if stored.action != self._action(tool_name):
            return False, "ACTION_MISMATCH"
        # Holding a token is never approval. It must have been approved through
        # approve() first, a separate authenticated request.
        if stored.status != "APPROVED":
            return False, f"TOKEN_NOT_APPROVED_{stored.status}"
        return self.ceremony.verify_and_consume(
            token_id=token,
            action=self._action(tool_name),
            parameters=canonical_arguments(parameters),
            tenant_id=self._tenant(user_id),
        )


_service: ToolApprovalService | None = None
_service_lock = threading.Lock()


def get_tool_approval_service() -> ToolApprovalService:
    global _service
    with _service_lock:
        if _service is None:
            _service = ToolApprovalService()
        return _service
