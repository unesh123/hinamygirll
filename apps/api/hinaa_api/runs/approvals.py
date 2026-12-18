"""Owner-bound signed approval ceremonies persisted in the canonical run store."""

from __future__ import annotations

import secrets
import os
import logging
import json
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

from ..security.approvals import ApprovalCeremonyManager
from ..security.contracts import ApprovalCeremonyToken

# Tools that must never run on a caller's say-so, whatever the registry flags say.
ALWAYS_REQUIRE_APPROVAL: frozenset[str] = frozenset(
    {
        "full_pc_control",
        "hacker_agent",
        "bypass_engine",
        "uncensored_mode",
        "continuous_loop",
        # Actuation the registry under-flags: autonomous browsing (navigate,
        # click, type, submit), raw shell, and the wallet (deposit/withdraw/spend).
        "browser_execute_task",
        "terminal_hands",
        "terminal_execute",
        "crypto_wallet",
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


def requires_server_approval(tool_def: Any, settings=None) -> bool:
    """High-risk: tier >= 3, risk "high", or a mutating tool the registry gates."""
    name = str(getattr(tool_def, "name", "") or "")
    if name == "web_search":
        from ..tools.search_policy import effective_search_provider, search_settings
        return effective_search_provider(settings or search_settings()) != "free"
    if name in ALWAYS_REQUIRE_APPROVAL:
        return True
    if int(getattr(tool_def, "risk_tier", 1) or 1) >= 3:
        return True
    if str(getattr(tool_def, "risk_level", "") or "").lower() == "high":
        return True
    if name in PUBLIC_WEB_READ_TOOLS:
        return False
    return bool(getattr(tool_def, "requires_confirmation", False)) and not bool(
        getattr(tool_def, "is_read_only", False)
    )


def canonical_arguments(parameters: dict[str, Any] | None) -> dict[str, Any]:
    """The arguments a token is bound to. Identity keys are server-set, so excluded."""
    return {
        key: value for key, value in (parameters or {}).items() if key not in _IGNORED_ARGUMENT_KEYS
    }


class SQLApprovalStore:
    """Signed token state, nonce consumption and key material survive restart."""

    def __init__(self, runs):
        self.runs = runs

    def save_approval_token(self, token):
        from .models import RunValue
        from .store import encode

        with self.runs.transaction() as session:
            row = session.get(RunValue, "approval:" + token.token_id)
            if row:
                existing = json.loads(row.data_json)
                if existing.get("status") == "CONSUMED":
                    return
            self.runs._put_value(session, "approval", token.token_id, token.model_dump(mode="json"))

    def get_approval_token(self, token_id):
        data = self.runs.get_value("approval", token_id)
        return ApprovalCeremonyToken.model_validate(data) if data else None

    def consume_approval_token(self, token_id, nonce):
        from .models import RunValue
        from .store import encode

        with self.runs.transaction() as session:
            row = session.get(RunValue, "approval:" + token_id, with_for_update=True)
            if row is None:
                return False
            data = json.loads(row.data_json)
            if (
                data["nonce"] != nonce
                or data["status"] != "APPROVED"
                or data.get("consumed_at") is not None
                or data["expires_at"] <= time.time()
            ):
                return False
            data.update(status="CONSUMED", consumed_at=time.time())
            row.data_json = encode(data)
            return True


# Compatibility name; storage is SQL even for an isolated in-memory test database.
InMemoryApprovalStore = SQLApprovalStore


@dataclass(frozen=True)
class ApprovalChallenge:
    token: str
    tool_name: str
    expires_at: float
    parameters_digest: str


class ToolApprovalService:
    def __init__(
        self,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        runs=None,
        *,
        signing_key: str | None = None,
        auth_mode: str | None = None,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        if runs is None:
            from .standalone import isolated_store

            runs = isolated_store()
        self.runs = runs
        self.store = SQLApprovalStore(runs)
        from .models import RunValue

        key = (
            signing_key
            if signing_key is not None
            else os.environ.get("HINAA_APPROVAL_SIGNING_KEY", "")
        ).strip()
        mode = auth_mode or os.environ.get("HINAA_AUTH_MODE", "dev")
        if key:
            try:
                if len(bytes.fromhex(key)) < 32:
                    raise ValueError()
            except ValueError:
                raise ValueError(
                    "HINAA_APPROVAL_SIGNING_KEY must be at least 32 bytes encoded as hexadecimal"
                ) from None
        elif mode != "dev":
            raise ValueError("HINAA_APPROVAL_SIGNING_KEY is required outside dev mode")
        else:
            logging.getLogger(__name__).warning(
                "DEV ONLY: approval signing key is stored in the database. Set HINAA_APPROVAL_SIGNING_KEY for deployment."
            )
            with runs.transaction() as session:
                runs.lock_identity(session, "internal:approval-signing-key")
                row = session.get(RunValue, "internal:approval-signing-key", with_for_update=True)
                if row is None:
                    key = secrets.token_hex(32)
                    runs._put_value(session, "internal", "approval-signing-key", {"key": key})
                else:
                    key = json.loads(row.data_json)["key"]
        self.ceremony = ApprovalCeremonyManager(store=self.store, signing_key=bytes.fromhex(key))

    @staticmethod
    def _tenant(user_id: str) -> str:
        return f"user:{user_id}"

    @staticmethod
    def _action(tool_name: str) -> str:
        return f"tool:{tool_name}"

    def issue(
        self, *, user_id: str, tool_name: str, parameters: dict[str, Any], run_id: str | None = None
    ) -> ApprovalChallenge:
        token = self.ceremony.create_challenge(
            tenant_id=self._tenant(user_id),
            action=self._action(tool_name),
            parameters=canonical_arguments(parameters),
            ttl_seconds=self.ttl_seconds,
        )
        from .identity import tool_run_id

        run_id = self.runs.create(
            user_id, "Approve " + tool_name, run_id=run_id or tool_run_id(user_id)
        )
        self.runs.put_value(
            "approval-run", token.token_id, {"owner": user_id, "run_id": run_id}, run_id
        )
        self.runs.set_status(user_id, run_id, "waiting_approval")
        self.runs.append(
            user_id,
            run_id,
            "approval.requested",
            {
                "approvalId": token.token_id,
                "tool": tool_name,
                "parametersDigest": token.parameters_digest,
            },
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
        except KeyError, ValueError, TimeoutError:
            return False, "TOKEN_EXPIRED_OR_USED", tool_name
        linked = self.run_for_token(token, user_id)
        if linked:
            self.runs.append(
                user_id, linked, "approval.resolved", {"approvalId": token, "approved": True}
            )
        return True, "APPROVED", tool_name

    def run_for_token(self, token, owner):
        link = self.runs.get_value("approval-run", token)
        if not link or link["owner"] != owner:
            return None
        return link["run_id"]

    def redeem(
        self, *, token: str, user_id: str, tool_name: str, parameters: dict[str, Any]
    ) -> tuple[bool, str]:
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
