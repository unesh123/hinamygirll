"""codex_review tool — Read-only repository review specialist powered by Codex CLI.

Strictly isolated behind HINA's tool registry, risk tiering (Tier 3),
approval policy (`LOCAL_EFFECT_TOOLS`), server-selected secret-free Git
checkouts, stripped environment variables, and RunLedger receipts.
This tool CANNOT write files or mutate repositories (keep `coding_agent`
for verified code edits).
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..config import get_settings
from ..errors import HinaaError
from ..integrations.codex_specialist import (
    resolve_server_checkout,
    run_codex_review,
)
from ..ops.context import tenant_id_var
from .registry import RiskTier, ToolDefinition, ToolEffect, registry

logger = logging.getLogger("hinaa.tools.codex_review")


class CodexReviewParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str = Field(
        ...,
        min_length=1,
        max_length=80,
        description="Server-allowlisted review workspace identifier (never a raw host path).",
    )
    prompt: str = Field(
        ...,
        min_length=3,
        max_length=32_000,
        description="Read-only inspection or code review instruction.",
    )
    timeout_seconds: float = Field(
        default=180.0,
        ge=1.0,
        le=900.0,
        description="Maximum review runtime in seconds (1..900).",
    )


async def codex_review_handler(params: CodexReviewParams) -> dict[str, Any]:
    """Execute read-only Codex review against a server-selected secret-free checkout."""
    settings = get_settings()
    tenant_id = (tenant_id_var.get() or "").strip() or "local-owner"
    turn_id = f"codex-{uuid.uuid4().hex[:12]}"

    try:
        checkout = resolve_server_checkout(params.workspace_id, settings)
    except HinaaError as exc:
        return {
            "status": "error",
            "code": exc.code,
            "error": exc.message,
            "read_only": True,
        }

    messages: list[str] = []
    event_names: list[str] = []
    final_result: dict[str, Any] = {}

    try:
        async for ev in run_codex_review(
            workspace=checkout,
            prompt=params.prompt,
            tenant_id=tenant_id,
            turn_id=turn_id,
            timeout_seconds=params.timeout_seconds,
            settings=settings,
        ):
            kind = ev.get("type")
            if kind == "codex.message" and ev.get("text"):
                messages.append(str(ev["text"]))
            elif kind == "codex.event":
                event_names.append(str(ev.get("event") or ""))
            elif kind == "codex.result":
                final_result = dict(ev)
    except HinaaError as exc:
        return {
            "status": "error",
            "code": exc.code,
            "error": exc.message,
            "turn_id": turn_id,
            "read_only": True,
        }

    return {
        "status": "success" if final_result.get("success") else "failed",
        "read_only": True,
        "workspace_id": params.workspace_id,
        "turn_id": turn_id,
        "exit_code": final_result.get("exit_code"),
        "messages": messages,
        "events": event_names[-25:],
        "summary": (
            "\n\n".join(messages)
            if messages
            else "Codex read-only review finished with no messages."
        ),
    }


codex_review_def = ToolDefinition(
    name="codex_review",
    display_name="Codex Read-Only Review Specialist",
    description=(
        "Run pinned OpenAI Codex CLI strictly as a read-only code reviewer (`--sandbox read-only`) "
        "on a server-allowlisted secret-free Git checkout. Cannot edit files, write patches, or "
        "bypass workspace isolation; use `coding_agent` for file modifications."
    ),
    parameters={
        "workspace_id": {
            "type": "string",
            "description": (
                "Server-allowlisted checkout ID configured in HINAA_CODEX_REVIEW_WORKSPACES."
            ),
        },
        "prompt": {
            "type": "string",
            "description": "Read-only review or static audit question.",
        },
        "timeout_seconds": {
            "type": "number",
            "description": "Review timeout in seconds (1..900).",
        },
    },
    required_parameters=["workspace_id", "prompt"],
    requires_confirmation=True,
    risk_level="high",
    risk_tier=int(RiskTier.TIER_3_PROCESS),
    tool_effect=ToolEffect.EXECUTE_PROCESS,
    is_read_only=True,
    is_concurrency_safe=False,
    is_destructive=False,
    is_long_running=True,
    audit_category="code",
)

registry.register(codex_review_def, codex_review_handler)
