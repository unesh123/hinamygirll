"""Durable server-side Director run store & checkpoint/resume router.

Persists active/completed/interrupted Agent Director runs atomically to disk
so browser refreshes and backend restarts never silently lose progress or
fabricate running state.
"""

from __future__ import annotations

import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from ..persistence.resource_auth import resolve_verified_owner

RunStatus = Literal["running", "paused", "interrupted", "completed", "failed", "cancelled"]
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_id(raw: str, prefix: str = "drun") -> str:
    cleaned = _SAFE_ID_RE.sub("-", (raw or "").strip()).strip("-")[:72]
    return cleaned or f"{prefix}-{uuid.uuid4().hex[:12]}"


def _default_runs_dir() -> Path:
    env_dir = (os.getenv("HINAA_DIRECTOR_RUNS_DIR") or "").strip()
    if env_dir:
        return Path(env_dir)
    return Path(__file__).resolve().parents[2] / "data" / "director_runs"


class DirectorRunStore:
    """Thread-safe atomic JSON-file store for durable Director runs."""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else _default_runs_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._boot_id = uuid.uuid4().hex[:12]
        self._recover_orphaned_runs()

    def _run_path(self, run_id: str) -> Path:
        safe = _safe_id(run_id)
        return self.root / f"{safe}.json"

    def _write_atomic(self, path: Path, payload: dict[str, Any]) -> None:
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def _read_file(self, path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def _recover_orphaned_runs(self) -> None:
        """Mark any run left `running` from a previous server process as `interrupted`."""
        with self._lock:
            for p in self.root.glob("*.json"):
                doc = self._read_file(p)
                if not doc:
                    continue
                if doc.get("status") == "running" and doc.get("bootId") != self._boot_id:
                    doc["status"] = "interrupted"
                    doc["resumable"] = True
                    doc["interruptedReason"] = "Backend restarted before this run finished."
                    doc["updatedAt"] = _utc_now()
                    self._write_atomic(p, doc)

    def _assert_owner(self, doc: dict[str, Any], tenant_id: str, user_id: str) -> None:
        if doc.get("tenantId") != tenant_id or doc.get("userId") != user_id:
            raise PermissionError("Access denied: director run belongs to another owner.")

    def create(
        self,
        *,
        tenant_id: str,
        user_id: str,
        goal: str,
        conversation_id: str | None = None,
        project_id: str | None = None,
        model: str | None = None,
        max_steps: int = 10,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        rid = _safe_id(run_id or f"drun-{uuid.uuid4().hex[:12]}")
        now = _utc_now()
        doc: dict[str, Any] = {
            "runId": rid,
            "tenantId": tenant_id,
            "userId": user_id,
            "conversationId": conversation_id or None,
            "projectId": project_id or "default",
            "goal": (goal or "")[:8000],
            "model": model or None,
            "status": "running",
            "resumable": False,
            "bootId": self._boot_id,
            "currentStep": 0,
            "maxSteps": max(1, min(500, int(max_steps or 10))),
            "plan": [],
            "steps": [],
            "log": [],
            "artifacts": [],
            "final": None,
            "error": None,
            "checkpointSeq": 1,
            "createdAt": now,
            "updatedAt": now,
        }
        with self._lock:
            self._write_atomic(self._run_path(rid), doc)
        return doc

    def get(self, run_id: str, *, tenant_id: str, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            doc = self._read_file(self._run_path(run_id))
            if doc is None:
                return None
            self._assert_owner(doc, tenant_id, user_id)
            return doc

    def list_runs(
        self,
        *,
        tenant_id: str,
        user_id: str,
        conversation_id: str | None = None,
        status: str | None = None,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        with self._lock:
            for p in self.root.glob("*.json"):
                doc = self._read_file(p)
                if not doc:
                    continue
                if doc.get("tenantId") != tenant_id or doc.get("userId") != user_id:
                    continue
                if conversation_id and doc.get("conversationId") != conversation_id:
                    continue
                if status and doc.get("status") != status:
                    continue
                rows.append(
                    {
                        "runId": doc.get("runId"),
                        "conversationId": doc.get("conversationId"),
                        "projectId": doc.get("projectId"),
                        "goal": str(doc.get("goal") or "")[:240],
                        "model": doc.get("model"),
                        "status": doc.get("status"),
                        "resumable": bool(doc.get("resumable")),
                        "currentStep": doc.get("currentStep", 0),
                        "maxSteps": doc.get("maxSteps", 10),
                        "artifactCount": len(doc.get("artifacts") or []),
                        "stepCount": len(doc.get("steps") or []),
                        "checkpointSeq": doc.get("checkpointSeq", 1),
                        "error": doc.get("error"),
                        "createdAt": doc.get("createdAt"),
                        "updatedAt": doc.get("updatedAt"),
                    }
                )
        rows.sort(key=lambda r: str(r.get("updatedAt") or ""), reverse=True)
        return rows[: max(1, min(100, int(limit or 30)))]

    def checkpoint(
        self,
        run_id: str,
        *,
        tenant_id: str,
        user_id: str,
        patch: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            path = self._run_path(run_id)
            doc = self._read_file(path)
            if doc is None:
                raise FileNotFoundError(f"Director run '{run_id}' not found.")
            self._assert_owner(doc, tenant_id, user_id)
            # Never silently resurrect a cancelled run via a stale checkpoint.
            if doc.get("status") == "cancelled" and patch.get("status") != "cancelled":
                return doc
            for key in ("plan", "steps", "log", "artifacts", "final", "error", "model"):
                if key in patch and patch[key] is not None:
                    doc[key] = patch[key]
            if "currentStep" in patch and patch["currentStep"] is not None:
                doc["currentStep"] = int(patch["currentStep"])
            if "status" in patch and patch["status"] in {"running", "paused", "interrupted", "completed", "failed", "cancelled"}:
                doc["status"] = patch["status"]
                doc["resumable"] = doc["status"] in {"paused", "interrupted"}
            doc["bootId"] = self._boot_id
            doc["checkpointSeq"] = int(doc.get("checkpointSeq") or 0) + 1
            doc["updatedAt"] = _utc_now()
            # Keep checkpoints bounded in size (HTML/media stay capped inside artifacts list).
            if isinstance(doc.get("log"), list) and len(doc["log"]) > 64:
                doc["log"] = doc["log"][-64:]
            self._write_atomic(path, doc)
            return doc

    def cancel(self, run_id: str, *, tenant_id: str, user_id: str) -> dict[str, Any]:
        with self._lock:
            path = self._run_path(run_id)
            doc = self._read_file(path)
            if doc is None:
                raise FileNotFoundError(f"Director run '{run_id}' not found.")
            self._assert_owner(doc, tenant_id, user_id)
            if doc.get("status") in {"completed", "failed", "cancelled"}:
                return doc
            doc["status"] = "cancelled"
            doc["resumable"] = False
            doc["checkpointSeq"] = int(doc.get("checkpointSeq") or 0) + 1
            doc["updatedAt"] = _utc_now()
            self._write_atomic(path, doc)
            return doc

    def resume(self, run_id: str, *, tenant_id: str, user_id: str) -> dict[str, Any]:
        with self._lock:
            path = self._run_path(run_id)
            doc = self._read_file(path)
            if doc is None:
                raise FileNotFoundError(f"Director run '{run_id}' not found.")
            self._assert_owner(doc, tenant_id, user_id)
            if doc.get("status") not in {"interrupted", "paused"}:
                raise ValueError(f"Director run '{run_id}' is '{doc.get('status')}' and cannot be resumed.")
            doc["status"] = "running"
            doc["resumable"] = False
            doc["bootId"] = self._boot_id
            doc["checkpointSeq"] = int(doc.get("checkpointSeq") or 0) + 1
            doc["updatedAt"] = _utc_now()
            self._write_atomic(path, doc)
            return doc


_DEFAULT_STORE: DirectorRunStore | None = None


def get_director_run_store() -> DirectorRunStore:
    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        _DEFAULT_STORE = DirectorRunStore()
    return _DEFAULT_STORE


class CreateDirectorRunIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    runId: str | None = None
    goal: str = Field(..., min_length=1, max_length=8000)
    conversationId: str | None = None
    projectId: str | None = None
    model: str | None = None
    maxSteps: int = Field(default=10, ge=1, le=500)


class CheckpointDirectorRunIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: RunStatus | None = None
    currentStep: int | None = None
    model: str | None = None
    plan: list[dict[str, Any]] | None = None
    steps: list[dict[str, Any]] | None = None
    log: list[str] | None = None
    artifacts: list[dict[str, Any]] | None = None
    final: str | None = None
    error: str | None = None


def create_director_runs_router(store: DirectorRunStore | None = None) -> APIRouter:
    router = APIRouter(tags=["Director Durable Runs"])

    def _store(request: Request) -> DirectorRunStore:
        if store is not None:
            return store
        return getattr(request.app.state, "director_run_store", None) or get_director_run_store()

    @router.post("/api/v1/director/runs")
    @router.post("/v1/director/runs")
    async def create_run(request: Request, body: CreateDirectorRunIn) -> dict[str, Any]:
        tenant_id, user_id = resolve_verified_owner(request)
        doc = _store(request).create(
            tenant_id=tenant_id,
            user_id=user_id,
            goal=body.goal,
            conversation_id=body.conversationId,
            project_id=body.projectId,
            model=body.model,
            max_steps=body.maxSteps,
            run_id=body.runId,
        )
        return {"status": "ok", "run": doc}

    @router.get("/api/v1/director/runs")
    @router.get("/v1/director/runs")
    async def list_runs(
        request: Request,
        conversationId: str | None = Query(None),
        status: str | None = Query(None),
        limit: int = Query(30, ge=1, le=100),
    ) -> dict[str, Any]:
        tenant_id, user_id = resolve_verified_owner(request)
        rows = _store(request).list_runs(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversationId,
            status=status,
            limit=limit,
        )
        return {"status": "ok", "runs": rows}

    @router.get("/api/v1/director/runs/{run_id}")
    @router.get("/v1/director/runs/{run_id}")
    async def get_run(request: Request, run_id: str) -> dict[str, Any]:
        tenant_id, user_id = resolve_verified_owner(request)
        try:
            doc = _store(request).get(run_id, tenant_id=tenant_id, user_id=user_id)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if doc is None:
            raise HTTPException(status_code=404, detail=f"Director run '{run_id}' not found.")
        return {"status": "ok", "run": doc}

    @router.patch("/api/v1/director/runs/{run_id}")
    @router.patch("/v1/director/runs/{run_id}")
    async def checkpoint_run(request: Request, run_id: str, body: CheckpointDirectorRunIn) -> dict[str, Any]:
        tenant_id, user_id = resolve_verified_owner(request)
        try:
            doc = _store(request).checkpoint(
                run_id,
                tenant_id=tenant_id,
                user_id=user_id,
                patch=body.model_dump(exclude_none=True),
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"status": "ok", "run": doc}

    @router.post("/api/v1/director/runs/{run_id}/cancel")
    @router.post("/v1/director/runs/{run_id}/cancel")
    async def cancel_run(request: Request, run_id: str) -> dict[str, Any]:
        tenant_id, user_id = resolve_verified_owner(request)
        try:
            doc = _store(request).cancel(run_id, tenant_id=tenant_id, user_id=user_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"status": "ok", "run": doc}

    @router.post("/api/v1/director/runs/{run_id}/resume")
    @router.post("/v1/director/runs/{run_id}/resume")
    async def resume_run(request: Request, run_id: str) -> dict[str, Any]:
        tenant_id, user_id = resolve_verified_owner(request)
        try:
            doc = _store(request).resume(run_id, tenant_id=tenant_id, user_id=user_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"status": "ok", "run": doc}

    return router


director_runs_router = create_director_runs_router()
