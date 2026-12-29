"""Durable per-owner Conversation, Message, Attachment & Artifact Association Store.

Provides reliable persistence for unified Chat & Studio Director sessions across
browser reloads, fresh browser sessions, and backend restarts (`/api/v1/conversations*`).
Enforces `resolve_verified_owner` on every operation.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from ..persistence.resource_auth import resolve_verified_owner
from ..runtime_paths import project_root

_SLUG_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _safe_slug(raw: str, fallback: str = "default") -> str:
    cleaned = _SLUG_RE.sub("_", (raw or "").strip()).strip("._")[:96]
    return cleaned or fallback


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConversationSyncPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = "Untitled session"
    projectId: Optional[str] = "default"
    pinned: bool = False
    temporary: bool = False
    private: bool = False
    messages: list[dict[str, Any]] = Field(default_factory=list)


class ConversationRenamePayload(BaseModel):
    title: str


class DurableConversationStore:
    """File-backed per-tenant/per-user conversation store."""

    def __init__(self, storage_root: Optional[str | Path] = None) -> None:
        if storage_root is not None:
            self.storage_root = Path(storage_root).resolve()
        else:
            env_dir = os.environ.get("HINAA_CONVERSATIONS_DIR")
            self.storage_root = (Path(env_dir) if env_dir else (project_root() / ".hina" / "conversations")).resolve()
        self.storage_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _user_dir(self, tenant_id: str, user_id: str) -> Path:
        p = (self.storage_root / _safe_slug(tenant_id, "default_tenant") / _safe_slug(user_id, "default_user")).resolve()
        if not p.is_relative_to(self.storage_root):
            raise PermissionError("Invalid conversation owner root.")
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _conv_path(self, tenant_id: str, user_id: str, conv_id: str) -> Path:
        udir = self._user_dir(tenant_id, user_id)
        p = (udir / f"{_safe_slug(conv_id, 'conv')}.json").resolve()
        if not p.is_relative_to(udir):
            raise PermissionError("Invalid conversation ID.")
        return p

    def upsert(
        self,
        *,
        tenant_id: str,
        user_id: str,
        conversation_id: str,
        payload: ConversationSyncPayload,
    ) -> dict[str, Any]:
        if payload.temporary:
            # Temporary conversations are never persisted to long-term disk storage.
            return {
                "id": conversation_id,
                "title": payload.title,
                "projectId": payload.projectId or "default",
                "temporary": True,
                "persisted": False,
                "message_count": len(payload.messages),
            }
        now = _utc_now()
        p = self._conv_path(tenant_id, user_id, conversation_id)
        with self._lock:
            existing = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
            resource_ids: list[str] = []
            for m in payload.messages:
                for att in m.get("attachments") or []:
                    if isinstance(att, dict):
                        rid = att.get("backendAssetId") or att.get("assetId")
                        if isinstance(rid, str) and rid and rid not in resource_ids:
                            resource_ids.append(rid)
            doc = {
                "id": conversation_id,
                "tenant_id": tenant_id,
                "owner_id": user_id,
                "title": (payload.title or existing.get("title") or "Untitled session").strip()[:160],
                "projectId": payload.projectId or existing.get("projectId") or "default",
                "pinned": bool(payload.pinned),
                "private": bool(payload.private),
                "resource_ids": resource_ids,
                "messages": payload.messages[-200:],
                "created_at": existing.get("created_at") or now,
                "updated_at": now,
                "updated_epoch_ms": int(time.time() * 1000),
            }
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
            os.replace(tmp, p)
            return doc

    def list_conversations(self, *, tenant_id: str, user_id: str, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        udir = self._user_dir(tenant_id, user_id)
        rows: list[dict[str, Any]] = []
        for f in udir.glob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                rows.append({
                    "id": d["id"],
                    "title": d.get("title", "Untitled session"),
                    "projectId": d.get("projectId", "default"),
                    "pinned": bool(d.get("pinned", False)),
                    "private": bool(d.get("private", False)),
                    "resource_ids": d.get("resource_ids", []),
                    "message_count": len(d.get("messages") or []),
                    "created_at": d.get("created_at"),
                    "updated_at": d.get("updated_at"),
                    "_sort": d.get("updated_epoch_ms", 0),
                })
            except Exception:
                continue
        rows.sort(key=lambda r: (r["pinned"], r["_sort"]), reverse=True)
        for r in rows:
            r.pop("_sort", None)
        return rows[offset : offset + limit]

    def get_messages(self, *, tenant_id: str, user_id: str, conversation_id: str, limit: int = 150, offset: int = 0) -> list[dict[str, Any]]:
        p = self._conv_path(tenant_id, user_id, conversation_id)
        if not p.is_file():
            return []
        d = json.loads(p.read_text(encoding="utf-8"))
        msgs = list(d.get("messages") or [])
        return msgs[offset : offset + limit]

    def get_conversation(self, *, tenant_id: str, user_id: str, conversation_id: str) -> Optional[dict[str, Any]]:
        p = self._conv_path(tenant_id, user_id, conversation_id)
        if not p.is_file():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def rename(self, *, tenant_id: str, user_id: str, conversation_id: str, title: str) -> dict[str, Any]:
        p = self._conv_path(tenant_id, user_id, conversation_id)
        if not p.is_file():
            raise FileNotFoundError(f"Conversation '{conversation_id}' not found.")
        with self._lock:
            d = json.loads(p.read_text(encoding="utf-8"))
            d["title"] = title.strip()[:160]
            d["updated_at"] = _utc_now()
            d["updated_epoch_ms"] = int(time.time() * 1000)
            p.write_text(json.dumps(d, indent=2), encoding="utf-8")
            return {"id": d["id"], "title": d["title"], "updated_at": d["updated_at"]}

    def delete(self, *, tenant_id: str, user_id: str, conversation_id: str) -> dict[str, Any]:
        p = self._conv_path(tenant_id, user_id, conversation_id)
        p.unlink(missing_ok=True)
        return {"deleted": True, "id": conversation_id}


_default_conv_store: Optional[DurableConversationStore] = None


def get_conversation_store() -> DurableConversationStore:
    global _default_conv_store
    if _default_conv_store is None:
        _default_conv_store = DurableConversationStore()
    return _default_conv_store


router = APIRouter(tags=["Durable Conversations"])
sync_only_router = APIRouter(tags=["Durable Conversations"])


def _store(request: Request) -> DurableConversationStore:
    return getattr(request.app.state, "conversation_store", None) or get_conversation_store()


@router.post("/v1/conversations/{conversation_id}/sync")
@router.post("/api/v1/conversations/{conversation_id}/sync")
@sync_only_router.post("/v1/conversations/{conversation_id}/sync")
@sync_only_router.post("/api/v1/conversations/{conversation_id}/sync")
async def sync_conversation_endpoint(
    conversation_id: str,
    request: Request,
    payload: ConversationSyncPayload,
) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    doc = _store(request).upsert(
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=conversation_id,
        payload=payload,
    )
    return {"status": "ok", "id": conversation_id, "resource_ids": doc.get("resource_ids", []), "persisted": doc.get("persisted", True)}


@router.get("/v1/conversations")
@router.get("/api/v1/conversations")
async def list_conversations_endpoint(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[dict[str, Any]]:
    tenant_id, user_id = resolve_verified_owner(request)
    items = _store(request).list_conversations(tenant_id=tenant_id, user_id=user_id, limit=limit, offset=offset)
    mem = getattr(request.app.state, "memory", None)
    if mem is not None and hasattr(mem, "list_conversations"):
        try:
            seen = {c["id"] for c in items}
            for row in mem.list_conversations(user_id, limit=limit, offset=offset):
                if row.get("id") and row["id"] not in seen:
                    items.append(row)
        except Exception:
            pass
    return items[:limit]


@router.get("/v1/conversations/{conversation_id}/messages")
@router.get("/api/v1/conversations/{conversation_id}/messages")
async def get_conversation_messages_endpoint(
    conversation_id: str,
    request: Request,
    limit: int = Query(150, ge=1, le=300),
    offset: int = Query(0, ge=0),
) -> list[dict[str, Any]]:
    tenant_id, user_id = resolve_verified_owner(request)
    msgs = _store(request).get_messages(
        tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id, limit=limit, offset=offset
    )
    if msgs:
        return msgs
    mem = getattr(request.app.state, "memory", None)
    if mem is not None and hasattr(mem, "get_conversation_messages"):
        try:
            return mem.get_conversation_messages(user_id, conversation_id, limit=limit, offset=offset)
        except Exception:
            return []
    return []


@router.patch("/v1/conversations/{conversation_id}")
@router.patch("/api/v1/conversations/{conversation_id}")
async def rename_conversation_endpoint(
    conversation_id: str,
    request: Request,
    payload: ConversationRenamePayload,
) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Conversation title cannot be empty.")
    try:
        return _store(request).rename(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id, title=title)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/v1/conversations/{conversation_id}")
@router.delete("/api/v1/conversations/{conversation_id}")
async def delete_conversation_endpoint(conversation_id: str, request: Request) -> dict[str, Any]:
    tenant_id, user_id = resolve_verified_owner(request)
    return _store(request).delete(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)
