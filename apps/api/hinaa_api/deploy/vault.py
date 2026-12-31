"""Encrypted per-user deployment credential vault & durable deploy receipt log.

Uses Fernet (AES-128-CBC + HMAC-SHA256) matching `admin_store.py`, isolated per
`(tenant_id, user_id)` inside SQLite WAL. Plaintext secrets are NEVER returned by
any API serializer, NEVER logged, and NEVER cross tenant/user boundaries.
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from cryptography.fernet import Fernet, InvalidToken

ALLOWED_SECRET_KEYS = frozenset({
    "VERCEL_TOKEN",
    "VERCEL_TEAM_ID",
    "GITHUB_TOKEN",
    "GITHUB_OWNER",
    "GITHUB_REPO",
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
    "SFTP_HOST",
    "SFTP_PORT",
    "SFTP_USER",
    "SFTP_PASSWORD",
    "SFTP_REMOTE_DIR",
    "SFTP_PROTOCOL",
})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _data_root() -> Path:
    raw = (os.getenv("DATA_DIR") or os.getenv("HINAA_DATA_DIR") or "").strip()
    base = Path(raw) if raw else (Path(__file__).resolve().parents[2] / "data")
    base.mkdir(parents=True, exist_ok=True)
    return base


def _derive_fernet(secret_hint: str | None = None) -> Fernet:
    raw_secret = (
        (secret_hint or "").strip()
        or (os.getenv("DEPLOY_VAULT_SECRET") or "").strip()
        or (os.getenv("ADMIN_VAULT_SECRET") or "").strip()
        or (os.getenv("AUTH_SECRET") or "").strip()
        or (os.getenv("HINAA_ACCESS_TOKEN") or "").strip()
        or "hina-local-dev-deploy-vault-key-change-in-prod"
    )
    digest = hashlib.sha256(raw_secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _mask(val: str) -> str:
    if not val:
        return ""
    if len(val) <= 6:
        return "•" * len(val)
    return f"{val[:3]}…{val[-3:]}"


class DeployVault:
    """Thread-safe SQLite WAL encrypted credential vault & deploy history."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = (db_path or (_data_root() / "deploy_vault.db")).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(str(self.db_path), timeout=15.0)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA foreign_keys=ON")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _init_schema(self) -> None:
        with self._lock, self._conn() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS deploy_credentials (
                    tenant_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    key_name TEXT NOT NULL,
                    encrypted_value TEXT NOT NULL,
                    masked_hint TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, user_id, key_name)
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS deploy_history (
                    deploy_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    target TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    url TEXT,
                    detail_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_deploy_history_owner ON deploy_history (tenant_id, user_id, created_at DESC)"
            )

    def set_secret(self, *, tenant_id: str, user_id: str, key_name: str, value: str) -> dict[str, Any]:
        kn = (key_name or "").strip().upper()
        if kn not in ALLOWED_SECRET_KEYS:
            raise ValueError(f"Unsupported deploy credential key: {key_name!r}")
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError(f"Credential value for {kn} cannot be empty.")
        token = _derive_fernet().encrypt(cleaned.encode("utf-8")).decode("utf-8")
        hint = _mask(cleaned) if kn not in {"SFTP_HOST", "SFTP_PORT", "SFTP_USER", "SFTP_REMOTE_DIR", "SFTP_PROTOCOL", "GITHUB_OWNER", "GITHUB_REPO", "VERCEL_TEAM_ID"} else cleaned[:48]
        now = _utc_now()
        with self._lock, self._conn() as con:
            con.execute(
                """
                INSERT INTO deploy_credentials (tenant_id, user_id, key_name, encrypted_value, masked_hint, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(tenant_id, user_id, key_name) DO UPDATE SET
                    encrypted_value = excluded.encrypted_value,
                    masked_hint = excluded.masked_hint,
                    updated_at = excluded.updated_at
                """,
                (tenant_id, user_id, kn, token, hint, now),
            )
        return {"key": kn, "configured": True, "hint": hint, "updatedAt": now}

    def delete_secret(self, *, tenant_id: str, user_id: str, key_name: str) -> bool:
        kn = (key_name or "").strip().upper()
        with self._lock, self._conn() as con:
            cur = con.execute(
                "DELETE FROM deploy_credentials WHERE tenant_id = ? AND user_id = ? AND key_name = ?",
                (tenant_id, user_id, kn),
            )
            return cur.rowcount > 0

    def get_secret(self, *, tenant_id: str, user_id: str, key_name: str, env_fallback: bool = True) -> str | None:
        kn = (key_name or "").strip().upper()
        with self._lock, self._conn() as con:
            row = con.execute(
                "SELECT encrypted_value FROM deploy_credentials WHERE tenant_id = ? AND user_id = ? AND key_name = ?",
                (tenant_id, user_id, kn),
            ).fetchone()
        if row is not None:
            try:
                return _derive_fernet().decrypt(str(row["encrypted_value"]).encode("utf-8")).decode("utf-8")
            except InvalidToken:
                return None
        if env_fallback:
            val = (os.getenv(kn) or "").strip()
            return val or None
        return None

    def list_status(self, *, tenant_id: str, user_id: str) -> list[dict[str, Any]]:
        with self._lock, self._conn() as con:
            rows = con.execute(
                "SELECT key_name, masked_hint, updated_at FROM deploy_credentials WHERE tenant_id = ? AND user_id = ?",
                (tenant_id, user_id),
            ).fetchall()
        by_key = {str(r["key_name"]): r for r in rows}
        out: list[dict[str, Any]] = []
        for kn in sorted(ALLOWED_SECRET_KEYS):
            r = by_key.get(kn)
            env_set = bool((os.getenv(kn) or "").strip())
            if r is not None:
                out.append({
                    "key": kn,
                    "configured": True,
                    "source": "user_vault",
                    "hint": str(r["masked_hint"]),
                    "updatedAt": str(r["updated_at"]),
                })
            elif env_set:
                out.append({
                    "key": kn,
                    "configured": True,
                    "source": "server_env",
                    "hint": "env configured",
                    "updatedAt": None,
                })
            else:
                out.append({
                    "key": kn,
                    "configured": False,
                    "source": None,
                    "hint": "",
                    "updatedAt": None,
                })
        return out

    def record_deploy(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        target: str,
        mode: str,
        status: str,
        url: str | None,
        detail: dict[str, Any],
    ) -> dict[str, Any]:
        deploy_id = f"dep-{uuid.uuid4().hex[:12]}"
        now = _utc_now()
        safe_detail = {k: v for k, v in detail.items() if "token" not in k.lower() and "password" not in k.lower() and "secret" not in k.lower()}
        with self._lock, self._conn() as con:
            con.execute(
                """
                INSERT INTO deploy_history (deploy_id, tenant_id, user_id, project_id, target, mode, status, url, detail_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (deploy_id, tenant_id, user_id, project_id, target, mode, status, url, json.dumps(safe_detail)[:16000], now),
            )
        return {
            "deployId": deploy_id,
            "projectId": project_id,
            "target": target,
            "mode": mode,
            "status": status,
            "url": url,
            "detail": safe_detail,
            "createdAt": now,
        }

    def list_history(self, *, tenant_id: str, user_id: str, limit: int = 30) -> list[dict[str, Any]]:
        lim = max(1, min(int(limit), 100))
        with self._lock, self._conn() as con:
            rows = con.execute(
                """
                SELECT deploy_id, project_id, target, mode, status, url, detail_json, created_at
                FROM deploy_history
                WHERE tenant_id = ? AND user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (tenant_id, user_id, lim),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                detail = json.loads(str(r["detail_json"]))
            except json.JSONDecodeError:
                detail = {}
            out.append({
                "deployId": str(r["deploy_id"]),
                "projectId": str(r["project_id"]),
                "target": str(r["target"]),
                "mode": str(r["mode"]),
                "status": str(r["status"]),
                "url": r["url"],
                "detail": detail,
                "createdAt": str(r["created_at"]),
            })
        return out


_VAULT_INSTANCE: DeployVault | None = None
_VAULT_LOCK = threading.Lock()


def get_deploy_vault() -> DeployVault:
    global _VAULT_INSTANCE
    with _VAULT_LOCK:
        if _VAULT_INSTANCE is None:
            _VAULT_INSTANCE = DeployVault()
        return _VAULT_INSTANCE
