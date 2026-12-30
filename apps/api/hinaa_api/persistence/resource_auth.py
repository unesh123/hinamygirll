"""Centralized server-verified resource & workspace ownership resolution.

Enforces consistent authenticated identity across Universal Resources, Skills,
Creative Assets, Persistent Computer Workspaces, and Parallel Worker Runs:
1. If server middleware attached a verified `AuthContext` (`request.state.hinaa_auth`),
   use `(ctx.tenant_id, ctx.user_id)` and NEVER trust client `X-Tenant-ID`/`X-User-ID`.
2. If the request traversed a public edge proxy (`reached_through_edge`) or runs
   in production / `clerk` / `oidc` mode, require `resolve_auth(...)` and fail closed
   with HTTP 401 when unauthenticated.
3. If `Authorization: Bearer ...` or `X-HINAA-Dev-User` is present alongside
   `app.state.settings` and `app.state.memory`, resolve through `resolve_auth(...)`.
4. Only on non-production local loopback dev / isolated unit-test apps without
   auth middleware do we allow explicit `X-Tenant-ID` / `X-User-ID` headers.
"""
from __future__ import annotations

import hmac
import os
import re
from typing import Optional

from fastapi import HTTPException, Request

from .auth import AuthContext, reached_through_edge, resolve_auth

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.:@-]{1,120}$")


def _clean_local_id(raw: Optional[str], default: str, field_name: str) -> str:
    if raw is None:
        return default
    val = raw.strip()
    if not val or not _SAFE_ID_RE.match(val):
        raise HTTPException(status_code=401, detail=f"Invalid {field_name} identity header.")
    return val


def resolve_verified_owner(
    request: Optional[Request],
    *,
    default_tenant: str = "default_tenant",
    default_user: str = "default_user",
) -> tuple[str, str]:
    """Return `(tenant_id, user_id)` derived from verified server-side auth."""
    if request is None:
        return default_tenant, default_user

    state = getattr(request, "state", None)
    cached = getattr(state, "hinaa_auth", None) if state is not None else None
    if isinstance(cached, AuthContext) and cached.user_id:
        return cached.tenant_id, cached.user_id
    if cached is not None and getattr(cached, "user_id", None):
        uid = str(cached.user_id)
        tid = str(getattr(cached, "tenant_id", None) or uid)
        return tid, uid

    app = getattr(request, "app", None)
    app_state = getattr(app, "state", None) if app is not None else None
    settings = getattr(app_state, "settings", None) if app_state is not None else None
    memory = getattr(app_state, "memory", None) if app_state is not None else None

    is_edge = reached_through_edge(request)
    is_prod = bool(
        settings is not None
        and (
            getattr(settings, "is_production", False)
            or str(getattr(settings, "environment", "") or "").lower() == "production"
        )
    )

    # Constant-time private beta Bearer token check (configured via HINAA_ACCESS_TOKEN in server .env.local).
    # Fails closed if token is unset or does not match; never allows unauthenticated public uploads.
    configured_token = (os.environ.get("HINAA_ACCESS_TOKEN") or "").strip()
    if configured_token:
        auth_hdr = (request.headers.get("Authorization") or "").strip()
        if auth_hdr.lower().startswith("bearer "):
            presented = auth_hdr[7:].strip()
            if presented and hmac.compare_digest(presented, configured_token):
                return "owner_tenant", "owner_user"

    if is_edge or is_prod:
        if settings is None or memory is None:
            raise HTTPException(
                status_code=401,
                detail="Verified server authentication is required for non-local or production requests.",
            )
        try:
            ctx = resolve_auth(request, settings, memory, allow_default_subject=False)
            return ctx.tenant_id, ctx.user_id
        except Exception as exc:
            code = int(getattr(exc, "status_code", 401) or 401)
            raise HTTPException(status_code=code, detail=str(getattr(exc, "message", "Authentication required."))) from exc

    has_explicit_auth = bool(
        request.headers.get("Authorization") or request.headers.get("X-HINAA-Dev-User")
    )
    auth_mode = str(getattr(settings, "auth_mode", "dev") or "dev").lower() if settings is not None else "dev"

    if settings is not None and memory is not None and (auth_mode in {"clerk", "oidc"} or has_explicit_auth):
        try:
            ctx = resolve_auth(request, settings, memory, allow_default_subject=(auth_mode != "oidc"))
            return ctx.tenant_id, ctx.user_id
        except Exception as exc:
            code = int(getattr(exc, "status_code", 401) or 401)
            raise HTTPException(status_code=code, detail=str(getattr(exc, "message", "Authentication required."))) from exc

    # Strictly local loopback dev / isolated test-client fallback
    tenant_id = _clean_local_id(request.headers.get("X-Tenant-ID"), default_tenant, "tenant")
    user_id = _clean_local_id(request.headers.get("X-User-ID"), default_user, "user")
    return tenant_id, user_id
