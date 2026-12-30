"""Enterprise Admin Command Center API (`/api/v1/admin/*`) & Public 3-QR Checkout.

Security guarantees:
- Separate AES-256-GCM encrypted `HttpOnly` admin session cookie (`hina_admin_sess`,
  format `v3.<iv>.<tag>.<ct>`, 8h TTL, `SameSite=Lax`, `Secure` on HTTPS/prod)
- Timing-safe credential comparison (`hmac.compare_digest`) + optional
  `ADMIN_ALLOWED_EMAILS` allowlist
- Fail-closed `401` on every `/api/v1/admin/*` route when unauthenticated
- Private payment proof storage (`private_proofs/`), validated via Pillow decode
  (size/dimension limits, EXIF stripped, UUID filename), served ONLY through
  admin-gated `/api/v1/admin/proof-view` with strict path-traversal rejection
- Zero owner cost/profit/margin exposure on any public route
- Fernet-encrypted dedicated customer API keys at rest (never returned plaintext)
- Timing-safe `CRON_SECRET` bearer gate on `POST /api/cron/scheduler-tick`
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from ..admin_store import get_admin_store, get_private_proofs_dir, get_public_qr_dir
from ..persistence.auth import reached_through_edge

router = APIRouter(tags=["admin"])

ADMIN_COOKIE_NAME = "hina_admin_sess"
ADMIN_SESSION_TTL_SEC = 8 * 3600
USER_COOKIE_NAME = "hina_user_sess"
USER_SESSION_TTL_SEC = 7 * 24 * 3600
MAX_PROOF_BYTES = 4 * 1024 * 1024
MAX_QR_BYTES = 4 * 1024 * 1024
_SAFE_FILENAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,120}$")


def _b64u_enc(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_dec(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _has_proxy_headers(request: Request) -> bool:
    return any(
        request.headers.get(h)
        for h in ("x-forwarded-for", "x-forwarded-host", "x-real-ip", "cf-connecting-ip", "forwarded")
    )


def _is_loopback(request: Request) -> bool:
    if reached_through_edge(request) or _has_proxy_headers(request):
        return False
    client_host = (request.client.host if request.client else "") or ""
    return client_host in {"127.0.0.1", "::1", "localhost", "testclient"}


def _is_https_request(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return proto == "https" or request.url.scheme == "https" or (os.getenv("HINAA_ENV") or "").lower() == "production"


def _session_key() -> bytes:
    auth_secret = (os.getenv("AUTH_SECRET") or "").strip()
    admin_pw = (os.getenv("ADMIN_LOGIN_PASSWORD") or "").strip()
    access_tok = (os.getenv("HINAA_ACCESS_TOKEN") or "").strip()
    vault = (os.getenv("ADMIN_VAULT_SECRET") or "").strip()
    seed = "|".join([auth_secret, admin_pw, access_tok, vault])
    if not seed.replace("|", ""):
        seed = "hina-local-dev-admin-session-key"
    return hmac.new(b"hina-admin-sess-v3", seed.encode("utf-8"), hashlib.sha256).digest()


def _user_session_key() -> bytes:
    """Strictly separate key domain from admin cookies so privilege escalation is impossible."""
    auth_secret = (os.getenv("AUTH_SECRET") or "").strip()
    vault = (os.getenv("ADMIN_VAULT_SECRET") or "").strip()
    access_tok = (os.getenv("HINAA_ACCESS_TOKEN") or "").strip()
    seed = "|".join([auth_secret, vault, access_tok]) or "hina-local-dev-user-session-key"
    return hmac.new(b"hina-user-sess-u1", seed.encode("utf-8"), hashlib.sha256).digest()


def _google_client_id() -> str:
    return (os.getenv("GOOGLE_CLIENT_ID") or os.getenv("GOOGLE_OAUTH_CLIENT_ID") or "").strip()


def _encrypt_user_session(customer_id: str, email: str, user_code: str) -> str:
    now = int(time.time())
    payload = json.dumps(
        {"cid": customer_id, "email": email, "ucode": user_code, "iat": now, "exp": now + USER_SESSION_TTL_SEC},
        separators=(",", ":"),
    ).encode("utf-8")
    iv = os.urandom(12)
    aes = AESGCM(_user_session_key())
    ct_and_tag = aes.encrypt(iv, payload, b"hina_user_sess:u1")
    ct, tag = ct_and_tag[:-16], ct_and_tag[-16:]
    return f"u1.{_b64u_enc(iv)}.{_b64u_enc(tag)}.{_b64u_enc(ct)}"


def _decrypt_user_session(token: str) -> dict[str, Any] | None:
    if not token or not token.startswith("u1."):
        return None
    parts = token.split(".")
    if len(parts) != 4:
        return None
    try:
        iv, tag, ct = _b64u_dec(parts[1]), _b64u_dec(parts[2]), _b64u_dec(parts[3])
        if len(iv) != 12 or len(tag) != 16:
            return None
        aes = AESGCM(_user_session_key())
        raw = aes.decrypt(iv, ct + tag, b"hina_user_sess:u1")
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or int(data.get("exp") or 0) <= int(time.time()):
            return None
        return data
    except Exception:
        return None


def _require_customer(request: Request) -> dict[str, Any]:
    tok = (request.cookies.get(USER_COOKIE_NAME) or "").strip()
    if not tok:
        bearer = _extract_bearer(request)
        if bearer.startswith("u1."):
            tok = bearer
    sess = _decrypt_user_session(tok)
    if not sess or not sess.get("cid"):
        raise HTTPException(status_code=401, detail="Please sign in with your Google account first.")
    cust = get_admin_store().get_customer_by_id(str(sess["cid"]))
    if not cust:
        raise HTTPException(status_code=401, detail="Account session not found. Please sign in again.")
    return cust


def resolve_customer_dedicated_key(request: Request) -> tuple[str, str] | None:
    """Internal server-only bridge: decrypt dedicated key for active non-expired Google customer."""
    try:
        cust = _require_customer(request)
    except HTTPException:
        return None
    if cust.get("status") != "active" or cust.get("revokedAt"):
        return None
    exp = cust.get("expiresAt")
    if exp:
        try:
            from datetime import datetime, timezone

            if datetime.fromisoformat(str(exp).replace("Z", "+00:00")) <= datetime.now(timezone.utc):
                return None
        except Exception:
            pass
    return get_admin_store().decrypt_customer_key_internal(cust["id"])


def _public_customer_view(cust: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": cust["id"],
        "userCode": cust.get("userCode") or cust["id"],
        "name": cust["name"],
        "email": cust["email"],
        "phone": cust.get("phone") or "",
        "avatarUrl": cust.get("avatarUrl") or "",
        "planId": cust["planId"],
        "status": cust["status"],
        "hasDedicatedKey": bool(cust.get("hasApiKey")),
        "monthlyCreditCap": int(cust.get("monthlyCreditCap") or 0),
        "creditsUsed": int(cust.get("creditsUsed") or 0),
        "expiresAt": cust.get("expiresAt"),
    }


def _encrypt_admin_session(email: str, role: str = "super_admin") -> str:
    now = int(time.time())
    payload = json.dumps(
        {"email": email, "role": role, "iat": now, "exp": now + ADMIN_SESSION_TTL_SEC},
        separators=(",", ":"),
    ).encode("utf-8")
    iv = os.urandom(12)
    aes = AESGCM(_session_key())
    ct_and_tag = aes.encrypt(iv, payload, b"hina_admin_sess:v3")
    ct, tag = ct_and_tag[:-16], ct_and_tag[-16:]
    return f"v3.{_b64u_enc(iv)}.{_b64u_enc(tag)}.{_b64u_enc(ct)}"


def _decrypt_admin_session(token: str) -> dict[str, Any] | None:
    if not token or not token.startswith("v3."):
        return None
    parts = token.split(".")
    if len(parts) != 4:
        return None
    try:
        iv = _b64u_dec(parts[1])
        tag = _b64u_dec(parts[2])
        ct = _b64u_dec(parts[3])
        if len(iv) != 12 or len(tag) != 16:
            return None
        aes = AESGCM(_session_key())
        raw = aes.decrypt(iv, ct + tag, b"hina_admin_sess:v3")
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or int(data.get("exp") or 0) <= int(time.time()):
            return None
        return data
    except Exception:
        return None


def _allowed_admin_emails() -> set[str]:
    raw = (os.getenv("ADMIN_ALLOWED_EMAILS") or "").strip()
    if not raw:
        return set()
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def _configured_admin_secrets() -> list[str]:
    vals = []
    for k in ("ADMIN_LOGIN_PASSWORD", "HINAA_ACCESS_TOKEN"):
        v = (os.getenv(k) or "").strip()
        if v:
            vals.append(v)
    return vals


def _extract_bearer(request: Request) -> str:
    auth_header = (request.headers.get("authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return (request.headers.get("x-hinaa-token") or "").strip()


def _require_admin(request: Request) -> str:
    # 1. Check AES-256-GCM encrypted HttpOnly cookie first.
    cookie_tok = (request.cookies.get(ADMIN_COOKIE_NAME) or "").strip()
    if cookie_tok:
        sess = _decrypt_admin_session(cookie_tok)
        if sess:
            return str(sess.get("email") or "admin")
        raise HTTPException(status_code=401, detail="Admin session expired or invalid.")

    # 2. Check Bearer token (either encrypted v3 session token or configured HINAA_ACCESS_TOKEN).
    bearer = _extract_bearer(request)
    if bearer:
        sess = _decrypt_admin_session(bearer)
        if sess:
            return str(sess.get("email") or "admin")
        expected = (os.getenv("HINAA_ACCESS_TOKEN") or "").strip()
        if expected and hmac.compare_digest(bearer, expected):
            return "admin-token"
        raise HTTPException(status_code=401, detail="Invalid admin credentials.")

    # 3. No credentials supplied -> ALWAYS fail closed (401)!
    raise HTTPException(status_code=401, detail="Admin authentication required.")


def _validate_and_save_image(raw_bytes: bytes, dest_dir: Path, *, min_side: int = 128, prefix: str = "img") -> tuple[str, int, int]:
    """Decode, validate dimensions, strip metadata/EXIF, and save cleanly under a UUID filename."""
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty image upload.")
    if len(raw_bytes) > MAX_PROOF_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds 4 MB limit.")
    try:
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = 25_000_000
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            if fmt not in {"PNG", "JPEG", "WEBP", "GIF"}:
                raise HTTPException(status_code=400, detail="Only PNG, JPEG, WebP, or GIF images are allowed.")
            img.load()
            w, h = img.size
            if w < min_side or h < min_side:
                raise HTTPException(status_code=400, detail=f"Image is too small ({w}x{h}). Minimum {min_side}x{min_side}px.")
            if w > 6000 or h > 6000:
                raise HTTPException(status_code=400, detail="Image dimensions exceed 6000px.")
            mode = "RGBA" if img.mode in {"RGBA", "LA", "P"} else "RGB"
            clean = img.convert(mode)
            if max(w, h) > 1600:
                clean.thumbnail((1600, 1600))
                w, h = clean.size
            dest_dir.mkdir(parents=True, exist_ok=True)
            filename = f"{prefix}-{uuid.uuid4().hex[:16]}.png"
            out_path = dest_dir / filename
            clean.save(out_path, format="PNG", optimize=True)
            return filename, w, h
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid or corrupted image file.") from exc


def _resolve_safe_child(base_dir: Path, filename: str) -> Path:
    clean = (filename or "").strip()
    if not clean or "/" in clean or "\\" in clean or ".." in clean or not _SAFE_FILENAME_RE.match(clean):
        raise HTTPException(status_code=400, detail="Invalid file path.")
    root = base_dir.resolve()
    target = (root / clean).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Path traversal blocked.") from exc
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found.")
    return target


# --- Pydantic Schemas ---
class AdminLoginIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    email: str = Field("", max_length=160)
    password: str = Field(..., min_length=1, max_length=512)


class CustomerCreateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(..., min_length=1, max_length=120)
    email: str = Field("", max_length=160)
    phone: str = Field("", max_length=40)
    planId: str = Field("pro", max_length=40)
    notes: str = Field("", max_length=1000)


class CustomerPatchIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    planId: str | None = None
    status: str | None = None
    allowedModels: list[str] | None = None
    monthlyCreditCap: int | None = Field(default=None, ge=0)
    bonusDays: int = Field(0, ge=0, le=3650)
    expiresAt: str | None = None
    notes: str | None = None


class AssignKeyIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    apiKey: str = Field(..., min_length=10, max_length=512)
    baseUrl: str = Field("", max_length=260)
    planId: str | None = None
    allowedModels: list[str] | None = None
    expiresDays: int = Field(30, ge=1, le=36500)


class OrderCreateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    customerId: str = Field(..., min_length=1, max_length=80)
    planId: str = Field(..., min_length=1, max_length=40)
    amountNpr: int | None = Field(default=None, ge=0)
    durationDays: int = Field(30, ge=1, le=36500)
    paymentMethod: str = Field("fonepay_bank", max_length=40)
    paymentRef: str = Field("", max_length=120)
    notes: str = Field("", max_length=500)


class OrderGrantIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    planId: str | None = None
    durationDays: int | None = Field(default=None, ge=1, le=36500)
    bonusDays: int = Field(0, ge=0, le=3650)
    bonusPerk: str = Field("", max_length=200)
    apiKey: str = Field("", max_length=512)
    baseUrl: str = Field("", max_length=260)
    allowedModels: list[str] | None = None
    notes: str = Field("", max_length=500)


class OrderDecisionIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    notes: str = Field("", max_length=500)


class UsageDeltaIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    credits: int = Field(..., ge=0, le=50_000_000)


class GoogleAuthIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    credential: str = Field(..., min_length=20, max_length=4096)


class DevCustomerLoginIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    email: str = Field(..., min_length=5, max_length=160)
    name: str = Field("", max_length=120)


class PublicOrderSubmitIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field("", max_length=120)
    googleEmail: str = Field("", max_length=160)
    phone: str = Field("", max_length=40)
    planId: str = Field(..., min_length=1, max_length=40)
    durationDays: int = Field(30, ge=1, le=36500)
    paymentRef: str = Field("", max_length=120)
    paymentMethod: str = Field("fonepay_bank", max_length=40)


class PlanPatchIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str | None = None
    badge: str | None = None
    priceNpr: int | None = Field(default=None, ge=0, le=10_000_000)
    compareAtNpr: int | None = Field(default=None, ge=0, le=10_000_000)
    monthlyCredits: int | None = Field(default=None, ge=0)
    dailyRefillCredits: int | None = Field(default=None, ge=0)
    maxDepth: str | None = None
    bestOfN: int | None = Field(default=None, ge=1, le=10)
    mp4ExportsPerMonth: int | None = Field(default=None, ge=0)
    webBuildsPerMonth: int | None = Field(default=None, ge=0)
    schedulerMaxJobs: int | None = Field(default=None, ge=0, le=10000)
    schedulerMinIntervalMin: int | None = Field(default=None, ge=1, le=10080)
    purchasable: bool | None = None
    modelTier: str | None = None
    allowanceHeadline: str | None = None
    limitsNote: str | None = None
    upstreamBudgetNpr: int | None = Field(default=None, ge=0)
    gatewayAndInfraNpr: int | None = Field(default=None, ge=0)
    defaultAllowedModels: list[str] | None = None
    features: list[str] | None = None


class PaymentQrPatchIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    label: str | None = None
    providerType: str | None = None
    payeeName: str | None = None
    accountNumber: str | None = None
    instructions: str | None = None
    qrImageUrl: str | None = None
    active: bool | None = None


class ScheduledJobCreateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    userId: str = Field(..., min_length=1, max_length=80)
    name: str = Field(..., min_length=1, max_length=120)
    agentType: str = Field("autonomous_task", max_length=60)
    intervalMinutes: int = Field(60, ge=1, le=10080)
    cronExpression: str = Field("", max_length=80)


class JobStatusIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: str = Field(..., min_length=1, max_length=40)


class KillSwitchIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    enabled: bool


# --- Admin Auth (AES-256-GCM HttpOnly Cookie) ---
@router.post("/api/v1/admin/login")
@router.post("/v1/admin/login")
async def admin_login(request: Request, response: Response, body: AdminLoginIn) -> dict[str, Any]:
    email = (body.email or "admin@hina.local").strip().lower()
    allowed_emails = _allowed_admin_emails()
    if allowed_emails and email not in allowed_emails:
        raise HTTPException(status_code=403, detail="This email is not authorized for Admin access.")

    secrets_list = _configured_admin_secrets()
    if secrets_list:
        matched = any(hmac.compare_digest(body.password.strip(), sec) for sec in secrets_list)
        if not matched:
            raise HTTPException(status_code=401, detail="Invalid admin password or access token.")
    elif not _is_loopback(request):
        raise HTTPException(status_code=401, detail="ADMIN_LOGIN_PASSWORD or HINAA_ACCESS_TOKEN must be configured.")

    token = _encrypt_admin_session(email=email, role="super_admin")
    response.set_cookie(
        key=ADMIN_COOKIE_NAME,
        value=token,
        max_age=ADMIN_SESSION_TTL_SEC,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    return {
        "ok": True,
        "email": email,
        "role": "super_admin",
        "expiresInSeconds": ADMIN_SESSION_TTL_SEC,
        "sessionToken": token,
        "env": "PRODUCTION" if _is_https_request(request) else "LOCAL DEV",
    }


@router.post("/api/v1/admin/logout")
@router.post("/v1/admin/logout")
async def admin_logout(response: Response) -> dict[str, Any]:
    response.delete_cookie(key=ADMIN_COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/api/v1/admin/me")
@router.get("/v1/admin/me")
async def admin_me(request: Request) -> dict[str, Any]:
    actor = _require_admin(request)
    return {
        "ok": True,
        "email": actor,
        "role": "super_admin",
        "dbConnected": True,
        "env": "PRODUCTION" if _is_https_request(request) else "LOCAL DEV",
        "authMode": "AES-256-GCM Cookie" if request.cookies.get(ADMIN_COOKIE_NAME) else "Bearer Token",
    }


# --- Public Checkout, 3 Payment QRs & Private Proof Upload ---
@router.get("/api/v1/payment-methods")
@router.get("/v1/payment-methods")
async def public_payment_methods() -> dict[str, Any]:
    """Return active Nepal payment QR methods (no secrets)."""
    return {
        "whatsappNumber": (os.getenv("ADMIN_WHATSAPP_NUMBER") or "9779702910130").strip(),
        "methods": get_admin_store().list_payment_qrs(active_only=True),
    }


@router.get("/api/v1/public-qr/{filename}")
@router.get("/v1/public-qr/{filename}")
async def serve_public_qr(filename: str) -> FileResponse:
    target = _resolve_safe_child(get_public_qr_dir(), filename)
    return FileResponse(
        path=target,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=300", "X-Content-Type-Options": "nosniff"},
    )


# --- Customer Google Sign-In & Personal Account Session ---
@router.get("/api/v1/auth/config")
@router.get("/v1/auth/config")
async def auth_config(request: Request) -> dict[str, Any]:
    cid = _google_client_id()
    is_prod = (os.getenv("HINAA_ENV") or "").lower() == "production"
    return {
        "googleClientId": cid,
        "googleEnabled": bool(cid),
        "localDevFallback": (not cid) and (not is_prod) and _is_loopback(request),
    }


@router.post("/api/v1/auth/google")
@router.post("/v1/auth/google")
async def customer_google_login(request: Request, response: Response, body: GoogleAuthIn) -> dict[str, Any]:
    """Verify Google Identity Services ID token, upsert permanent HNA-USR-... account, set encrypted cookie."""
    expected_aud = _google_client_id()
    if not expected_aud:
        raise HTTPException(
            status_code=503,
            detail="GOOGLE_CLIENT_ID is not configured on the server yet. Ask admin to set GOOGLE_CLIENT_ID in .env.local.",
        )
    import httpx

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            vr = await client.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": body.credential.strip()})
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Could not reach Google token verification service.") from exc
    if vr.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid or expired Google sign-in token.")
    claims = vr.json()
    aud = str(claims.get("aud") or "")
    iss = str(claims.get("iss") or "")
    verified = str(claims.get("email_verified") or "").lower() == "true"
    exp = int(claims.get("exp") or 0)
    if not hmac.compare_digest(aud, expected_aud):
        raise HTTPException(status_code=401, detail="Google token audience mismatch.")
    if iss not in {"https://accounts.google.com", "accounts.google.com"}:
        raise HTTPException(status_code=401, detail="Invalid Google token issuer.")
    if not verified or exp <= int(time.time()):
        raise HTTPException(status_code=401, detail="Google email must be verified and token unexpired.")

    email = str(claims.get("email") or "").strip().lower()
    sub = str(claims.get("sub") or "").strip()
    name = str(claims.get("name") or email.split("@")[0]).strip()
    picture = str(claims.get("picture") or "").strip()
    cust = get_admin_store().upsert_google_customer(
        google_sub=sub,
        email=email,
        name=name,
        avatar_url=picture,
    )
    tok = _encrypt_user_session(cust["id"], cust["email"], cust["userCode"])
    response.set_cookie(
        key=USER_COOKIE_NAME,
        value=tok,
        max_age=USER_SESSION_TTL_SEC,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    return {
        "ok": True,
        "user": _public_customer_view(cust),
        "userSessionToken": tok,
    }


@router.post("/api/v1/auth/dev-login")
@router.post("/v1/auth/dev-login")
async def customer_dev_login(request: Request, response: Response, body: DevCustomerLoginIn) -> dict[str, Any]:
    """Strictly loopback-only dev login when GOOGLE_CLIENT_ID is not yet configured (403 in prod)."""
    if _google_client_id() or (os.getenv("HINAA_ENV") or "").lower() == "production" or not _is_loopback(request):
        raise HTTPException(status_code=403, detail="Please use Google Sign-In.")
    email = body.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    name = (body.name or email.split("@")[0]).strip()
    cust = get_admin_store().upsert_google_customer(google_sub=f"dev-{email}", email=email, name=name)
    tok = _encrypt_user_session(cust["id"], cust["email"], cust["userCode"])
    response.set_cookie(
        key=USER_COOKIE_NAME,
        value=tok,
        max_age=USER_SESSION_TTL_SEC,
        httponly=True,
        samesite="lax",
        secure=False,
        path="/",
    )
    return {"ok": True, "user": _public_customer_view(cust), "userSessionToken": tok}


@router.get("/api/v1/auth/me")
@router.get("/v1/auth/me")
async def customer_me(request: Request) -> dict[str, Any]:
    cust = _require_customer(request)
    orders = get_admin_store().list_orders_for_customer(cust["id"], limit=50)
    return {
        "ok": True,
        "user": _public_customer_view(cust),
        "orders": orders,
    }


@router.post("/api/v1/auth/logout")
@router.post("/v1/auth/logout")
async def customer_logout(response: Response) -> dict[str, Any]:
    response.delete_cookie(key=USER_COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/api/v1/orders/mine")
@router.get("/v1/orders/mine")
async def customer_my_orders(request: Request) -> dict[str, Any]:
    cust = _require_customer(request)
    return {
        "user": _public_customer_view(cust),
        "orders": get_admin_store().list_orders_for_customer(cust["id"], limit=100),
    }


@router.post("/api/v1/orders/submit")
@router.post("/v1/orders/submit")
async def public_submit_order(request: Request, body: PublicOrderSubmitIn) -> dict[str, Any]:
    """Authenticated Google-account checkout: binds order directly to verified signed-in customer ID."""
    cust = _require_customer(request)
    store = get_admin_store()
    plan = store.get_plan(body.planId, include_private=False)
    if not plan or int(plan["priceNpr"]) <= 0 or not plan.get("purchasable", True):
        raise HTTPException(status_code=400, detail="Please choose a valid purchasable plan (Pro, Max, or Ultra).")
    if body.phone.strip():
        store.update_customer(cust["id"], notes=cust.get("notes") or "", actor="checkout")
        with store._lock, store._connect() as conn:
            conn.execute("UPDATE customers SET phone = ? WHERE id = ?", (body.phone.strip()[:40], cust["id"]))
            conn.commit()
    order = store.create_order(
        customer_id=cust["id"],
        plan_id=plan["id"],
        amount_npr=int(plan["priceNpr"]),
        duration_days=body.durationDays,
        payment_method=body.paymentMethod.strip() or "fonepay_bank",
        payment_ref=body.paymentRef.strip(),
        notes=f"Google account: {cust['email']} ({cust['userCode']})",
        actor="checkout",
    )
    return {
        "orderId": order["id"],
        "orderCode": order["orderCode"],
        "userCode": cust["userCode"],
        "googleEmail": cust["email"],
        "secureToken": order["secureToken"],
        "planId": plan["id"],
        "planName": plan["name"],
        "amountNpr": order["amountNpr"],
        "status": order["status"],
    }


@router.post("/api/v1/orders/proof")
@router.post("/v1/orders/proof")
async def public_upload_order_proof(
    request: Request,
    orderCode: str = Form(..., min_length=3, max_length=80),
    paymentRef: str = Form("", max_length=120),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """Upload payment screenshot to PRIVATE storage, bound strictly to the owning Google customer."""
    cust = _require_customer(request)
    store = get_admin_store()
    owned = store.list_orders_for_customer(cust["id"], limit=200)
    if not any(orderCode.strip().upper() in {str(o.get("orderCode") or "").upper(), str(o.get("id") or "").upper()} for o in owned):
        raise HTTPException(status_code=403, detail="You can only upload payment proof for your own orders.")
    raw = await file.read(MAX_PROOF_BYTES + 1)
    if len(raw) > MAX_PROOF_BYTES:
        raise HTTPException(status_code=413, detail="Proof screenshot exceeds 4 MB limit.")
    filename, w, h = _validate_and_save_image(raw, get_private_proofs_dir(), min_side=128, prefix="proof")
    updated = store.attach_order_proof(orderCode.strip(), filename, payment_ref=paymentRef.strip())
    if not updated:
        try:
            (get_private_proofs_dir() / filename).unlink(missing_ok=True)
        except Exception:
            pass
        raise HTTPException(status_code=404, detail="Order not found.")
    return {
        "ok": True,
        "orderId": updated["id"],
        "orderCode": updated["orderCode"],
        "status": updated["status"],
        "width": w,
        "height": h,
    }


@router.get("/api/v1/orders/track")
@router.get("/v1/orders/track")
async def public_track_order(
    orderCode: str = Query(..., min_length=3, max_length=80),
    contact: str = Query(..., min_length=5, max_length=160),
) -> dict[str, Any]:
    result = get_admin_store().track_order(orderCode, contact)
    if not result:
        raise HTTPException(status_code=404, detail="No order matched that Order ID and email/phone.")
    return {"order": result}


# --- Private Proof Viewer (Admin-Gated) ---
@router.get("/api/v1/admin/proof-view")
@router.get("/v1/admin/proof-view")
async def admin_proof_view(request: Request, path: str = Query(..., min_length=3, max_length=160)) -> FileResponse:
    _require_admin(request)
    target = _resolve_safe_child(get_private_proofs_dir(), path)
    return FileResponse(
        path=target,
        media_type="image/png",
        headers={"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff"},
    )


# --- Admin Overview ---
@router.get("/api/v1/admin/overview")
@router.get("/v1/admin/overview")
async def admin_overview(request: Request) -> dict[str, Any]:
    _require_admin(request)
    store = get_admin_store()
    return {
        "overview": store.get_overview(),
        "plans": store.list_plans(include_private=True),
        "paymentQrs": store.list_payment_qrs(active_only=False),
    }


# --- Admin Plans & Private Margin Math ---
@router.get("/api/v1/admin/plans")
@router.get("/v1/admin/plans")
async def admin_list_plans(request: Request) -> dict[str, Any]:
    _require_admin(request)
    return {"plans": get_admin_store().list_plans(include_private=True)}


@router.patch("/api/v1/admin/plans/{plan_id}")
@router.patch("/v1/admin/plans/{plan_id}")
async def admin_update_plan(request: Request, plan_id: str, body: PlanPatchIn) -> dict[str, Any]:
    actor = _require_admin(request)
    patch = body.model_dump(exclude_none=True)
    updated = get_admin_store().update_plan(plan_id, patch, actor=actor)
    if not updated:
        raise HTTPException(status_code=404, detail="Plan not found.")
    return {"plan": updated}


# --- Admin 3 Payment QRs Manager ---
@router.get("/api/v1/admin/payment-qrs")
@router.get("/v1/admin/payment-qrs")
async def admin_list_qrs(request: Request) -> dict[str, Any]:
    _require_admin(request)
    return {"paymentQrs": get_admin_store().list_payment_qrs(active_only=False)}


@router.put("/api/v1/admin/payment-qrs/{qr_id}")
@router.patch("/api/v1/admin/payment-qrs/{qr_id}")
@router.put("/v1/admin/payment-qrs/{qr_id}")
@router.patch("/v1/admin/payment-qrs/{qr_id}")
async def admin_upsert_qr(request: Request, qr_id: str, body: PaymentQrPatchIn) -> dict[str, Any]:
    actor = _require_admin(request)
    clean_id = re.sub(r"[^a-z0-9_-]", "", qr_id.lower())[:40]
    if not clean_id:
        raise HTTPException(status_code=400, detail="Invalid QR method id.")
    qr = get_admin_store().upsert_payment_qr(clean_id, body.model_dump(exclude_none=True), actor=actor)
    return {"paymentQr": qr}


@router.post("/api/v1/admin/payment-qr/upload")
@router.post("/v1/admin/payment-qr/upload")
async def admin_upload_qr_image(
    request: Request,
    qrId: str = Form("fonepay_bank", max_length=40),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    actor = _require_admin(request)
    raw = await file.read(MAX_QR_BYTES + 1)
    if len(raw) > MAX_QR_BYTES:
        raise HTTPException(status_code=413, detail="QR image exceeds 4 MB limit.")
    filename, w, h = _validate_and_save_image(raw, get_public_qr_dir(), min_side=128, prefix="qr")
    public_url = f"/api/v1/public-qr/{filename}"
    clean_id = re.sub(r"[^a-z0-9_-]", "", qrId.lower())[:40] or "fonepay_bank"
    qr = get_admin_store().upsert_payment_qr(clean_id, {"qrImageUrl": public_url, "active": True}, actor=actor)
    return {"ok": True, "url": public_url, "width": w, "height": h, "paymentQr": qr}


# --- Customers & Dedicated Encrypted Keys ---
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
            bonus_days=body.bonusDays,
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
async def admin_revoke_key(request: Request, cid: str, body: OrderDecisionIn = OrderDecisionIn()) -> dict[str, Any]:
    actor = _require_admin(request)
    cust = get_admin_store().revoke_api_key(cid, actor=actor, reason=body.notes)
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


# --- Orders & VIP 1-Click Approval ---
@router.get("/api/v1/admin/orders")
@router.get("/v1/admin/orders")
async def admin_list_orders(
    request: Request,
    status: str = Query("", max_length=40),
    planId: str = Query("", max_length=40),
    search: str = Query("", max_length=120),
    limit: int = Query(200, ge=1, le=500),
) -> dict[str, Any]:
    _require_admin(request)
    return {"orders": get_admin_store().list_orders(status=status, plan_id=planId, search=search, limit=limit)}


@router.post("/api/v1/admin/orders")
@router.post("/v1/admin/orders")
async def admin_create_order(request: Request, body: OrderCreateIn) -> dict[str, Any]:
    actor = _require_admin(request)
    try:
        order = get_admin_store().create_order(
            customer_id=body.customerId,
            plan_id=body.planId,
            amount_npr=body.amountNpr,
            duration_days=body.durationDays,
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


@router.post("/api/v1/admin/orders/{oid}/grant")
@router.post("/v1/admin/orders/{oid}/grant")
async def admin_grant_order(request: Request, oid: str, body: OrderGrantIn) -> dict[str, Any]:
    """VIP 1-click atomic approve + plan/duration/bonus days override + optional encrypted API key."""
    actor = _require_admin(request)
    try:
        order = get_admin_store().grant_order_access(
            oid,
            plan_id=body.planId,
            duration_days=body.durationDays,
            bonus_days=body.bonusDays,
            bonus_perk=body.bonusPerk,
            api_key=body.apiKey,
            base_url=body.baseUrl,
            allowed_models=body.allowedModels,
            notes=body.notes,
            actor=actor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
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


# --- AI Agent Scheduler Control Center ---
@router.get("/api/v1/admin/scheduler/jobs")
@router.get("/v1/admin/scheduler/jobs")
async def admin_scheduler_jobs(request: Request, status: str = Query("", max_length=40)) -> dict[str, Any]:
    _require_admin(request)
    store = get_admin_store()
    return {
        "killSwitch": store.get_scheduler_kill_switch(),
        "jobs": store.list_scheduled_jobs(status=status),
    }


@router.post("/api/v1/admin/scheduler/jobs")
@router.post("/v1/admin/scheduler/jobs")
async def admin_create_scheduler_job(request: Request, body: ScheduledJobCreateIn) -> dict[str, Any]:
    actor = _require_admin(request)
    job = get_admin_store().create_scheduled_job(
        user_id=body.userId,
        name=body.name,
        agent_type=body.agentType,
        interval_minutes=body.intervalMinutes,
        cron_expression=body.cronExpression,
        actor=actor,
    )
    return {"job": job}


@router.post("/api/v1/admin/scheduler/jobs/{jid}/status")
@router.post("/v1/admin/scheduler/jobs/{jid}/status")
async def admin_set_job_status(request: Request, jid: str, body: JobStatusIn) -> dict[str, Any]:
    actor = _require_admin(request)
    try:
        job = get_admin_store().set_job_status(jid, body.status.upper(), actor=actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not job:
        raise HTTPException(status_code=404, detail="Scheduled job not found.")
    return {"job": job}


@router.post("/api/v1/admin/scheduler/jobs/{jid}/run-now")
@router.post("/v1/admin/scheduler/jobs/{jid}/run-now")
async def admin_run_job_now(request: Request, jid: str) -> dict[str, Any]:
    actor = _require_admin(request)
    result = get_admin_store().run_scheduler_tick(worker_id=f"admin:{actor}", force_job_id=jid)
    return {"result": result}


@router.post("/api/v1/admin/scheduler/kill-switch")
@router.post("/v1/admin/scheduler/kill-switch")
async def admin_scheduler_kill_switch(request: Request, body: KillSwitchIn) -> dict[str, Any]:
    actor = _require_admin(request)
    enabled = get_admin_store().set_scheduler_kill_switch(body.enabled, actor=actor)
    return {"killSwitch": enabled}


@router.get("/api/v1/admin/scheduler/runs")
@router.get("/v1/admin/scheduler/runs")
async def admin_scheduler_runs(request: Request, limit: int = Query(80, ge=1, le=300)) -> dict[str, Any]:
    _require_admin(request)
    return {"runs": get_admin_store().list_job_runs(limit=limit)}


@router.post("/api/cron/scheduler-tick")
async def cron_scheduler_tick(request: Request) -> dict[str, Any]:
    """Fail-closed CRON_SECRET tick endpoint for external/VPS scheduler."""
    expected = (os.getenv("CRON_SECRET") or "").strip()
    if not expected:
        raise HTTPException(status_code=401, detail="CRON_SECRET is not configured.")
    token = _extract_bearer(request)
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Invalid cron secret.")
    return get_admin_store().run_scheduler_tick(worker_id="cron")


# --- Universal Skills API (Built-in + Internet Importer) ---
class SkillImportIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = Field("", max_length=500)
    name: str = Field("", max_length=100)
    content: str = Field("", max_length=200_000)
    tasks: list[str] = Field(default_factory=lambda: ["build", "motion", "game", "director"])


@router.get("/api/v1/skills")
@router.get("/v1/skills")
async def api_list_skills() -> dict[str, Any]:
    from ..skills_registry import list_builtin_skills

    items = list_builtin_skills()
    return {
        "count": len(items),
        "builtinCount": sum(1 for x in items if x.get("source") == "builtin"),
        "importedCount": sum(1 for x in items if x.get("source") == "imported"),
        "skills": items,
    }


@router.get("/api/v1/skills/content")
@router.get("/v1/skills/content")
async def api_get_skill_content(id: str = Query(..., min_length=1, max_length=200)) -> dict[str, Any]:
    from ..skills_registry import get_skill_content

    info = get_skill_content(id)
    if not info:
        raise HTTPException(status_code=404, detail="Skill not found.")
    return info


@router.post("/api/v1/skills/import")
@router.post("/v1/skills/import")
async def api_import_skill(request: Request, body: SkillImportIn) -> dict[str, Any]:
    """Import ANY skill from GitHub repo/blob URL, public raw URL, or pasted Markdown/JSON."""
    from ..skills_registry import fetch_skill_from_url, save_custom_skill

    # Allow loopback dev, signed-in customer, or admin session; fail closed on anonymous remote writes!
    if not _is_loopback(request):
        allowed = False
        try:
            _require_admin(request)
            allowed = True
        except HTTPException:
            pass
        if not allowed:
            _require_customer(request)

    name = body.name.strip()
    content = body.content.strip()
    source_url = body.url.strip()
    if source_url and not content:
        try:
            inferred_name, fetched_text, resolved_url = await fetch_skill_from_url(source_url)
            name = name or inferred_name
            content = fetched_text
            source_url = resolved_url
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not content:
        raise HTTPException(status_code=400, detail="Provide either a public skill/GitHub URL or paste skill instructions.")
    try:
        saved = save_custom_skill(name=name or "imported-skill", content=content, source_url=source_url, tasks=body.tasks)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "skill": saved}


@router.delete("/api/v1/skills/{slug}")
@router.delete("/v1/skills/{slug}")
async def api_delete_skill(request: Request, slug: str) -> dict[str, Any]:
    from ..skills_registry import delete_custom_skill

    if not _is_loopback(request):
        _require_admin(request)
    if not delete_custom_skill(slug):
        raise HTTPException(status_code=404, detail="Custom skill not found.")
    return {"ok": True}


# --- Immutable Audit Log ---
@router.get("/api/v1/admin/audit")
@router.get("/v1/admin/audit")
async def admin_audit_log(request: Request, limit: int = Query(120, ge=1, le=500)) -> dict[str, Any]:
    _require_admin(request)
    return {"audit": get_admin_store().list_audit(limit=limit)}
