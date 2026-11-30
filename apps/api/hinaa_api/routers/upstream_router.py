"""Router for verified upstream integrations (OpenAI Responses, Codex specialist, LibreChat link).

Every endpoint enforces HINA's existing authentication, org permission, local-host
policy, explicit consent, and redacted diagnostics without touching HINA's primary DB schema.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ..config import Settings, get_settings
from ..errors import HinaaError
from ..integrations.codex_specialist import (
    PINNED_CODEX_COMMIT,
    PINNED_CODEX_LICENSE,
    parse_workspace_allowlist,
    resolve_server_checkout,
    run_codex_review,
)
from ..orgs.permissions import TOOLS_EXECUTE
from ..persistence.auth import AuthContext, reached_through_edge, resolve_auth
from ..providers.capabilities import build_provider_capability_matrix
from ..tools import policy as tool_policy

PINNED_LIBRECHAT_COMMIT = "4700c44eb77c142b4f9f8b87476924f22890eb39"
PINNED_LIBRECHAT_LICENSE = "MIT"


def validate_librechat_url(raw_url: str | None) -> str | None:
    """Validate an external LibreChat workspace URL (HTTP/HTTPS only, no credentials)."""
    text = (raw_url or "").strip()
    if not text:
        return None
    parts = urlsplit(text)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    if parts.username or parts.password:
        return None
    return text.rstrip("/")


class CodexReviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str = Field(..., min_length=1, max_length=80)
    prompt: str = Field(..., min_length=3, max_length=32_000)
    timeout_seconds: float = Field(default=180.0, ge=1.0, le=900.0)
    confirmed: bool = False
    stream: bool = True


def _resolve_caller(
    request: Request,
    settings: Settings,
    *,
    allow_local_default: bool,
) -> AuthContext:
    memory = getattr(request.app.state, "memory_service", None)
    if memory is None:
        if settings.auth_mode == "dev" and not reached_through_edge(request):
            explicit_dev = (request.headers.get("X-HINAA-Dev-User") or "").strip()
            user = explicit_dev or (
                (settings.dev_auth_subject or "local-dev").strip() if allow_local_default else ""
            )
            if user:
                return AuthContext(
                    user_id=user,
                    auth_subject=user,
                    mode="dev",
                    org_id=user,
                    role="owner",
                    permissions=frozenset({TOOLS_EXECUTE}),
                )
        raise HinaaError("AUTH_REQUIRED", "Authentication service unavailable.", 401, True)
    return resolve_auth(
        request,
        settings,
        memory,
        authorization=request.headers.get("Authorization"),
        x_hinaa_dev_user=request.headers.get("X-HINAA-Dev-User"),
        allow_default_subject=(
            allow_local_default
            and (settings.allow_tunnel_dev_auth or not reached_through_edge(request))
        ),
    )


def create_upstream_router(settings: Settings | None = None) -> APIRouter:
    """Build router bound to the active Settings instance from `create_app`."""
    router = APIRouter(tags=["Upstream Integrations"])

    def _active_settings(request: Request) -> Settings:
        if settings is not None:
            return settings
        app_settings = getattr(request.app.state, "settings", None)
        return app_settings if isinstance(app_settings, Settings) else get_settings()

    @router.get("/v1/upstream/status")
    @router.get("/api/v1/upstream/status")
    async def upstream_status(request: Request) -> dict[str, Any]:
        """Return non-sensitive upstream integration readiness and safe workspace links."""
        active = _active_settings(request)
        _resolve_caller(request, active, allow_local_default=True)
        safe_librechat_url = (
            validate_librechat_url(active.librechat_url)
            if active.librechat_enabled
            else None
        )
        workspaces = list(parse_workspace_allowlist(active.codex_review_workspaces_raw).keys())
        return {
            "openaiResponses": {
                "providerId": "openai-responses",
                "optInOnly": True,
                "configured": bool(active.active_openai_key),
                "defaultModel": active.active_openai_model,
                "allowedModels": list(active.openai_allowed_models),
            },
            "codexSpecialist": {
                "readOnly": True,
                "commit": PINNED_CODEX_COMMIT,
                "license": PINNED_CODEX_LICENSE,
                "cliAvailable": bool(shutil.which("codex")),
                "workspaceIds": workspaces,
                "maxConcurrentPerTenant": active.codex_max_concurrent_reviews,
            },
            "librechat": {
                "enabled": bool(active.librechat_enabled and safe_librechat_url),
                "url": safe_librechat_url,
                "commit": PINNED_LIBRECHAT_COMMIT,
                "license": PINNED_LIBRECHAT_LICENSE,
                "isolatedDatabase": True,
                "iframeAllowed": False,
            },
        }

    @router.get("/v1/providers/capabilities")
    @router.get("/api/v1/providers/capabilities")
    async def provider_capabilities_matrix(request: Request) -> dict[str, Any]:
        """Return honest per-provider protocol capabilities and runtime telemetry."""
        active = _active_settings(request)
        _resolve_caller(request, active, allow_local_default=True)
        return build_provider_capability_matrix(active)

    @router.post("/v1/upstream/codex/review", response_model=None)
    @router.post("/api/v1/upstream/codex/review", response_model=None)
    async def invoke_codex_review(
        request: Request, body: CodexReviewBody = Body(...)
    ) -> JSONResponse | StreamingResponse:
        """Execute read-only Codex review behind auth, RBAC, policy, and explicit consent."""
        active = _active_settings(request)
        auth = _resolve_caller(request, active, allow_local_default=False)

        if TOOLS_EXECUTE not in auth.permissions and auth.role not in {"owner", "admin", "member"}:
            raise HinaaError(
                "PERMISSION_DENIED",
                "Role lacks permission to run the Codex review specialist.",
                403,
                False,
            )

        verdict = tool_policy.decide("codex_review", active, request.headers.get("host"))
        if not verdict.permitted:
            raise HinaaError(verdict.code, verdict.message, 403, False, True)

        if body.confirmed is not True:
            raise HinaaError(
                "EXPLICIT_CONFIRMATION_REQUIRED",
                "Codex read-only review requires explicit confirmation (confirmed=true).",
                403,
                False,
                True,
            )

        checkout = resolve_server_checkout(body.workspace_id, active)
        turn_id = getattr(request.state, "correlation_id", None) or f"codex-{uuid.uuid4().hex[:12]}"
        tenant_id = auth.tenant_id

        if not body.stream:
            messages: list[str] = []
            events: list[str] = []
            result_meta: dict[str, Any] = {}
            async for ev in run_codex_review(
                workspace=checkout,
                prompt=body.prompt,
                tenant_id=tenant_id,
                turn_id=turn_id,
                timeout_seconds=body.timeout_seconds,
                settings=active,
            ):
                if ev.get("type") == "codex.message" and ev.get("text"):
                    messages.append(str(ev["text"]))
                elif ev.get("type") == "codex.event":
                    events.append(str(ev.get("event") or ""))
                elif ev.get("type") == "codex.result":
                    result_meta = dict(ev)
            return JSONResponse(
                {
                    "turnId": turn_id,
                    "workspaceId": body.workspace_id,
                    "readOnly": True,
                    "messages": messages,
                    "events": events[-25:],
                    "result": result_meta,
                }
            )

        async def ndjson_stream() -> AsyncIterator[bytes]:
            try:
                async for ev in run_codex_review(
                    workspace=checkout,
                    prompt=body.prompt,
                    tenant_id=tenant_id,
                    turn_id=turn_id,
                    timeout_seconds=body.timeout_seconds,
                    settings=active,
                ):
                    if await request.is_disconnected():
                        raise asyncio.CancelledError()
                    yield (json.dumps(ev, ensure_ascii=False) + "\n").encode("utf-8")
            except HinaaError as exc:
                err = {"type": "codex.error", "code": exc.code, "message": exc.message}
                yield (json.dumps(err, ensure_ascii=False) + "\n").encode("utf-8")

        return StreamingResponse(ndjson_stream(), media_type="application/x-ndjson")

    return router


router = create_upstream_router()
