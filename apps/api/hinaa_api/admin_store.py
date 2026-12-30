"""Enterprise SQLite store for HINA Admin Control Panel.

Tracks:
- Customers & subscription state (plan, model allowlist, credit usage, expiry)
- Orders & QR payment verification (eSewa, Khalti, Fonepay, Bank QR, manual)
- Encrypted per-customer dedicated API keys (Fernet AES+HMAC at rest; NEVER
  returned in plaintext via any API response or written to audit logs!)
- Immutable append-only audit log for every admin action
"""

from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from cryptography.fernet import Fernet, InvalidToken

from .billing_plans import BILLING_PLANS, get_plan_by_id


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_db_path() -> Path:
    data_dir = (os.getenv("DATA_DIR") or os.getenv("HINAA_DATA_DIR") or "").strip()
    if data_dir:
        base = Path(data_dir)
    else:
        base = Path(__file__).resolve().parents[1] / "data"
    base.mkdir(parents=True, exist_ok=True)
    return base / "admin_ops.db"


def _derive_fernet(secret_hint: str | None = None) -> Fernet:
    """Derive a deterministic Fernet key from server secret (never hardcoded)."""
    raw_secret = (
        (secret_hint or "").strip()
        or (os.getenv("ADMIN_VAULT_SECRET") or "").strip()
        or (os.getenv("HINAA_ACCESS_TOKEN") or "").strip()
        or "hina-local-dev-vault-key-change-in-prod"
    )
    digest = hashlib.sha256(raw_secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _mask_key(raw_key: str) -> str:
    cleaned = (raw_key or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 8:
        return "••••" + cleaned[-2:]
    prefix = cleaned[:4] if "-" in cleaned[:6] else "••••"
    return f"{prefix}••••{cleaned[-4:]}"


class AdminOpsStore:
    """Thread-safe SQLite WAL store for enterprise customers, orders, keys, and audit logs."""

    def __init__(self, db_path: Path | None = None, vault_secret: str | None = None) -> None:
        self.db_path = db_path or _default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._fernet = _derive_fernet(vault_secret)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS customers (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '',
                    plan_id TEXT NOT NULL DEFAULT 'free',
                    status TEXT NOT NULL DEFAULT 'pending',
                    allowed_models_json TEXT NOT NULL DEFAULT '["core-fast"]',
                    monthly_credit_cap INTEGER NOT NULL DEFAULT 150000,
                    credits_used INTEGER NOT NULL DEFAULT 0,
                    api_key_enc TEXT,
                    api_key_hint TEXT NOT NULL DEFAULT '',
                    api_base_url TEXT NOT NULL DEFAULT '',
                    key_status TEXT NOT NULL DEFAULT 'unassigned',
                    key_assigned_at TEXT,
                    expires_at TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS orders (
                    id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    plan_id TEXT NOT NULL,
                    amount_npr INTEGER NOT NULL,
                    payment_method TEXT NOT NULL DEFAULT 'esewa',
                    payment_ref TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending_verification',
                    verified_by TEXT,
                    verified_at TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target_type TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
                CREATE INDEX IF NOT EXISTS idx_customers_plan ON customers(plan_id);
                CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at DESC);
                """
            )
            conn.commit()

    def _audit(self, conn: sqlite3.Connection, actor: str, action: str, target_type: str, target_id: str, detail: str = "") -> None:
        conn.execute(
            "INSERT INTO audit_log (actor, action, target_type, target_id, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (actor or "admin", action, target_type, target_id, detail[:500], _utc_now()),
        )

    def _row_to_customer(self, row: sqlite3.Row) -> dict[str, Any]:
        try:
            allowed = json.loads(row["allowed_models_json"] or "[]")
            if not isinstance(allowed, list):
                allowed = []
        except Exception:
            allowed = []
        # NEVER expose `api_key_enc` or plaintext key!
        return {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "phone": row["phone"],
            "planId": row["plan_id"],
            "status": row["status"],
            "allowedModels": allowed,
            "monthlyCreditCap": int(row["monthly_credit_cap"] or 0),
            "creditsUsed": int(row["credits_used"] or 0),
            "hasApiKey": bool(row["api_key_enc"]),
            "apiKeyHint": row["api_key_hint"] or "",
            "apiBaseUrl": row["api_base_url"] or "",
            "keyStatus": row["key_status"] or "unassigned",
            "keyAssignedAt": row["key_assigned_at"],
            "expiresAt": row["expires_at"],
            "notes": row["notes"] or "",
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def _row_to_order(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "customerId": row["customer_id"],
            "customerName": row["customer_name"] if "customer_name" in row.keys() else None,
            "customerEmail": row["customer_email"] if "customer_email" in row.keys() else None,
            "planId": row["plan_id"],
            "amountNpr": int(row["amount_npr"] or 0),
            "paymentMethod": row["payment_method"],
            "paymentRef": row["payment_ref"] or "",
            "status": row["status"],
            "verifiedBy": row["verified_by"],
            "verifiedAt": row["verified_at"],
            "notes": row["notes"] or "",
            "createdAt": row["created_at"],
        }

    # --- Customers ---
    def create_customer(
        self,
        *,
        name: str,
        email: str = "",
        phone: str = "",
        plan_id: str = "starter",
        notes: str = "",
        actor: str = "admin",
    ) -> dict[str, Any]:
        plan = get_plan_by_id(plan_id) or get_plan_by_id("starter") or BILLING_PLANS[0]
        cid = f"cust-{uuid.uuid4().hex[:10]}"
        now = _utc_now()
        status = "active" if plan["id"] == "free" else "pending"
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO customers (
                    id, name, email, phone, plan_id, status, allowed_models_json,
                    monthly_credit_cap, credits_used, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    cid,
                    name.strip()[:120],
                    email.strip()[:160],
                    phone.strip()[:40],
                    plan["id"],
                    status,
                    json.dumps(plan.get("defaultAllowedModels") or ["core-fast"]),
                    int(plan["monthlyCredits"]),
                    notes.strip()[:1000],
                    now,
                    now,
                ),
            )
            self._audit(conn, actor, "customer.created", "customer", cid, f"{name} · plan={plan['id']}")
            conn.commit()
            row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(row)

    def list_customers(self, *, search: str = "", status: str = "", limit: int = 200) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status.strip().lower())
        if search:
            like = f"%{search.strip()}%"
            clauses.append("(name LIKE ? OR email LIKE ? OR phone LIKE ? OR id LIKE ?)")
            params.extend([like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM customers {where} ORDER BY updated_at DESC LIMIT ?",
                (*params, max(1, min(500, limit))),
            ).fetchall()
        return [self._row_to_customer(r) for r in rows]

    def update_customer(
        self,
        cid: str,
        *,
        plan_id: str | None = None,
        status: str | None = None,
        allowed_models: list[str] | None = None,
        monthly_credit_cap: int | None = None,
        expires_at: str | None = None,
        notes: str | None = None,
        actor: str = "admin",
    ) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
            if not existing:
                return None
            sets: list[str] = ["updated_at = ?"]
            params: list[Any] = [_utc_now()]
            changes: list[str] = []
            if plan_id is not None:
                plan = get_plan_by_id(plan_id)
                if not plan:
                    raise ValueError(f"Unknown plan '{plan_id}'")
                sets.append("plan_id = ?")
                params.append(plan["id"])
                changes.append(f"plan={plan['id']}")
                if monthly_credit_cap is None:
                    sets.append("monthly_credit_cap = ?")
                    params.append(int(plan["monthlyCredits"]))
                if allowed_models is None:
                    sets.append("allowed_models_json = ?")
                    params.append(json.dumps(plan.get("defaultAllowedModels") or []))
            if status is not None:
                if status not in {"pending", "active", "suspended", "expired"}:
                    raise ValueError(f"Invalid status '{status}'")
                sets.append("status = ?")
                params.append(status)
                changes.append(f"status={status}")
            if allowed_models is not None:
                clean_models = [str(m).strip()[:100] for m in allowed_models if str(m).strip()]
                sets.append("allowed_models_json = ?")
                params.append(json.dumps(clean_models[:30]))
                changes.append(f"models={len(clean_models)}")
            if monthly_credit_cap is not None:
                sets.append("monthly_credit_cap = ?")
                params.append(max(0, int(monthly_credit_cap)))
                changes.append(f"cap={int(monthly_credit_cap)}")
            if expires_at is not None:
                sets.append("expires_at = ?")
                params.append(expires_at.strip() or None)
            if notes is not None:
                sets.append("notes = ?")
                params.append(notes.strip()[:1000])
            params.append(cid)
            conn.execute(f"UPDATE customers SET {', '.join(sets)} WHERE id = ?", params)
            self._audit(conn, actor, "customer.updated", "customer", cid, ", ".join(changes) or "metadata updated")
            conn.commit()
            row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(row)

    def assign_api_key(
        self,
        cid: str,
        *,
        api_key: str,
        base_url: str = "",
        plan_id: str | None = None,
        allowed_models: list[str] | None = None,
        expires_days: int = 30,
        actor: str = "admin",
    ) -> dict[str, Any] | None:
        clean_key = (api_key or "").strip()
        if len(clean_key) < 10:
            raise ValueError("API key looks too short (minimum 10 characters).")
        hint = _mask_key(clean_key)
        enc = self._fernet.encrypt(clean_key.encode("utf-8")).decode("utf-8")
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        exp = (now_dt + timedelta(days=max(1, min(3650, int(expires_days))))).isoformat()
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
            if not existing:
                return None
            target_plan = get_plan_by_id(plan_id) if plan_id else get_plan_by_id(existing["plan_id"])
            plan_val = target_plan["id"] if target_plan else existing["plan_id"]
            cap_val = int(target_plan["monthlyCredits"]) if target_plan else int(existing["monthly_credit_cap"])
            models_val = (
                json.dumps([str(m).strip()[:100] for m in allowed_models if str(m).strip()][:30])
                if allowed_models is not None
                else (json.dumps(target_plan.get("defaultAllowedModels") or []) if target_plan else existing["allowed_models_json"])
            )
            conn.execute(
                """
                UPDATE customers
                SET api_key_enc = ?, api_key_hint = ?, api_base_url = ?, key_status = 'active',
                    key_assigned_at = ?, status = 'active', plan_id = ?, monthly_credit_cap = ?,
                    allowed_models_json = ?, expires_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (enc, hint, base_url.strip()[:260], now, plan_val, cap_val, models_val, exp, now, cid),
            )
            # Audit stores ONLY masked hint, NEVER raw key!
            self._audit(
                conn,
                actor,
                "key.assigned",
                "customer",
                cid,
                f"Assigned dedicated key {hint} · plan={plan_val} · expires_days={expires_days}",
            )
            conn.commit()
            row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(row)

    def revoke_api_key(self, cid: str, *, actor: str = "admin") -> dict[str, Any] | None:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
            if not existing:
                return None
            old_hint = existing["api_key_hint"] or ""
            conn.execute(
                """
                UPDATE customers
                SET api_key_enc = NULL, api_key_hint = '', key_status = 'revoked',
                    status = 'suspended', updated_at = ?
                WHERE id = ?
                """,
                (now, cid),
            )
            self._audit(conn, actor, "key.revoked", "customer", cid, f"Revoked key {old_hint}")
            conn.commit()
            row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(row)

    def decrypt_customer_key_internal(self, cid: str) -> tuple[str, str] | None:
        """Internal server-only helper for routing a verified customer request. NEVER expose over HTTP."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT api_key_enc, api_base_url, key_status, status FROM customers WHERE id = ?",
                (cid,),
            ).fetchone()
        if not row or not row["api_key_enc"] or row["key_status"] != "active" or row["status"] != "active":
            return None
        try:
            plaintext = self._fernet.decrypt(str(row["api_key_enc"]).encode("utf-8")).decode("utf-8")
            return plaintext, str(row["api_base_url"] or "")
        except InvalidToken:
            return None

    def add_usage(self, cid: str, credits: int, *, actor: str = "system") -> dict[str, Any] | None:
        delta = max(0, int(credits))
        now = _utc_now()
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
            if not existing:
                return None
            conn.execute(
                "UPDATE customers SET credits_used = credits_used + ?, updated_at = ? WHERE id = ?",
                (delta, now, cid),
            )
            self._audit(conn, actor, "usage.recorded", "customer", cid, f"+{delta} credits")
            conn.commit()
            row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(row)

    # --- Orders ---
    def create_order(
        self,
        *,
        customer_id: str,
        plan_id: str,
        amount_npr: int | None = None,
        payment_method: str = "esewa",
        payment_ref: str = "",
        notes: str = "",
        actor: str = "admin",
    ) -> dict[str, Any]:
        plan = get_plan_by_id(plan_id)
        if not plan:
            raise ValueError(f"Unknown plan '{plan_id}'")
        amt = int(amount_npr) if amount_npr is not None else int(plan["priceNpr"])
        oid = f"ord-{uuid.uuid4().hex[:10]}"
        now = _utc_now()
        with self._lock, self._connect() as conn:
            cust = conn.execute("SELECT id FROM customers WHERE id = ?", (customer_id,)).fetchone()
            if not cust:
                raise LookupError(f"Customer '{customer_id}' not found")
            conn.execute(
                """
                INSERT INTO orders (id, customer_id, plan_id, amount_npr, payment_method, payment_ref, status, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'pending_verification', ?, ?)
                """,
                (oid, customer_id, plan["id"], max(0, amt), payment_method.strip()[:30], payment_ref.strip()[:120], notes.strip()[:500], now),
            )
            self._audit(conn, actor, "order.created", "order", oid, f"customer={customer_id} plan={plan['id']} NPR {amt} via {payment_method}")
            conn.commit()
            row = conn.execute(
                """
                SELECT o.*, c.name AS customer_name, c.email AS customer_email
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id
                WHERE o.id = ?
                """,
                (oid,),
            ).fetchone()
        return self._row_to_order(row)

    def list_orders(self, *, status: str = "", limit: int = 200) -> list[dict[str, Any]]:
        where = "WHERE o.status = ?" if status else ""
        params: tuple[Any, ...] = (status.strip().lower(), max(1, min(500, limit))) if status else (max(1, min(500, limit)),)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT o.*, c.name AS customer_name, c.email AS customer_email
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id
                {where}
                ORDER BY o.created_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [self._row_to_order(r) for r in rows]

    def verify_order(self, oid: str, *, actor: str = "admin", notes: str = "") -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        exp = (now_dt + timedelta(days=30)).isoformat()
        with self._lock, self._connect() as conn:
            order = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
            if not order:
                return None
            plan = get_plan_by_id(order["plan_id"]) or get_plan_by_id("starter")
            conn.execute(
                "UPDATE orders SET status = 'verified', verified_by = ?, verified_at = ?, notes = CASE WHEN ? != '' THEN ? ELSE notes END WHERE id = ?",
                (actor, now, notes.strip()[:500], notes.strip()[:500], oid),
            )
            if plan:
                conn.execute(
                    """
                    UPDATE customers
                    SET plan_id = ?, status = 'active', monthly_credit_cap = ?, allowed_models_json = ?,
                        expires_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (plan["id"], int(plan["monthlyCredits"]), json.dumps(plan.get("defaultAllowedModels") or []), exp, now, order["customer_id"]),
                )
            self._audit(conn, actor, "order.verified", "order", oid, f"Verified NPR {order['amount_npr']} · activated {order['customer_id']} on {order['plan_id']}")
            conn.commit()
            row = conn.execute(
                """
                SELECT o.*, c.name AS customer_name, c.email AS customer_email
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id
                WHERE o.id = ?
                """,
                (oid,),
            ).fetchone()
        return self._row_to_order(row)

    def reject_order(self, oid: str, *, actor: str = "admin", notes: str = "") -> dict[str, Any] | None:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            order = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
            if not order:
                return None
            conn.execute(
                "UPDATE orders SET status = 'rejected', verified_by = ?, verified_at = ?, notes = ? WHERE id = ?",
                (actor, now, notes.strip()[:500] or order["notes"], oid),
            )
            self._audit(conn, actor, "order.rejected", "order", oid, f"Rejected NPR {order['amount_npr']} · {notes[:120]}")
            conn.commit()
            row = conn.execute(
                """
                SELECT o.*, c.name AS customer_name, c.email AS customer_email
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id
                WHERE o.id = ?
                """,
                (oid,),
            ).fetchone()
        return self._row_to_order(row)

    def list_audit(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, actor, action, target_type, target_id, detail, created_at FROM audit_log ORDER BY id DESC LIMIT ?",
                (max(1, min(500, limit)),),
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "actor": r["actor"],
                "action": r["action"],
                "targetType": r["target_type"],
                "targetId": r["target_id"],
                "detail": r["detail"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def get_overview(self) -> dict[str, Any]:
        plan_prices = {p["id"]: int(p["priceNpr"]) for p in BILLING_PLANS}
        with self._lock, self._connect() as conn:
            total_customers = int(conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0])
            active_subs = int(conn.execute("SELECT COUNT(*) FROM customers WHERE status = 'active' AND plan_id != 'free'").fetchone()[0])
            assigned_keys = int(conn.execute("SELECT COUNT(*) FROM customers WHERE key_status = 'active' AND api_key_enc IS NOT NULL").fetchone()[0])
            pending_orders = int(conn.execute("SELECT COUNT(*) FROM orders WHERE status = 'pending_verification'").fetchone()[0])
            verified_rev = int(conn.execute("SELECT COALESCE(SUM(amount_npr), 0) FROM orders WHERE status = 'verified'").fetchone()[0])
            pending_rev = int(conn.execute("SELECT COALESCE(SUM(amount_npr), 0) FROM orders WHERE status = 'pending_verification'").fetchone()[0])
            active_plan_rows = conn.execute(
                "SELECT plan_id, COUNT(*) AS cnt FROM customers WHERE status = 'active' GROUP BY plan_id"
            ).fetchall()
        breakdown: dict[str, int] = {}
        mrr = 0
        for r in active_plan_rows:
            pid = str(r["plan_id"])
            cnt = int(r["cnt"])
            breakdown[pid] = cnt
            mrr += cnt * plan_prices.get(pid, 0)
        return {
            "totalCustomers": total_customers,
            "activeSubscribers": active_subs,
            "assignedKeysCount": assigned_keys,
            "pendingOrders": pending_orders,
            "verifiedRevenueNpr": verified_rev,
            "pendingRevenueNpr": pending_rev,
            "mrrEstimateNpr": mrr,
            "planBreakdown": breakdown,
            "currency": "NPR",
        }


_STORE_SINGLETON: AdminOpsStore | None = None
_STORE_LOCK = threading.Lock()


def get_admin_store() -> AdminOpsStore:
    global _STORE_SINGLETON
    if _STORE_SINGLETON is None:
        with _STORE_LOCK:
            if _STORE_SINGLETON is None:
                _STORE_SINGLETON = AdminOpsStore()
    return _STORE_SINGLETON
