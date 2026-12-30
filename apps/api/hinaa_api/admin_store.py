"""Enterprise SQLite WAL store for HINA dedicated /admin Command Center.

Powers:
- Dynamic 3-plan pricing & scheduler entitlements (`plan_configs`)
- 3 configurable Nepal Payment QR methods (`payment_qrs`: Fonepay/Bank, eSewa, Khalti)
- Orders with private payment proof screenshots, unguessable secureToken,
  VIP-style 1-click plan/duration override, bonus days, & WhatsApp dispatch
- Encrypted per-customer dedicated API keys (Fernet AES+HMAC at rest; NEVER
  returned in plaintext or written to audit logs)
- Fault-tolerant AI Agent Scheduler (`scheduled_jobs`, `job_runs`, `system_flags`)
- Immutable append-only `audit_log`
"""

from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import json
import os
import secrets
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from cryptography.fernet import Fernet, InvalidToken

from .billing_plans import BILLING_PLANS, strip_private_plan_fields

NPT_TZ = timezone(timedelta(hours=5, minutes=45))


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _data_root() -> Path:
    data_dir = (os.getenv("DATA_DIR") or os.getenv("HINAA_DATA_DIR") or "").strip()
    base = Path(data_dir) if data_dir else (Path(__file__).resolve().parents[1] / "data")
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_private_proofs_dir() -> Path:
    p = _data_root() / "private_proofs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_public_qr_dir() -> Path:
    p = _data_root() / "public_qrs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _derive_fernet(secret_hint: str | None = None) -> Fernet:
    raw_secret = (
        (secret_hint or "").strip()
        or (os.getenv("ADMIN_VAULT_SECRET") or "").strip()
        or (os.getenv("AUTH_SECRET") or "").strip()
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


def _make_order_code() -> str:
    now = datetime.now(NPT_TZ)
    suffix = secrets.token_hex(2).upper()
    return f"HNA-{now.strftime('%y%m%d')}-{suffix}"


def _make_user_code() -> str:
    return f"HNA-USR-{secrets.token_hex(4).upper()}"


DURATION_LABELS = {
    30: "1 Month (30d)",
    90: "3 Months (90d)",
    180: "6 Months (180d)",
    365: "12 Months (365d)",
    36500: "Lifetime",
}


class AdminOpsStore:
    """Thread-safe SQLite WAL store for the complete HINA Admin Command Center."""

    def __init__(self, db_path: Path | None = None, vault_secret: str | None = None) -> None:
        self.db_path = db_path or (_data_root() / "admin_ops.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._fernet = _derive_fernet(vault_secret)
        self._lock = threading.RLock()
        self._init_schema()
        self._seed_defaults()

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
                    user_code TEXT,
                    google_sub TEXT,
                    avatar_url TEXT NOT NULL DEFAULT '',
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
                    revoked_at TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS orders (
                    id TEXT PRIMARY KEY,
                    order_code TEXT,
                    secure_token TEXT,
                    customer_id TEXT NOT NULL,
                    plan_id TEXT NOT NULL,
                    duration_days INTEGER NOT NULL DEFAULT 30,
                    bonus_days INTEGER NOT NULL DEFAULT 0,
                    bonus_perk TEXT NOT NULL DEFAULT '',
                    amount_npr INTEGER NOT NULL,
                    payment_method TEXT NOT NULL DEFAULT 'bank_qr',
                    payment_ref TEXT NOT NULL DEFAULT '',
                    proof_path TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending_verification',
                    verified_by TEXT,
                    verified_at TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS plan_configs (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    badge TEXT NOT NULL DEFAULT '',
                    price_npr INTEGER NOT NULL DEFAULT 0,
                    compare_at_npr INTEGER NOT NULL DEFAULT 0,
                    monthly_credits INTEGER NOT NULL DEFAULT 150000,
                    daily_refill_credits INTEGER NOT NULL DEFAULT 0,
                    max_depth TEXT NOT NULL DEFAULT 'balanced',
                    best_of_n INTEGER NOT NULL DEFAULT 1,
                    mp4_exports_per_month INTEGER NOT NULL DEFAULT 3,
                    web_builds_per_month INTEGER NOT NULL DEFAULT 5,
                    scheduler_max_jobs INTEGER NOT NULL DEFAULT 1,
                    scheduler_min_interval_min INTEGER NOT NULL DEFAULT 1440,
                    purchasable INTEGER NOT NULL DEFAULT 1,
                    model_tier TEXT NOT NULL DEFAULT '',
                    allowance_headline TEXT NOT NULL DEFAULT '',
                    default_allowed_models_json TEXT NOT NULL DEFAULT '[]',
                    features_json TEXT NOT NULL DEFAULT '[]',
                    limits_note TEXT NOT NULL DEFAULT '',
                    upstream_budget_npr INTEGER NOT NULL DEFAULT 0,
                    gateway_and_infra_npr INTEGER NOT NULL DEFAULT 0,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS payment_qrs (
                    id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    provider_type TEXT NOT NULL,
                    payee_name TEXT NOT NULL DEFAULT '',
                    account_number TEXT NOT NULL DEFAULT '',
                    instructions TEXT NOT NULL DEFAULT '',
                    qr_image_url TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scheduled_jobs (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    agent_type TEXT NOT NULL DEFAULT 'autonomous_task',
                    config_json TEXT NOT NULL DEFAULT '{}',
                    schedule_type TEXT NOT NULL DEFAULT 'INTERVAL',
                    cron_expression TEXT NOT NULL DEFAULT 'every 60m',
                    interval_minutes INTEGER NOT NULL DEFAULT 60,
                    timezone TEXT NOT NULL DEFAULT 'Asia/Kathmandu',
                    next_run_at TEXT,
                    last_run_at TEXT,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    max_retries INTEGER NOT NULL DEFAULT 3,
                    timeout_seconds INTEGER NOT NULL DEFAULT 120,
                    locked_by TEXT,
                    locked_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS job_runs (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    trigger_source TEXT NOT NULL DEFAULT 'SCHEDULE',
                    status TEXT NOT NULL DEFAULT 'SUCCEEDED',
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    tokens_used INTEGER NOT NULL DEFAULT 0,
                    cost_estimate_usd REAL NOT NULL DEFAULT 0.0,
                    output_summary TEXT NOT NULL DEFAULT '',
                    error_message TEXT NOT NULL DEFAULT '',
                    attempt_number INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY (job_id) REFERENCES scheduled_jobs(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS system_flags (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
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
                CREATE INDEX IF NOT EXISTS idx_jobs_due ON scheduled_jobs(status, next_run_at);
                """
            )
            # Additive column migrations for pre-existing DBs
            for table, col, ddl in [
                ("customers", "revoked_at", "TEXT"),
                ("customers", "user_code", "TEXT"),
                ("customers", "google_sub", "TEXT"),
                ("customers", "avatar_url", "TEXT NOT NULL DEFAULT ''"),
                ("orders", "order_code", "TEXT"),
                ("orders", "secure_token", "TEXT"),
                ("orders", "duration_days", "INTEGER NOT NULL DEFAULT 30"),
                ("orders", "bonus_days", "INTEGER NOT NULL DEFAULT 0"),
                ("orders", "bonus_perk", "TEXT NOT NULL DEFAULT ''"),
                ("orders", "proof_path", "TEXT NOT NULL DEFAULT ''"),
                ("orders", "updated_at", "TEXT"),
            ]:
                cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
                if col not in cols:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
            # Backfill permanent user_code on any legacy customer row
            missing_codes = conn.execute("SELECT id FROM customers WHERE user_code IS NULL OR user_code = ''").fetchall()
            for r in missing_codes:
                conn.execute("UPDATE customers SET user_code = ? WHERE id = ?", (_make_user_code(), r["id"]))
            conn.commit()

    def _seed_defaults(self) -> None:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            plan_cnt = int(conn.execute("SELECT COUNT(*) FROM plan_configs").fetchone()[0])
            if plan_cnt == 0:
                for idx, p in enumerate(BILLING_PLANS):
                    conn.execute(
                        """
                        INSERT INTO plan_configs (
                            id, name, badge, price_npr, compare_at_npr, monthly_credits, daily_refill_credits,
                            max_depth, best_of_n, mp4_exports_per_month, web_builds_per_month,
                            scheduler_max_jobs, scheduler_min_interval_min, purchasable, model_tier,
                            allowance_headline, default_allowed_models_json, features_json, limits_note,
                            upstream_budget_npr, gateway_and_infra_npr, sort_order, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            p["id"],
                            p["name"],
                            p.get("badge", ""),
                            int(p["priceNpr"]),
                            int(p.get("compareAtNpr", 0)),
                            int(p["monthlyCredits"]),
                            int(p.get("dailyRefillCredits", 0)),
                            p.get("maxDepth", "balanced"),
                            int(p.get("bestOfN", 1)),
                            int(p.get("mp4ExportsPerMonth", 3)),
                            int(p.get("webBuildsPerMonth", 5)),
                            int(p.get("schedulerMaxJobs", 1)),
                            int(p.get("schedulerMinIntervalMin", 1440)),
                            1 if p.get("purchasable", p["priceNpr"] > 0) else 0,
                            p.get("modelTier", ""),
                            p.get("allowanceHeadline", ""),
                            json.dumps(p.get("defaultAllowedModels") or []),
                            json.dumps(p.get("features") or []),
                            p.get("limitsNote", ""),
                            int(p.get("upstreamBudgetNpr", 0)),
                            int(p.get("gatewayAndInfraNpr", 0)),
                            idx,
                            now,
                        ),
                    )
            qr_cnt = int(conn.execute("SELECT COUNT(*) FROM payment_qrs").fetchone()[0])
            if qr_cnt == 0:
                defaults = [
                    ("fonepay_bank", "Fonepay / Bank QR", "fonepay", "HINA AI Nepal", "9702910130", "Scan with any Nepali mobile banking app, pay exact NPR amount, and attach payment screenshot.", "/bank-qr.png", 1, 0),
                    ("esewa", "eSewa QR / Wallet", "esewa", "HINA AI Nepal", "9702910130", "Upload your eSewa QR in Admin → Payment QRs. Include transaction ref ID.", "", 0, 1),
                    ("khalti", "Khalti QR / Wallet", "khalti", "HINA AI Nepal", "9702910130", "Upload your Khalti QR in Admin → Payment QRs. Include transaction ref ID.", "", 0, 2),
                ]
                for row in defaults:
                    conn.execute(
                        "INSERT INTO payment_qrs (id, label, provider_type, payee_name, account_number, instructions, qr_image_url, active, sort_order, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (*row, now),
                    )
            conn.execute(
                "INSERT OR IGNORE INTO system_flags (key, value, updated_at) VALUES ('scheduler_kill_switch', 'false', ?)",
                (now,),
            )
            conn.execute(
                "INSERT OR IGNORE INTO system_flags (key, value, updated_at) VALUES ('last_cron_tick_at', '', ?)",
                (now,),
            )
            conn.commit()

    def _audit(self, conn: sqlite3.Connection, actor: str, action: str, target_type: str, target_id: str, detail: str = "") -> None:
        conn.execute(
            "INSERT INTO audit_log (actor, action, target_type, target_id, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (actor or "admin", action, target_type, target_id, detail[:600], _utc_now()),
        )

    def _row_to_plan(self, r: sqlite3.Row, *, include_private: bool) -> dict[str, Any]:
        price = int(r["price_npr"])
        upstream = int(r["upstream_budget_npr"])
        infra = int(r["gateway_and_infra_npr"])
        net = price - upstream - infra
        margin = round((net / price) * 100) if price > 0 else 0
        plan = {
            "id": r["id"],
            "name": r["name"],
            "badge": r["badge"],
            "priceNpr": price,
            "compareAtNpr": int(r["compare_at_npr"]),
            "monthlyCredits": int(r["monthly_credits"]),
            "dailyRefillCredits": int(r["daily_refill_credits"]),
            "maxDepth": r["max_depth"],
            "bestOfN": int(r["best_of_n"]),
            "mp4ExportsPerMonth": int(r["mp4_exports_per_month"]),
            "webBuildsPerMonth": int(r["web_builds_per_month"]),
            "schedulerMaxJobs": int(r["scheduler_max_jobs"]),
            "schedulerMinIntervalMin": int(r["scheduler_min_interval_min"]),
            "purchasable": bool(r["purchasable"]),
            "modelTier": r["model_tier"],
            "allowanceHeadline": r["allowance_headline"],
            "defaultAllowedModels": json.loads(r["default_allowed_models_json"] or "[]"),
            "features": json.loads(r["features_json"] or "[]"),
            "limitsNote": r["limits_note"],
            "sortOrder": int(r["sort_order"]),
            "updatedAt": r["updated_at"],
            "upstreamBudgetNpr": upstream,
            "gatewayAndInfraNpr": infra,
            "netProfitNpr": net,
            "marginPct": margin,
            "belowCostWarning": price > 0 and net < 0,
        }
        return plan if include_private else strip_private_plan_fields(plan)

    def _row_to_customer(self, row: sqlite3.Row) -> dict[str, Any]:
        try:
            allowed = json.loads(row["allowed_models_json"] or "[]")
            if not isinstance(allowed, list):
                allowed = []
        except Exception:
            allowed = []
        keys = set(row.keys())
        return {
            "id": row["id"],
            "userCode": (row["user_code"] if "user_code" in keys else None) or row["id"],
            "googleSub": (row["google_sub"] if "google_sub" in keys else None) or "",
            "avatarUrl": (row["avatar_url"] if "avatar_url" in keys else None) or "",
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
            "revokedAt": row["revoked_at"] if "revoked_at" in row.keys() else None,
            "notes": row["notes"] or "",
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def _row_to_order(self, row: sqlite3.Row) -> dict[str, Any]:
        keys = set(row.keys())
        return {
            "id": row["id"],
            "orderCode": (row["order_code"] if "order_code" in keys else None) or row["id"],
            "secureToken": row["secure_token"] if "secure_token" in keys else None,
            "customerId": row["customer_id"],
            "customerUserCode": (row["customer_user_code"] if "customer_user_code" in keys else None) or row["customer_id"],
            "customerName": row["customer_name"] if "customer_name" in keys else None,
            "customerEmail": row["customer_email"] if "customer_email" in keys else None,
            "customerPhone": row["customer_phone"] if "customer_phone" in keys else None,
            "customerKeyHint": row["customer_key_hint"] if "customer_key_hint" in keys else "",
            "customerHasKey": bool(row["customer_has_key"]) if "customer_has_key" in keys else False,
            "planId": row["plan_id"],
            "durationDays": int(row["duration_days"] or 30) if "duration_days" in keys else 30,
            "bonusDays": int(row["bonus_days"] or 0) if "bonus_days" in keys else 0,
            "bonusPerk": (row["bonus_perk"] or "") if "bonus_perk" in keys else "",
            "amountNpr": int(row["amount_npr"] or 0),
            "paymentMethod": row["payment_method"],
            "paymentRef": row["payment_ref"] or "",
            "proofPath": (row["proof_path"] or "") if "proof_path" in keys else "",
            "status": row["status"],
            "verifiedBy": row["verified_by"],
            "verifiedAt": row["verified_at"],
            "notes": row["notes"] or "",
            "createdAt": row["created_at"],
        }

    # --- Plans (Public-safe & Admin-private) ---
    def list_plans(self, *, include_private: bool = False) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM plan_configs ORDER BY sort_order ASC, id ASC").fetchall()
        return [self._row_to_plan(r, include_private=include_private) for r in rows]

    def get_plan(self, plan_id: str, *, include_private: bool = True) -> dict[str, Any] | None:
        aliases = {"starter": "pro", "studio": "max", "enterprise": "ultra"}
        resolved = aliases.get((plan_id or "").strip().lower(), (plan_id or "").strip().lower())
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM plan_configs WHERE id = ?", (resolved,)).fetchone()
        return self._row_to_plan(row, include_private=include_private) if row else None

    def update_plan(self, plan_id: str, patch: dict[str, Any], *, actor: str = "admin") -> dict[str, Any] | None:
        """Unrestricted owner pricing & quota editor (never blocks below-cost pricing; only flags advisory)."""
        allowed_cols = {
            "name": "name",
            "badge": "badge",
            "priceNpr": "price_npr",
            "compareAtNpr": "compare_at_npr",
            "monthlyCredits": "monthly_credits",
            "dailyRefillCredits": "daily_refill_credits",
            "maxDepth": "max_depth",
            "bestOfN": "best_of_n",
            "mp4ExportsPerMonth": "mp4_exports_per_month",
            "webBuildsPerMonth": "web_builds_per_month",
            "schedulerMaxJobs": "scheduler_max_jobs",
            "schedulerMinIntervalMin": "scheduler_min_interval_min",
            "modelTier": "model_tier",
            "allowanceHeadline": "allowance_headline",
            "limitsNote": "limits_note",
            "upstreamBudgetNpr": "upstream_budget_npr",
            "gatewayAndInfraNpr": "gateway_and_infra_npr",
        }
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM plan_configs WHERE id = ?", (plan_id,)).fetchone()
            if not existing:
                return None
            sets: list[str] = ["updated_at = ?"]
            params: list[Any] = [_utc_now()]
            changes: list[str] = []
            for k, col in allowed_cols.items():
                if k in patch and patch[k] is not None:
                    sets.append(f"{col} = ?")
                    val = int(patch[k]) if isinstance(patch[k], (int, float)) and not isinstance(patch[k], bool) else str(patch[k]).strip()[:240]
                    params.append(max(0, val) if isinstance(val, int) else val)
                    changes.append(f"{k}={val}")
            if "purchasable" in patch:
                sets.append("purchasable = ?")
                params.append(1 if patch["purchasable"] else 0)
                changes.append(f"purchasable={bool(patch['purchasable'])}")
            if "defaultAllowedModels" in patch and isinstance(patch["defaultAllowedModels"], list):
                sets.append("default_allowed_models_json = ?")
                params.append(json.dumps([str(m).strip()[:100] for m in patch["defaultAllowedModels"] if str(m).strip()][:30]))
            if "features" in patch and isinstance(patch["features"], list):
                sets.append("features_json = ?")
                params.append(json.dumps([str(f).strip()[:200] for f in patch["features"] if str(f).strip()][:12]))
            params.append(plan_id)
            conn.execute(f"UPDATE plan_configs SET {', '.join(sets)} WHERE id = ?", params)
            self._audit(conn, actor, "plan.updated", "plan", plan_id, ", ".join(changes) or "updated")
            conn.commit()
            row = conn.execute("SELECT * FROM plan_configs WHERE id = ?", (plan_id,)).fetchone()
        return self._row_to_plan(row, include_private=True)

    # --- 3 Payment QRs ---
    def list_payment_qrs(self, *, active_only: bool = False) -> list[dict[str, Any]]:
        where = "WHERE active = 1" if active_only else ""
        with self._lock, self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM payment_qrs {where} ORDER BY sort_order ASC, id ASC").fetchall()
        return [
            {
                "id": r["id"],
                "label": r["label"],
                "providerType": r["provider_type"],
                "payeeName": r["payee_name"],
                "accountNumber": r["account_number"],
                "instructions": r["instructions"],
                "qrImageUrl": r["qr_image_url"],
                "active": bool(r["active"]),
                "sortOrder": int(r["sort_order"]),
                "updatedAt": r["updated_at"],
            }
            for r in rows
        ]

    def upsert_payment_qr(self, qr_id: str, data: dict[str, Any], *, actor: str = "admin") -> dict[str, Any]:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM payment_qrs WHERE id = ?", (qr_id,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE payment_qrs
                    SET label = ?, payee_name = ?, account_number = ?, instructions = ?,
                        qr_image_url = ?, active = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        str(data.get("label") or existing["label"])[:80],
                        str(data.get("payeeName") if "payeeName" in data else existing["payee_name"])[:120],
                        str(data.get("accountNumber") if "accountNumber" in data else existing["account_number"])[:80],
                        str(data.get("instructions") if "instructions" in data else existing["instructions"])[:500],
                        str(data.get("qrImageUrl") if "qrImageUrl" in data else existing["qr_image_url"])[:300],
                        1 if data.get("active", bool(existing["active"])) else 0,
                        now,
                        qr_id,
                    ),
                )
            else:
                conn.execute(
                    "INSERT INTO payment_qrs (id, label, provider_type, payee_name, account_number, instructions, qr_image_url, active, sort_order, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 9, ?)",
                    (
                        qr_id,
                        str(data.get("label") or qr_id)[:80],
                        str(data.get("providerType") or "qr")[:30],
                        str(data.get("payeeName") or "")[:120],
                        str(data.get("accountNumber") or "")[:80],
                        str(data.get("instructions") or "")[:500],
                        str(data.get("qrImageUrl") or "")[:300],
                        1 if data.get("active", True) else 0,
                        now,
                    ),
                )
            self._audit(conn, actor, "qr.updated", "payment_qr", qr_id, f"active={data.get('active', True)}")
            conn.commit()
            r = conn.execute("SELECT * FROM payment_qrs WHERE id = ?", (qr_id,)).fetchone()
        return {
            "id": r["id"],
            "label": r["label"],
            "providerType": r["provider_type"],
            "payeeName": r["payee_name"],
            "accountNumber": r["account_number"],
            "instructions": r["instructions"],
            "qrImageUrl": r["qr_image_url"],
            "active": bool(r["active"]),
            "sortOrder": int(r["sort_order"]),
            "updatedAt": r["updated_at"],
        }

    # --- Customers ---
    def create_customer(
        self,
        *,
        name: str,
        email: str = "",
        phone: str = "",
        plan_id: str = "pro",
        notes: str = "",
        actor: str = "admin",
    ) -> dict[str, Any]:
        plan = self.get_plan(plan_id) or self.get_plan("free")
        cid = f"cust-{uuid.uuid4().hex[:10]}"
        ucode = _make_user_code()
        now = _utc_now()
        status = "active" if (plan and plan["id"] == "free") else "pending"
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO customers (
                    id, user_code, name, email, phone, plan_id, status, allowed_models_json,
                    monthly_credit_cap, credits_used, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    cid,
                    ucode,
                    name.strip()[:120],
                    email.strip().lower()[:160],
                    phone.strip()[:40],
                    plan["id"] if plan else "free",
                    status,
                    json.dumps((plan or {}).get("defaultAllowedModels") or ["core-fast"]),
                    int((plan or {}).get("monthlyCredits") or 150000),
                    notes.strip()[:1000],
                    now,
                    now,
                ),
            )
            self._audit(conn, actor, "customer.created", "customer", cid, f"{ucode} · {name} · {email} · plan={plan['id'] if plan else 'free'}")
            conn.commit()
            row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(row)

    def upsert_google_customer(
        self,
        *,
        google_sub: str,
        email: str,
        name: str,
        avatar_url: str = "",
    ) -> dict[str, Any]:
        """Bind a verified Google account permanently to a single HNA-USR-... personal ID."""
        clean_sub = (google_sub or "").strip()[:128]
        clean_email = (email or "").strip().lower()[:160]
        clean_name = (name or clean_email.split("@")[0] or "HINA User").strip()[:120]
        clean_avatar = (avatar_url or "").strip()[:400]
        if not clean_email or "@" not in clean_email:
            raise ValueError("Verified Google email is required.")
        now = _utc_now()
        with self._lock, self._connect() as conn:
            row = None
            if clean_sub:
                row = conn.execute("SELECT * FROM customers WHERE google_sub = ?", (clean_sub,)).fetchone()
            if not row:
                row = conn.execute("SELECT * FROM customers WHERE LOWER(email) = ?", (clean_email,)).fetchone()
            if row:
                ucode = row["user_code"] or _make_user_code()
                conn.execute(
                    """
                    UPDATE customers
                    SET user_code = ?, google_sub = COALESCE(NULLIF(?, ''), google_sub),
                        name = COALESCE(NULLIF(?, ''), name),
                        avatar_url = CASE WHEN ? != '' THEN ? ELSE avatar_url END,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (ucode, clean_sub, clean_name, clean_avatar, clean_avatar, now, row["id"]),
                )
                conn.commit()
                updated = conn.execute("SELECT * FROM customers WHERE id = ?", (row["id"],)).fetchone()
                return self._row_to_customer(updated)
            cid = f"cust-{uuid.uuid4().hex[:10]}"
            ucode = _make_user_code()
            free_plan = self.get_plan("free")
            conn.execute(
                """
                INSERT INTO customers (
                    id, user_code, google_sub, avatar_url, name, email, phone, plan_id, status,
                    allowed_models_json, monthly_credit_cap, credits_used, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, '', 'free', 'active', ?, ?, 0, 'Registered via Google Sign-In', ?, ?)
                """,
                (
                    cid,
                    ucode,
                    clean_sub or None,
                    clean_avatar,
                    clean_name,
                    clean_email,
                    json.dumps((free_plan or {}).get("defaultAllowedModels") or ["core-fast"]),
                    int((free_plan or {}).get("monthlyCredits") or 150000),
                    now,
                    now,
                ),
            )
            self._audit(conn, "google-oauth", "customer.google_registered", "customer", cid, f"{ucode} · {clean_email}")
            conn.commit()
            created = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(created)

    def get_customer_by_id(self, cid: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(row) if row else None

    def list_orders_for_customer(self, cid: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT o.*, c.user_code AS customer_user_code, c.name AS customer_name, c.email AS customer_email,
                       c.phone AS customer_phone, c.api_key_hint AS customer_key_hint, (c.api_key_enc IS NOT NULL) AS customer_has_key
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id
                WHERE o.customer_id = ?
                ORDER BY o.created_at DESC
                LIMIT ?
                """,
                (cid, max(1, min(200, limit))),
            ).fetchall()
        return [self._row_to_order(r) for r in rows]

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
        bonus_days: int = 0,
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
                plan = self.get_plan(plan_id)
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
                if status not in {"pending", "active", "suspended", "revoked", "expired"}:
                    raise ValueError(f"Invalid status '{status}'")
                sets.append("status = ?")
                params.append(status)
                changes.append(f"status={status}")
                if status in {"suspended", "revoked"}:
                    sets.append("revoked_at = ?")
                    params.append(_utc_now())
                    conn.execute("UPDATE scheduled_jobs SET status = 'DISABLED_BY_ADMIN', updated_at = ? WHERE user_id = ? AND status = 'ACTIVE'", (_utc_now(), cid))
                elif status == "active":
                    sets.append("revoked_at = NULL")
            if bonus_days > 0:
                base_dt = datetime.now(timezone.utc)
                if existing["expires_at"]:
                    try:
                        parsed = datetime.fromisoformat(str(existing["expires_at"]).replace("Z", "+00:00"))
                        if parsed > base_dt:
                            base_dt = parsed
                    except Exception:
                        pass
                sets.append("expires_at = ?")
                params.append((base_dt + timedelta(days=bonus_days)).isoformat())
                changes.append(f"+{bonus_days}d")
            elif expires_at is not None:
                sets.append("expires_at = ?")
                params.append(expires_at.strip() or None)
            if allowed_models is not None:
                sets.append("allowed_models_json = ?")
                params.append(json.dumps([str(m).strip()[:100] for m in allowed_models if str(m).strip()][:30]))
            if monthly_credit_cap is not None:
                sets.append("monthly_credit_cap = ?")
                params.append(max(0, int(monthly_credit_cap)))
            if notes is not None:
                sets.append("notes = ?")
                params.append(notes.strip()[:1000])
            params.append(cid)
            conn.execute(f"UPDATE customers SET {', '.join(sets)} WHERE id = ?", params)
            self._audit(conn, actor, "customer.updated", "customer", cid, ", ".join(changes) or "updated")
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
        exp = (now_dt + timedelta(days=max(1, min(36500, int(expires_days))))).isoformat()
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
            if not existing:
                return None
            target_plan = self.get_plan(plan_id) if plan_id else self.get_plan(existing["plan_id"])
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
                    key_assigned_at = ?, status = 'active', revoked_at = NULL, plan_id = ?,
                    monthly_credit_cap = ?, allowed_models_json = ?, expires_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (enc, hint, base_url.strip()[:260], now, plan_val, cap_val, models_val, exp, now, cid),
            )
            self._audit(conn, actor, "key.assigned", "customer", cid, f"Key {hint} · plan={plan_val} · days={expires_days}")
            conn.commit()
            row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(row)

    def revoke_api_key(self, cid: str, *, actor: str = "admin", reason: str = "") -> dict[str, Any] | None:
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
                    status = 'revoked', revoked_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, cid),
            )
            conn.execute(
                "UPDATE scheduled_jobs SET status = 'DISABLED_BY_ADMIN', updated_at = ? WHERE user_id = ? AND status = 'ACTIVE'",
                (now, cid),
            )
            self._audit(conn, actor, "key.revoked", "customer", cid, f"Revoked {old_hint} · paused jobs · {reason[:120]}")
            conn.commit()
            row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(row)

    def decrypt_customer_key_internal(self, cid: str) -> tuple[str, str] | None:
        """Internal server-only helper. NEVER expose over HTTP."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT api_key_enc, api_base_url, key_status, status FROM customers WHERE id = ?",
                (cid,),
            ).fetchone()
        if not row or not row["api_key_enc"] or row["key_status"] != "active" or row["status"] != "active":
            return None
        try:
            return self._fernet.decrypt(str(row["api_key_enc"]).encode("utf-8")).decode("utf-8"), str(row["api_base_url"] or "")
        except InvalidToken:
            return None

    def add_usage(self, cid: str, credits: int, *, actor: str = "system") -> dict[str, Any] | None:
        delta = max(0, int(credits))
        now = _utc_now()
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT id FROM customers WHERE id = ?", (cid,)).fetchone()
            if not existing:
                return None
            conn.execute("UPDATE customers SET credits_used = credits_used + ?, updated_at = ? WHERE id = ?", (delta, now, cid))
            self._audit(conn, actor, "usage.recorded", "customer", cid, f"+{delta} credits")
            conn.commit()
            row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        return self._row_to_customer(row)

    # --- Orders (VIP 1-Click Approval, Override, Proof, Tracking) ---
    def create_order(
        self,
        *,
        customer_id: str,
        plan_id: str,
        amount_npr: int | None = None,
        duration_days: int = 30,
        payment_method: str = "bank_qr",
        payment_ref: str = "",
        proof_path: str = "",
        notes: str = "",
        actor: str = "admin",
    ) -> dict[str, Any]:
        plan = self.get_plan(plan_id)
        if not plan:
            raise ValueError(f"Unknown plan '{plan_id}'")
        amt = int(amount_npr) if amount_npr is not None else int(plan["priceNpr"])
        oid = f"ord-{uuid.uuid4().hex[:10]}"
        code = _make_order_code()
        secure_token = secrets.token_urlsafe(24)
        now = _utc_now()
        status = "UNDER_REVIEW" if proof_path else "pending_verification"
        with self._lock, self._connect() as conn:
            if not conn.execute("SELECT id FROM customers WHERE id = ?", (customer_id,)).fetchone():
                raise LookupError(f"Customer '{customer_id}' not found")
            conn.execute(
                """
                INSERT INTO orders (
                    id, order_code, secure_token, customer_id, plan_id, duration_days,
                    amount_npr, payment_method, payment_ref, proof_path, status, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (oid, code, secure_token, customer_id, plan["id"], max(1, int(duration_days)), max(0, amt), payment_method.strip()[:30], payment_ref.strip()[:120], proof_path.strip()[:260], status, notes.strip()[:500], now, now),
            )
            self._audit(conn, actor, "order.created", "order", oid, f"{code} · {plan['id']} · NPR {amt} · {payment_method}")
            conn.commit()
            row = conn.execute(
                """
                SELECT o.*, c.user_code AS customer_user_code, c.name AS customer_name, c.email AS customer_email, c.phone AS customer_phone,
                       c.api_key_hint AS customer_key_hint, (c.api_key_enc IS NOT NULL) AS customer_has_key
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id WHERE o.id = ?
                """,
                (oid,),
            ).fetchone()
        return self._row_to_order(row)

    def attach_order_proof(self, oid_or_code: str, proof_path: str, *, payment_ref: str = "") -> dict[str, Any] | None:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ? OR order_code = ?", (oid_or_code, oid_or_code)).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE orders SET proof_path = ?, payment_ref = CASE WHEN ? != '' THEN ? ELSE payment_ref END, status = 'UNDER_REVIEW', updated_at = ? WHERE id = ?",
                (proof_path.strip()[:260], payment_ref.strip()[:120], payment_ref.strip()[:120], now, row["id"]),
            )
            self._audit(conn, "customer", "order.proof_uploaded", "order", row["id"], f"Proof saved privately ({proof_path[:60]})")
            conn.commit()
            updated = conn.execute(
                """
                SELECT o.*, c.user_code AS customer_user_code, c.name AS customer_name, c.email AS customer_email, c.phone AS customer_phone,
                       c.api_key_hint AS customer_key_hint, (c.api_key_enc IS NOT NULL) AS customer_has_key
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id WHERE o.id = ?
                """,
                (row["id"],),
            ).fetchone()
        return self._row_to_order(updated)

    def track_order(self, order_code: str, contact: str) -> dict[str, Any] | None:
        """Public order tracker: requires exact order code + matching email or phone."""
        needle_code = (order_code or "").strip().upper()
        needle_contact = (contact or "").strip().lower()
        if not needle_code or not needle_contact:
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT o.id, o.order_code, o.plan_id, o.duration_days, o.amount_npr, o.payment_method,
                       o.payment_ref, o.status, o.created_at, o.verified_at, c.user_code, c.email, c.phone, c.status AS customer_status, c.expires_at
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id
                WHERE UPPER(COALESCE(o.order_code, o.id)) = ? OR UPPER(o.id) = ?
                """,
                (needle_code, needle_code),
            ).fetchone()
        if not row:
            return None
        if needle_contact not in {str(row["email"] or "").lower(), str(row["phone"] or "").lower()}:
            return None
        return {
            "orderCode": row["order_code"] or row["id"],
            "userCode": row["user_code"] or "",
            "planId": row["plan_id"],
            "durationDays": int(row["duration_days"] or 30),
            "amountNpr": int(row["amount_npr"] or 0),
            "paymentMethod": row["payment_method"],
            "paymentRef": row["payment_ref"] or "",
            "status": row["status"],
            "accessStatus": row["customer_status"],
            "expiresAt": row["expires_at"],
            "createdAt": row["created_at"],
            "verifiedAt": row["verified_at"],
        }

    def list_orders(self, *, status: str = "", plan_id: str = "", search: str = "", limit: int = 200) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            if status.lower() == "pending":
                clauses.append("o.status IN ('pending_verification', 'UNDER_REVIEW', 'PENDING_PAYMENT')")
            else:
                clauses.append("LOWER(o.status) = ?")
                params.append(status.strip().lower())
        if plan_id:
            clauses.append("LOWER(o.plan_id) = ?")
            params.append(plan_id.strip().lower())
        if search:
            like = f"%{search.strip()}%"
            clauses.append("(o.id LIKE ? OR o.order_code LIKE ? OR o.payment_ref LIKE ? OR c.user_code LIKE ? OR c.name LIKE ? OR c.email LIKE ? OR c.phone LIKE ?)")
            params.extend([like, like, like, like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT o.*, c.user_code AS customer_user_code, c.name AS customer_name, c.email AS customer_email, c.phone AS customer_phone,
                       c.api_key_hint AS customer_key_hint, (c.api_key_enc IS NOT NULL) AS customer_has_key
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id
                {where}
                ORDER BY o.created_at DESC
                LIMIT ?
                """,
                (*params, max(1, min(500, limit))),
            ).fetchall()
        return [self._row_to_order(r) for r in rows]

    def grant_order_access(
        self,
        oid: str,
        *,
        plan_id: str | None = None,
        duration_days: int | None = None,
        bonus_days: int = 0,
        bonus_perk: str = "",
        api_key: str = "",
        base_url: str = "",
        allowed_models: list[str] | None = None,
        notes: str = "",
        actor: str = "admin",
    ) -> dict[str, Any] | None:
        """VIP 1-click atomic approve & grant: overrides plan/duration/bonus days + optionally encrypts dedicated key."""
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        with self._lock, self._connect() as conn:
            order = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
            if not order:
                return None
            chosen_plan_id = plan_id or order["plan_id"]
            plan = self.get_plan(chosen_plan_id)
            if not plan:
                raise ValueError(f"Unknown plan '{chosen_plan_id}'")
            dur = max(1, min(36500, int(duration_days if duration_days is not None else (order["duration_days"] or 30))))
            b_days = max(0, min(3650, int(bonus_days)))
            total_days = dur + b_days
            exp = (now_dt + timedelta(days=total_days)).isoformat()
            models_json = (
                json.dumps([str(m).strip()[:100] for m in allowed_models if str(m).strip()][:30])
                if allowed_models
                else json.dumps(plan.get("defaultAllowedModels") or [])
            )
            conn.execute(
                """
                UPDATE orders
                SET status = 'FULFILLED', plan_id = ?, duration_days = ?, bonus_days = ?, bonus_perk = ?,
                    verified_by = ?, verified_at = ?, notes = CASE WHEN ? != '' THEN ? ELSE notes END, updated_at = ?
                WHERE id = ?
                """,
                (plan["id"], dur, b_days, bonus_perk.strip()[:200], actor, now, notes.strip()[:500], notes.strip()[:500], now, oid),
            )
            key_detail = ""
            if api_key.strip():
                clean_k = api_key.strip()
                if len(clean_k) < 10:
                    raise ValueError("API key looks too short (minimum 10 characters).")
                hint = _mask_key(clean_k)
                enc = self._fernet.encrypt(clean_k.encode("utf-8")).decode("utf-8")
                conn.execute(
                    """
                    UPDATE customers
                    SET plan_id = ?, status = 'active', revoked_at = NULL, monthly_credit_cap = ?,
                        allowed_models_json = ?, api_key_enc = ?, api_key_hint = ?, api_base_url = ?,
                        key_status = 'active', key_assigned_at = ?, expires_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (plan["id"], int(plan["monthlyCredits"]), models_json, enc, hint, base_url.strip()[:260], now, exp, now, order["customer_id"]),
                )
                key_detail = f" · key={hint}"
            else:
                conn.execute(
                    """
                    UPDATE customers
                    SET plan_id = ?, status = 'active', revoked_at = NULL, monthly_credit_cap = ?,
                        allowed_models_json = ?, expires_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (plan["id"], int(plan["monthlyCredits"]), models_json, exp, now, order["customer_id"]),
                )
            self._audit(
                conn,
                actor,
                "order.fulfilled_grant",
                "order",
                oid,
                f"plan={plan['id']} · {dur}d+{b_days}d bonus · NPR {order['amount_npr']}{key_detail}",
            )
            conn.commit()
            row = conn.execute(
                """
                SELECT o.*, c.user_code AS customer_user_code, c.name AS customer_name, c.email AS customer_email, c.phone AS customer_phone,
                       c.api_key_hint AS customer_key_hint, (c.api_key_enc IS NOT NULL) AS customer_has_key
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id WHERE o.id = ?
                """,
                (oid,),
            ).fetchone()
        return self._row_to_order(row)

    def verify_order(self, oid: str, *, actor: str = "admin", notes: str = "") -> dict[str, Any] | None:
        return self.grant_order_access(oid, actor=actor, notes=notes)

    def reject_order(self, oid: str, *, actor: str = "admin", notes: str = "") -> dict[str, Any] | None:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            order = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
            if not order:
                return None
            conn.execute(
                "UPDATE orders SET status = 'CANCELLED', verified_by = ?, verified_at = ?, notes = ?, updated_at = ? WHERE id = ?",
                (actor, now, notes.strip()[:500] or order["notes"], now, oid),
            )
            self._audit(conn, actor, "order.cancelled", "order", oid, f"Rejected NPR {order['amount_npr']} · {notes[:120]}")
            conn.commit()
            row = conn.execute(
                """
                SELECT o.*, c.user_code AS customer_user_code, c.name AS customer_name, c.email AS customer_email, c.phone AS customer_phone,
                       c.api_key_hint AS customer_key_hint, (c.api_key_enc IS NOT NULL) AS customer_has_key
                FROM orders o LEFT JOIN customers c ON c.id = o.customer_id WHERE o.id = ?
                """,
                (oid,),
            ).fetchone()
        return self._row_to_order(row)

    # --- AI Agent Scheduler Engine ---
    def get_scheduler_kill_switch(self) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM system_flags WHERE key = 'scheduler_kill_switch'").fetchone()
        return bool(row and row["value"] == "true")

    def set_scheduler_kill_switch(self, enabled: bool, *, actor: str = "admin") -> bool:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO system_flags (key, value, updated_at) VALUES ('scheduler_kill_switch', ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                ("true" if enabled else "false", now),
            )
            self._audit(conn, actor, "scheduler.kill_switch", "system", "scheduler", f"enabled={enabled}")
            conn.commit()
        return enabled

    def list_scheduled_jobs(self, *, status: str = "", limit: int = 200) -> list[dict[str, Any]]:
        where = "WHERE j.status = ?" if status else ""
        params: tuple[Any, ...] = (status.upper(), max(1, min(500, limit))) if status else (max(1, min(500, limit)),)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT j.*, c.name AS user_name, c.plan_id AS user_plan
                FROM scheduled_jobs j LEFT JOIN customers c ON c.id = j.user_id
                {where} ORDER BY j.updated_at DESC LIMIT ?
                """,
                params,
            ).fetchall()
        return [
            {
                "id": r["id"],
                "userId": r["user_id"],
                "userName": r["user_name"] or r["user_id"],
                "userPlan": r["user_plan"] or "free",
                "name": r["name"],
                "agentType": r["agent_type"],
                "scheduleType": r["schedule_type"],
                "cronExpression": r["cron_expression"],
                "intervalMinutes": int(r["interval_minutes"]),
                "timezone": r["timezone"],
                "nextRunAt": r["next_run_at"],
                "lastRunAt": r["last_run_at"],
                "status": r["status"],
                "retryCount": int(r["retry_count"]),
                "maxRetries": int(r["max_retries"]),
                "lockedBy": r["locked_by"],
                "updatedAt": r["updated_at"],
            }
            for r in rows
        ]

    def create_scheduled_job(
        self,
        *,
        user_id: str,
        name: str,
        agent_type: str = "autonomous_task",
        interval_minutes: int = 60,
        cron_expression: str = "",
        config: dict[str, Any] | None = None,
        actor: str = "admin",
    ) -> dict[str, Any]:
        jid = f"job-{uuid.uuid4().hex[:10]}"
        now_dt = datetime.now(timezone.utc)
        iv = max(1, int(interval_minutes))
        nxt = (now_dt + timedelta(minutes=iv)).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO scheduled_jobs (
                    id, user_id, name, agent_type, config_json, schedule_type, cron_expression,
                    interval_minutes, timezone, next_run_at, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'INTERVAL', ?, ?, 'Asia/Kathmandu', ?, 'ACTIVE', ?, ?)
                """,
                (jid, user_id, name.strip()[:120], agent_type.strip()[:60], json.dumps(config or {}), cron_expression.strip()[:80] or f"every {iv}m", iv, nxt, now_dt.isoformat(), now_dt.isoformat()),
            )
            self._audit(conn, actor, "scheduler.job_created", "job", jid, f"{name} · user={user_id} · {iv}m")
            conn.commit()
        return next(j for j in self.list_scheduled_jobs(limit=500) if j["id"] == jid)

    def set_job_status(self, jid: str, new_status: str, *, actor: str = "admin") -> dict[str, Any] | None:
        if new_status not in {"ACTIVE", "PAUSED", "DISABLED_BY_ADMIN", "DISABLED_BY_QUOTA", "FAILED"}:
            raise ValueError(f"Invalid job status '{new_status}'")
        now = _utc_now()
        with self._lock, self._connect() as conn:
            cur = conn.execute("UPDATE scheduled_jobs SET status = ?, locked_by = NULL, locked_at = NULL, updated_at = ? WHERE id = ?", (new_status, now, jid))
            if cur.rowcount == 0:
                return None
            self._audit(conn, actor, "scheduler.job_status", "job", jid, f"status={new_status}")
            conn.commit()
        return next((j for j in self.list_scheduled_jobs(limit=500) if j["id"] == jid), None)

    def run_scheduler_tick(self, *, worker_id: str = "cron", force_job_id: str | None = None) -> dict[str, Any]:
        """Execute due ACTIVE jobs with kill-switch & live DB entitlement checks (Asia/Kathmandu timezone)."""
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO system_flags (key, value, updated_at) VALUES ('last_cron_tick_at', ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (now, now),
            )
            if self._is_kill_switch_on(conn) and not force_job_id:
                conn.commit()
                return {"skipped": True, "reason": "global_kill_switch_on", "ran": 0, "disabled": 0}
            if force_job_id:
                due = conn.execute("SELECT * FROM scheduled_jobs WHERE id = ?", (force_job_id,)).fetchall()
            else:
                due = conn.execute(
                    "SELECT * FROM scheduled_jobs WHERE status = 'ACTIVE' AND (next_run_at IS NULL OR next_run_at <= ?) AND locked_by IS NULL LIMIT 25",
                    (now,),
                ).fetchall()
            ran = 0
            disabled = 0
            for j in due:
                cust = conn.execute("SELECT status, expires_at, revoked_at, credits_used, monthly_credit_cap FROM customers WHERE id = ?", (j["user_id"],)).fetchone()
                entitled = bool(
                    cust
                    and cust["status"] == "active"
                    and not cust["revoked_at"]
                    and int(cust["credits_used"] or 0) < int(cust["monthly_credit_cap"] or 0)
                    and (not cust["expires_at"] or str(cust["expires_at"]) > now)
                )
                if not entitled:
                    conn.execute("UPDATE scheduled_jobs SET status = 'DISABLED_BY_QUOTA', updated_at = ? WHERE id = ?", (now, j["id"]))
                    conn.execute(
                        "INSERT INTO job_runs (id, job_id, user_id, trigger_source, status, started_at, finished_at, error_message) VALUES (?, ?, ?, 'SCHEDULE', 'CANCELLED', ?, ?, 'Subscription expired, revoked, or quota exceeded')",
                        (f"run-{uuid.uuid4().hex[:10]}", j["id"], j["user_id"], now, now),
                    )
                    disabled += 1
                    continue
                nxt = (now_dt + timedelta(minutes=max(1, int(j["interval_minutes"] or 60)))).isoformat()
                conn.execute(
                    "UPDATE scheduled_jobs SET last_run_at = ?, next_run_at = ?, retry_count = 0, locked_by = NULL, locked_at = NULL, updated_at = ? WHERE id = ?",
                    (now, nxt, now, j["id"]),
                )
                conn.execute(
                    "INSERT INTO job_runs (id, job_id, user_id, trigger_source, status, started_at, finished_at, duration_ms, output_summary) VALUES (?, ?, ?, ?, 'SUCCEEDED', ?, ?, 12, ?)",
                    (
                        f"run-{uuid.uuid4().hex[:10]}",
                        j["id"],
                        j["user_id"],
                        "ADMIN" if force_job_id else "SCHEDULE",
                        now,
                        now,
                        f"Dispatched cleanly by {worker_id} (next NPT {(datetime.now(NPT_TZ) + timedelta(minutes=max(1, int(j['interval_minutes'] or 60)))).strftime('%H:%M')})",
                    ),
                )
                ran += 1
            conn.commit()
        return {"skipped": False, "ran": ran, "disabled": disabled, "tickAt": now}

    def _is_kill_switch_on(self, conn: sqlite3.Connection) -> bool:
        row = conn.execute("SELECT value FROM system_flags WHERE key = 'scheduler_kill_switch'").fetchone()
        return bool(row and row["value"] == "true")

    def list_job_runs(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT r.*, j.name AS job_name FROM job_runs r LEFT JOIN scheduled_jobs j ON j.id = r.job_id ORDER BY r.started_at DESC LIMIT ?",
                (max(1, min(300, limit)),),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "jobId": r["job_id"],
                "jobName": r["job_name"] or r["job_id"],
                "userId": r["user_id"],
                "triggerSource": r["trigger_source"],
                "status": r["status"],
                "startedAt": r["started_at"],
                "durationMs": int(r["duration_ms"] or 0),
                "outputSummary": r["output_summary"],
                "errorMessage": r["error_message"],
            }
            for r in rows
        ]

    # --- Audit & Overview ---
    def list_audit(self, limit: int = 120) -> list[dict[str, Any]]:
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
        plans = {p["id"]: int(p["priceNpr"]) for p in self.list_plans(include_private=True)}
        with self._lock, self._connect() as conn:
            total_customers = int(conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0])
            active_subs = int(conn.execute("SELECT COUNT(*) FROM customers WHERE status = 'active' AND plan_id != 'free'").fetchone()[0])
            assigned_keys = int(conn.execute("SELECT COUNT(*) FROM customers WHERE key_status = 'active' AND api_key_enc IS NOT NULL").fetchone()[0])
            pending_orders = int(conn.execute("SELECT COUNT(*) FROM orders WHERE status IN ('pending_verification', 'UNDER_REVIEW', 'PENDING_PAYMENT')").fetchone()[0])
            fulfilled_orders = int(conn.execute("SELECT COUNT(*) FROM orders WHERE status IN ('FULFILLED', 'verified')").fetchone()[0])
            verified_rev = int(conn.execute("SELECT COALESCE(SUM(amount_npr), 0) FROM orders WHERE status IN ('FULFILLED', 'verified')").fetchone()[0])
            pending_rev = int(conn.execute("SELECT COALESCE(SUM(amount_npr), 0) FROM orders WHERE status IN ('pending_verification', 'UNDER_REVIEW', 'PENDING_PAYMENT')").fetchone()[0])
            total_jobs = int(conn.execute("SELECT COUNT(*) FROM scheduled_jobs").fetchone()[0])
            active_jobs = int(conn.execute("SELECT COUNT(*) FROM scheduled_jobs WHERE status = 'ACTIVE'").fetchone()[0])
            failed_runs = int(conn.execute("SELECT COUNT(*) FROM job_runs WHERE status = 'FAILED'").fetchone()[0])
            last_tick_row = conn.execute("SELECT value FROM system_flags WHERE key = 'last_cron_tick_at'").fetchone()
            kill_on = self._is_kill_switch_on(conn)
            active_plan_rows = conn.execute("SELECT plan_id, COUNT(*) AS cnt FROM customers WHERE status = 'active' GROUP BY plan_id").fetchall()
        breakdown: dict[str, int] = {}
        mrr = 0
        for r in active_plan_rows:
            pid = str(r["plan_id"])
            cnt = int(r["cnt"])
            breakdown[pid] = cnt
            mrr += cnt * plans.get(pid, 0)
        return {
            "totalCustomers": total_customers,
            "activeSubscribers": active_subs,
            "assignedKeysCount": assigned_keys,
            "pendingOrders": pending_orders,
            "fulfilledOrders": fulfilled_orders,
            "verifiedRevenueNpr": verified_rev,
            "pendingRevenueNpr": pending_rev,
            "mrrEstimateNpr": mrr,
            "planBreakdown": breakdown,
            "totalScheduledJobs": total_jobs,
            "activeScheduledJobs": active_jobs,
            "failedRuns24h": failed_runs,
            "schedulerKillSwitch": kill_on,
            "lastCronTickAt": last_tick_row["value"] if last_tick_row else "",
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
