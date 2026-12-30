"""Fail-closed Enterprise Admin Control Panel API (`/api/v1/admin/*`).

All routes require verified admin authentication (`HINAA_ACCESS_TOKEN` Bearer
token using timing-safe comparison when configured; loopback-only fallback in
local dev when no access token is set and request did not cross an edge proxy).
Customer API keys are encrypted with Fernet at rest and NEVER returned in
plaintext.
"""

from __future__ import annotations

import hmac
import os
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from ..admin_store import get_admin_store
from ..billing_plans import get_billing_plans_payload
from ..persistence.auth import reached_through_edge

router = APIRouter(tags=["admin"])


def _require_admin(request: Request) -> str:
    expected = (os.getenv("HINAA_ACCESS_TOKEN") or "").strip()
    auth_header = (request.headers.get("authorization") or "").strip()
    token = ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    elif request.headers.get("x-hinaa-token"):
        token = (request.headers.get("x-hinaa-token") or "").strip()

    if expected:
        if not token or not hmac.compare_digest(token, expected):
            raise HTTPException(status_code=401, detail="Admin authentication required.")
        return "admin"

    # When no token is configured, fail closed on ANY proxied or non-loopback request.
    has_proxy_hdr = any(
        request.headers.get(h)
        for h in ("x-forwarded-for", "x-forwarded-host", "x-real-ip", "cf-connecting-ip", "forwarded")
    )
    client_host = (request.client.host if request.client else "") or ""
    if reached_through_edge(request) or has_proxy_hdr or client_host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(status_code=401, detail="HINAA_ACCESS_TOKEN must be configured for remote admin access.")
    return "local-admin"


class CustomerCreateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(..., min_length=1, max_length=120)
    email: str = Field("", max_length=160)
    phone: str = Field("", max_length=40)
    planId: str = Field("starter", max_length=40)
    notes: str = Field("", max_length=1000)


class CustomerPatchIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    planId: str | None = None
    status: str | None = None
    allowedModels: list[str] | None = None
    monthlyCreditCap: int | None = Field(default=None, ge=0)
    expiresAt: str | None = None
    notes: str | None = None


class AssignKeyIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    apiKey: str = Field(..., min_length=10, max_length=512)
    baseUrl: str = Field("", max_length=260)
    planId: str | None = None
    allowedModels: list[str] | None = None
    expiresDays: int = Field(30, ge=1, le=3650)


class OrderCreateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    customerId: str = Field(..., min_length=1, max_length=80)
    planId: str = Field(..., min_length=1, max_length=40)
    amountNpr: int | None = Field(default=None, ge=0)
    paymentMethod: str = Field("esewa", max_length=30)
    paymentRef: str = Field("", max_length=120)
    notes: str = Field("", max_length=500)


class OrderDecisionIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    notes: str = Field("", max_length=500)


class UsageDeltaIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    credits: int = Field(..., ge=0, le=50_000_000)


class PublicOrderSubmitIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(..., min_length=1, max_length=120)
    googleEmail: str = Field(..., min_length=5, max_length=160)
    phone: str = Field("", max_length=40)
    planId: str = Field(..., min_length=1, max_length=40)
    paymentRef: str = Field("", max_length=120)
    paymentMethod: str = Field("bank_qr", max_length=30)


@router.post("/api/v1/orders/submit")
@router.post("/v1/orders/submit")
async def public_submit_order(body: PublicOrderSubmitIn) -> dict[str, Any]:
    """Public checkout endpoint (trihexdigital.shop flow): logs a pending_verification QR order for Admin review."""
    from ..billing_plans import get_plan_by_id

    plan = get_plan_by_id(body.planId)
    if not plan or int(plan["priceNpr"]) <= 0:
        raise HTTPException(status_code=400, detail="Please choose a valid paid plan (Pro, Max, or Ultra).")
    email = body.googleEmail.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid Google signup email.")
    store = get_admin_store()
    existing = store.list_customers(search=email, limit=5)
    match = next((c for c in existing if (c.get("email") or "").strip().lower() == email), None)
    if not match:
        match = store.create_customer(
            name=body.name.strip(),
            email=email,
            phone=body.phone.strip(),
            plan_id=plan["id"],
            notes="Submitted via Bank QR checkout",
            actor="checkout",
        )
    order = store.create_order(
        customer_id=match["id"],
        plan_id=plan["id"],
        amount_npr=int(plan["priceNpr"]),
        payment_method=body.paymentMethod.strip() or "bank_qr",
        payment_ref=body.paymentRef.strip(),
        notes="Awaiting WhatsApp payment proof verification",
        actor="checkout",
    )
    return {
        "orderId": order["id"],
        "planId": plan["id"],
        "planName": plan["name"],
        "amountNpr": order["amountNpr"],
        "status": order["status"],
    }


@router.get("/api/v1/admin/overview")
@router.get("/v1/admin/overview")
async def admin_overview(request: Request) -> dict[str, Any]:
    _require_admin(request)
    store = get_admin_store()
    return {
        "overview": store.get_overview(),
        "plans": get_billing_plans_payload()["plans"],
    }


@router.get("/api/v1/admin/customers")
@router.get("/v1/admin/customers")
async def admin_list_customers(
    request: Request,
    search: str = Query("", max_length=120),
    status: str = Query("", max_length=30),
    limit: int = Query(200, ge=1, le=500),
) -> dict[str, Any]:
    _require_admin(request)
    return {"customers": get_admin_store().list_customers(search=search, status=status, limit=limit)}


@router.post("/api/v1/admin/customers")
@router.post("/v1/admin/customers")
async def admin_create_customer(request: Request, body: CustomerCreateIn) -> dict[str, Any]:
    actor = _require_admin(request)
    cust = get_admin_store().create_customer(
        name=body.name,
        email=body.email,
        phone=body.phone,
        plan_id=body.planId,
        notes=body.notes,
        actor=actor,
    )
    return {"customer": cust}


@router.patch("/api/v1/admin/customers/{cid}")
@router.patch("/v1/admin/customers/{cid}")
async def admin_update_customer(request: Request, cid: str, body: CustomerPatchIn) -> dict[str, Any]:
    actor = _require_admin(request)
    try:
        cust = get_admin_store().update_customer(
            cid,
            plan_id=body.planId,
            status=body.status,
            allowed_models=body.allowedModels,
            monthly_credit_cap=body.monthlyCreditCap,
            expires_at=body.expiresAt,
            notes=body.notes,
            actor=actor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return {"customer": cust}


@router.post("/api/v1/admin/customers/{cid}/assign-key")
@router.post("/v1/admin/customers/{cid}/assign-key")
async def admin_assign_key(request: Request, cid: str, body: AssignKeyIn) -> dict[str, Any]:
    actor = _require_admin(request)
    try:
        cust = get_admin_store().assign_api_key(
            cid,
            api_key=body.apiKey,
            base_url=body.baseUrl,
            plan_id=body.planId,
            allowed_models=body.allowedModels,
            expires_days=body.expiresDays,
            actor=actor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return {"customer": cust, "message": f"Dedicated key assigned ({cust['apiKeyHint']}). Customer is now active."}


@router.post("/api/v1/admin/customers/{cid}/revoke-key")
@router.post("/v1/admin/customers/{cid}/revoke-key")
async def admin_revoke_key(request: Request, cid: str) -> dict[str, Any]:
    actor = _require_admin(request)
    cust = get_admin_store().revoke_api_key(cid, actor=actor)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return {"customer": cust}


@router.post("/api/v1/admin/customers/{cid}/usage")
@router.post("/v1/admin/customers/{cid}/usage")
async def admin_record_usage(request: Request, cid: str, body: UsageDeltaIn) -> dict[str, Any]:
    actor = _require_admin(request)
    cust = get_admin_store().add_usage(cid, body.credits, actor=actor)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return {"customer": cust}


@router.get("/api/v1/admin/orders")
@router.get("/v1/admin/orders")
async def admin_list_orders(
    request: Request,
    status: str = Query("", max_length=40),
    limit: int = Query(200, ge=1, le=500),
) -> dict[str, Any]:
    _require_admin(request)
    return {"orders": get_admin_store().list_orders(status=status, limit=limit)}


@router.post("/api/v1/admin/orders")
@router.post("/v1/admin/orders")
async def admin_create_order(request: Request, body: OrderCreateIn) -> dict[str, Any]:
    actor = _require_admin(request)
    try:
        order = get_admin_store().create_order(
            customer_id=body.customerId,
            plan_id=body.planId,
            amount_npr=body.amountNpr,
            payment_method=body.paymentMethod,
            payment_ref=body.paymentRef,
            notes=body.notes,
            actor=actor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"order": order}


@router.post("/api/v1/admin/orders/{oid}/verify")
@router.post("/v1/admin/orders/{oid}/verify")
async def admin_verify_order(request: Request, oid: str, body: OrderDecisionIn = OrderDecisionIn()) -> dict[str, Any]:
    actor = _require_admin(request)
    order = get_admin_store().verify_order(oid, actor=actor, notes=body.notes)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    return {"order": order}


@router.post("/api/v1/admin/orders/{oid}/reject")
@router.post("/v1/admin/orders/{oid}/reject")
async def admin_reject_order(request: Request, oid: str, body: OrderDecisionIn = OrderDecisionIn()) -> dict[str, Any]:
    actor = _require_admin(request)
    order = get_admin_store().reject_order(oid, actor=actor, notes=body.notes)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    return {"order": order}


@router.get("/api/v1/admin/audit")
@router.get("/v1/admin/audit")
async def admin_audit_log(request: Request, limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    _require_admin(request)
    return {"audit": get_admin_store().list_audit(limit=limit)}
