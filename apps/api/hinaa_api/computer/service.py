"""Persistent Personal Computer Workspace Service.

Separates persistent per-tenant/per-user workspace volumes on disk from
disposable Docker execution containers:
- Per-user persistent projects (`<root>/<tenant>/<user>/projects/<project_id>/files/`)
- Canonical path containment (`Path.is_relative_to`) and storage quota enforcement
- Manifest discovery (`pyproject.toml`, `requirements.txt`, `package.json`, `Dockerfile`)
- Resource Library two-way sync (import resource/ZIP -> project, publish project artifact -> Library)
- Sandboxed terminal execution (`DockerContainerAdapter` fail-closed when `require_high_security=True`)
- Live running process tracking + Stop / container kill cleanup + restart-durable `history.jsonl`
- Versioned workspace snapshots (`create`, `list`, `restore` with automatic `pre-restore-backup`)
- Full project ZIP export
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..resources import UniversalResourceLibrary, get_resource_library
from ..runtime_paths import project_root
from ..sandbox.docker_adapter import DockerContainerAdapter
from ..sandbox.isolation_base import IsolationBackendType, SandboxAdapter
from ..sandbox.limits import ResourceLimits
from ..sandbox.process_adapter import RestrictedProcessAdapter
from ..sandbox.runtime_discovery import RuntimeDiscovery

_SLUG_RE = re.compile(r"[^A-Za-z0-9_.-]+")
_MANIFEST_NAMES = {
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    "tsconfig.json",
    "cargo.toml",
    "go.mod",
    "dockerfile",
}
DEFAULT_PROJECT_QUOTA_BYTES = 100 * 1024 * 1024  # 100 MiB per project


def _safe_slug(raw: str, fallback: str = "default") -> str:
    cleaned = _SLUG_RE.sub("_", (raw or "").strip()).strip("._")[:80]
    return cleaned or fallback


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PersistentComputerService:
    """Manages persistent per-user project workspaces, snapshots, and disposable sandbox runs."""

    def __init__(self, storage_root: Optional[str | Path] = None) -> None:
        if storage_root is not None:
            self.storage_root = Path(storage_root).resolve()
        else:
            env_dir = os.environ.get("HINAA_COMPUTER_DIR")
            self.storage_root = (Path(env_dir) if env_dir else (project_root() / ".hina" / "computer")).resolve()
        self.storage_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._active_procs: dict[str, dict[str, Any]] = {}
        self._recover_interrupted_executions()

    def _recover_interrupted_executions(self) -> None:
        """Mark any leftover 'running' state files from an unexpected backend crash/restart as interrupted."""
        for running_marker in self.storage_root.rglob("active_exec_*.json"):
            try:
                rec = json.loads(running_marker.read_text(encoding="utf-8"))
                proj_dir = running_marker.parent
                rec["status"] = "interrupted_by_restart"
                rec["exit_code"] = -2
                rec["completed_at"] = _utc_now()
                with (proj_dir / "history.jsonl").open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec) + "\n")
                running_marker.unlink(missing_ok=True)
            except Exception:
                try:
                    running_marker.unlink(missing_ok=True)
                except OSError:
                    pass

    def _user_root(self, tenant_id: str, user_id: str) -> Path:
        t = _safe_slug(tenant_id, "default_tenant")
        u = _safe_slug(user_id, "default_user")
        p = (self.storage_root / t / u / "projects").resolve()
        if not p.is_relative_to(self.storage_root):
            raise PermissionError("Invalid tenant/user storage root.")
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _project_dir(self, tenant_id: str, user_id: str, project_id: str) -> Path:
        uroot = self._user_root(tenant_id, user_id)
        pid = _safe_slug(project_id, "default")
        p = (uroot / pid).resolve()
        if not p.is_relative_to(uroot):
            raise PermissionError("Invalid project identifier.")
        return p

    def _files_dir(self, tenant_id: str, user_id: str, project_id: str) -> Path:
        p = self._project_dir(tenant_id, user_id, project_id) / "files"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _snapshots_dir(self, tenant_id: str, user_id: str, project_id: str) -> Path:
        p = self._project_dir(tenant_id, user_id, project_id) / "snapshots"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _resolve_file(self, files_dir: Path, rel_path: str) -> Path:
        norm = (rel_path or "").replace("\\", "/").lstrip("/").strip()
        if not norm or ".." in Path(norm).parts or re.match(r"^[A-Za-z]:", norm):
            raise ValueError(f"Unsafe or empty workspace relative path: {rel_path!r}")
        target = (files_dir / norm).resolve()
        if not target.is_relative_to(files_dir.resolve()):
            raise ValueError("Path escapes persistent project workspace.")
        return target

    def _compute_usage(self, files_dir: Path) -> tuple[int, int]:
        total_bytes = 0
        count = 0
        if files_dir.exists():
            for f in files_dir.rglob("*"):
                if "__pycache__" in f.parts or f.suffix == ".pyc":
                    continue
                if f.is_file() and not f.is_symlink():
                    total_bytes += f.stat().st_size
                    count += 1
        return total_bytes, count

    def ensure_project(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        title: Optional[str] = None,
        conversation_id: Optional[str] = None,
        quota_bytes: int = DEFAULT_PROJECT_QUOTA_BYTES,
    ) -> dict[str, Any]:
        pdir = self._project_dir(tenant_id, user_id, project_id)
        fdir = self._files_dir(tenant_id, user_id, project_id)
        meta_path = pdir / "meta.json"
        now = _utc_now()
        with self._lock:
            if meta_path.is_file():
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            else:
                meta = {
                    "project_id": _safe_slug(project_id, "default"),
                    "title": (title or project_id or "Default Workspace").strip()[:120],
                    "tenant_id": tenant_id,
                    "owner_id": user_id,
                    "quota_bytes": quota_bytes,
                    "conversations": [],
                    "created_at": now,
                    "updated_at": now,
                }
            if title and title.strip():
                meta["title"] = title.strip()[:120]
            if conversation_id and conversation_id not in meta.get("conversations", []):
                meta.setdefault("conversations", []).append(conversation_id)
            meta["updated_at"] = now
            used_bytes, file_count = self._compute_usage(fdir)
            meta["storage_usage_bytes"] = used_bytes
            meta["file_count"] = file_count
            meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            return meta

    def list_projects(self, *, tenant_id: str, user_id: str) -> list[dict[str, Any]]:
        uroot = self._user_root(tenant_id, user_id)
        items: list[dict[str, Any]] = []
        for d in sorted(uroot.iterdir()):
            if not d.is_dir():
                continue
            meta_path = d / "meta.json"
            if meta_path.is_file():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    used, cnt = self._compute_usage(d / "files")
                    meta["storage_usage_bytes"] = used
                    meta["file_count"] = cnt
                    items.append(meta)
                except Exception:
                    continue
        if not items:
            items.append(self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id="default", title="Default Workspace"))
        items.sort(key=lambda m: m.get("updated_at", ""), reverse=True)
        return items

    def list_files(self, *, tenant_id: str, user_id: str, project_id: str) -> dict[str, Any]:
        meta = self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        fdir = self._files_dir(tenant_id, user_id, project_id)
        files: list[dict[str, Any]] = []
        manifests: list[dict[str, Any]] = []
        for p in sorted(fdir.rglob("*")):
            if p.is_symlink() or "__pycache__" in p.parts or p.suffix == ".pyc":
                continue
            rel = p.relative_to(fdir).as_posix()
            if p.is_dir():
                files.append({"path": rel, "type": "dir", "size_bytes": 0})
            elif p.is_file():
                st = p.stat()
                is_man = p.name.lower() in _MANIFEST_NAMES
                files.append({
                    "path": rel,
                    "type": "file",
                    "size_bytes": st.st_size,
                    "modified_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
                    "is_manifest": is_man,
                })
                if is_man and st.st_size <= 64_000:
                    manifests.append({
                        "path": rel,
                        "preview": p.read_text(encoding="utf-8", errors="replace")[:2000],
                    })
        used_bytes, file_count = self._compute_usage(fdir)
        return {
            "project": {**meta, "storage_usage_bytes": used_bytes, "file_count": file_count},
            "files": files,
            "manifests": manifests,
        }

    def write_file(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        rel_path: str,
        content: str | bytes,
        conversation_id: Optional[str] = None,
    ) -> dict[str, Any]:
        meta = self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id, conversation_id=conversation_id)
        fdir = self._files_dir(tenant_id, user_id, project_id)
        target = self._resolve_file(fdir, rel_path)
        raw = content.encode("utf-8") if isinstance(content, str) else content
        used_bytes, _ = self._compute_usage(fdir)
        old_size = target.stat().st_size if target.is_file() else 0
        quota = int(meta.get("quota_bytes") or DEFAULT_PROJECT_QUOTA_BYTES)
        if used_bytes - old_size + len(raw) > quota:
            raise ValueError(f"Workspace quota exceeded ({quota} bytes limit).")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id, conversation_id=conversation_id)
        return {
            "path": target.relative_to(fdir).as_posix(),
            "size_bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }

    def read_file(self, *, tenant_id: str, user_id: str, project_id: str, rel_path: str) -> dict[str, Any]:
        fdir = self._files_dir(tenant_id, user_id, project_id)
        target = self._resolve_file(fdir, rel_path)
        if not target.is_file():
            raise FileNotFoundError(f"File '{rel_path}' not found in project '{project_id}'.")
        raw = target.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        return {
            "path": target.relative_to(fdir).as_posix(),
            "size_bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "content": text,
        }

    def delete_path(self, *, tenant_id: str, user_id: str, project_id: str, rel_path: str) -> dict[str, Any]:
        fdir = self._files_dir(tenant_id, user_id, project_id)
        target = self._resolve_file(fdir, rel_path)
        if not target.exists():
            raise FileNotFoundError(f"Path '{rel_path}' not found.")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        return {"deleted": rel_path}

    def mkdir(self, *, tenant_id: str, user_id: str, project_id: str, rel_path: str) -> dict[str, Any]:
        fdir = self._files_dir(tenant_id, user_id, project_id)
        target = self._resolve_file(fdir, rel_path)
        target.mkdir(parents=True, exist_ok=True)
        return {"created_dir": target.relative_to(fdir).as_posix()}

    def export_zip(self, *, tenant_id: str, user_id: str, project_id: str) -> bytes:
        fdir = self._files_dir(tenant_id, user_id, project_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(fdir.rglob("*")):
                if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                    zf.write(p, arcname=p.relative_to(fdir).as_posix())
        return buf.getvalue()

    def import_from_library(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        resource_id: str,
        target_subdir: str = "",
        library: Optional[UniversalResourceLibrary] = None,
    ) -> dict[str, Any]:
        lib = library or get_resource_library()
        rec = lib.get(resource_id, tenant_id=tenant_id, user_id=user_id)
        blob = lib.read_blob_path(resource_id, tenant_id=tenant_id, user_id=user_id)
        fdir = self._files_dir(tenant_id, user_id, project_id)
        imported: list[str] = []
        prefix = target_subdir.strip().strip("/")
        if rec.extension == ".zip":
            with zipfile.ZipFile(blob, "r") as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    rel = f"{prefix}/{info.filename}".lstrip("/") if prefix else info.filename
                    saved = self.write_file(
                        tenant_id=tenant_id,
                        user_id=user_id,
                        project_id=project_id,
                        rel_path=rel,
                        content=zf.read(info),
                    )
                    imported.append(saved["path"])
        else:
            rel = f"{prefix}/{rec.original_filename}".lstrip("/") if prefix else rec.original_filename
            saved = self.write_file(
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                rel_path=rel,
                content=blob.read_bytes(),
            )
            imported.append(saved["path"])
        return {"resource_id": resource_id, "project_id": project_id, "imported_files": imported}

    def publish_to_library(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        rel_path: str,
        conversation_id: Optional[str] = None,
        library: Optional[UniversalResourceLibrary] = None,
    ) -> dict[str, Any]:
        lib = library or get_resource_library()
        fdir = self._files_dir(tenant_id, user_id, project_id)
        target = self._resolve_file(fdir, rel_path)
        if not target.is_file():
            raise FileNotFoundError(f"Workspace artifact '{rel_path}' not found.")
        rec = lib.ingest(
            data=target.read_bytes(),
            filename=target.name,
            tenant_id=tenant_id,
            user_id=user_id,
            workspace_id=project_id,
            project_id=project_id,
            conversation_id=conversation_id,
        )
        return rec.summary_dict()

    def create_snapshot(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        label: str = "",
    ) -> dict[str, Any]:
        self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        sdir = self._snapshots_dir(tenant_id, user_id, project_id)
        zip_bytes = self.export_zip(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        snap_id = f"snap-{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}"
        archive_path = sdir / f"{snap_id}.zip"
        archive_path.write_bytes(zip_bytes)
        used_bytes, file_count = self._compute_usage(self._files_dir(tenant_id, user_id, project_id))
        entry = {
            "snapshot_id": snap_id,
            "project_id": _safe_slug(project_id, "default"),
            "label": (label or "Workspace checkpoint").strip()[:120],
            "file_count": file_count,
            "workspace_bytes": used_bytes,
            "archive_bytes": len(zip_bytes),
            "sha256": hashlib.sha256(zip_bytes).hexdigest(),
            "created_at": _utc_now(),
        }
        index_path = sdir / "snapshots.json"
        with self._lock:
            snaps = json.loads(index_path.read_text(encoding="utf-8")) if index_path.is_file() else []
            snaps.append(entry)
            index_path.write_text(json.dumps(snaps, indent=2), encoding="utf-8")
        return entry

    def list_snapshots(self, *, tenant_id: str, user_id: str, project_id: str) -> list[dict[str, Any]]:
        sdir = self._snapshots_dir(tenant_id, user_id, project_id)
        index_path = sdir / "snapshots.json"
        if not index_path.is_file():
            return []
        snaps = json.loads(index_path.read_text(encoding="utf-8"))
        snaps.sort(key=lambda s: s.get("created_at", ""), reverse=True)
        return snaps

    def restore_snapshot(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        snapshot_id: str,
        create_backup: bool = True,
    ) -> dict[str, Any]:
        sdir = self._snapshots_dir(tenant_id, user_id, project_id)
        safe_snap = _safe_slug(snapshot_id, "")
        archive_path = (sdir / f"{safe_snap}.zip").resolve()
        if not archive_path.is_relative_to(sdir.resolve()) or not archive_path.is_file():
            raise FileNotFoundError(f"Snapshot '{snapshot_id}' not found.")
        backup = None
        if create_backup:
            backup = self.create_snapshot(
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                label=f"auto-backup-before-{safe_snap}",
            )
        fdir = self._files_dir(tenant_id, user_id, project_id)
        with self._lock:
            for child in list(fdir.iterdir()):
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink(missing_ok=True)
            restored_files: list[str] = []
            with zipfile.ZipFile(archive_path, "r") as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    target = self._resolve_file(fdir, info.filename)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(zf.read(info))
                    restored_files.append(target.relative_to(fdir).as_posix())
        self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        return {
            "restored_snapshot_id": safe_snap,
            "restored_file_count": len(restored_files),
            "restored_files": restored_files,
            "backup_snapshot": backup,
        }

    def _select_sandbox(
        self,
        files_dir: Path,
        *,
        require_high_security: bool = True,
        docker_image: str = "python:3.11-slim",
    ) -> tuple[SandboxAdapter, IsolationBackendType]:
        report = RuntimeDiscovery.get_health_report()
        docker_ready = (
            IsolationBackendType.DOCKER_CONTAINER in report.available_backends
            and RuntimeDiscovery.probe_docker_image(docker_image)
        )
        if docker_ready:
            return DockerContainerAdapter(workspace_root=files_dir, image=docker_image), IsolationBackendType.DOCKER_CONTAINER
        if require_high_security:
            raise PermissionError(
                f"High-security container isolation required, but Docker daemon or local image '{docker_image}' "
                "is unavailable. Refusing silent host-process fallback."
            )
        if IsolationBackendType.RESTRICTED_HOST_PROCESS in report.available_backends:
            return RestrictedProcessAdapter(workspace_root=files_dir), IsolationBackendType.RESTRICTED_HOST_PROCESS
        raise PermissionError("No sandbox backend available.")

    async def execute_command(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: list[str],
        cwd_rel: str = ".",
        require_high_security: bool = True,
        docker_image: str = "python:3.11-slim",
        timeout_seconds: int = 30,
    ) -> dict[str, Any]:
        if not command or not all(isinstance(x, str) and x.strip() for x in command):
            raise ValueError("Command must be a non-empty list of argument strings.")
        self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        pdir = self._project_dir(tenant_id, user_id, project_id)
        fdir = self._files_dir(tenant_id, user_id, project_id)
        cwd_path = fdir if cwd_rel in {"", "."} else self._resolve_file(fdir, cwd_rel)
        sandbox, backend_type = self._select_sandbox(
            fdir, require_high_security=require_high_security, docker_image=docker_image
        )
        exec_id = f"exec-{uuid.uuid4().hex[:10]}"
        started_at = _utc_now()
        marker = pdir / f"active_{exec_id}.json"
        proc_entry = {
            "exec_id": exec_id,
            "tenant_id": tenant_id,
            "user_id": user_id,
            "project_id": _safe_slug(project_id, "default"),
            "command": command,
            "cwd": cwd_rel,
            "backend_type": backend_type.value,
            "status": "running",
            "started_at": started_at,
        }
        marker.write_text(json.dumps(proc_entry), encoding="utf-8")
        limits = ResourceLimits(timeout_seconds=max(2, min(int(timeout_seconds), 300)), allow_network=False)

        task = asyncio.create_task(
            sandbox.run_command(command, cwd=cwd_path, env={"PYTHONDONTWRITEBYTECODE": "1"}, limits=limits)
        )
        with self._lock:
            self._active_procs[exec_id] = {**proc_entry, "task": task, "sandbox": sandbox}

        cancelled = False
        try:
            res = await task
        except asyncio.CancelledError:
            cancelled = True
            if isinstance(sandbox, DockerContainerAdapter):
                for cid in list(sandbox.active_container_ids):
                    subprocess.run(["docker", "kill", cid], capture_output=True, check=False)
            res = None
        finally:
            with self._lock:
                self._active_procs.pop(exec_id, None)
            marker.unlink(missing_ok=True)

        completed_at = _utc_now()
        receipt = {
            "exec_id": exec_id,
            "project_id": _safe_slug(project_id, "default"),
            "command": command,
            "cwd": cwd_rel,
            "backend_type": res.backend_type.value if res is not None else backend_type.value,
            "status": "cancelled" if cancelled else ("timed_out" if (res and res.timed_out) else ("ok" if (res and res.exit_code == 0) else "failed")),
            "exit_code": -9 if cancelled else (res.exit_code if res is not None else -1),
            "stdout": (res.stdout[:24_000] if res is not None else ""),
            "stderr": ("Execution stopped by user." if cancelled else (res.stderr[:24_000] if res is not None else "")),
            "duration_ms": res.duration_ms if res is not None else 0.0,
            "timed_out": bool(res.timed_out) if res is not None else False,
            "security_violations": list(res.security_violations) if res is not None else [],
            "started_at": started_at,
            "completed_at": completed_at,
        }
        with (pdir / "history.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(receipt) + "\n")
        self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        return receipt

    def list_processes(self, *, tenant_id: str, user_id: str, project_id: Optional[str] = None) -> list[dict[str, Any]]:
        with self._lock:
            items = []
            for info in self._active_procs.values():
                if info["tenant_id"] != tenant_id or info["user_id"] != user_id:
                    continue
                if project_id and info["project_id"] != _safe_slug(project_id, "default"):
                    continue
                sb = info.get("sandbox")
                cids = list(sb.active_container_ids) if isinstance(sb, DockerContainerAdapter) else []
                items.append({
                    k: v for k, v in info.items() if k not in {"task", "sandbox", "tenant_id", "user_id"}
                } | {"active_containers": cids})
            return items

    def stop_process(self, *, tenant_id: str, user_id: str, exec_id: str) -> dict[str, Any]:
        with self._lock:
            info = self._active_procs.get(exec_id)
        if not info:
            raise FileNotFoundError(f"Active execution '{exec_id}' not found.")
        if info["tenant_id"] != tenant_id or info["user_id"] != user_id:
            raise PermissionError("Not authorized to stop another user's execution.")
        sb = info.get("sandbox")
        killed_containers: list[str] = []
        if isinstance(sb, DockerContainerAdapter):
            for cid in list(sb.active_container_ids):
                subprocess.run(["docker", "kill", cid], capture_output=True, check=False)
                killed_containers.append(cid)
        task = info.get("task")
        if task and not task.done():
            task.cancel()
        return {"stopped": exec_id, "killed_containers": killed_containers}

    def list_history(self, *, tenant_id: str, user_id: str, project_id: str, limit: int = 50) -> list[dict[str, Any]]:
        pdir = self._project_dir(tenant_id, user_id, project_id)
        hfile = pdir / "history.jsonl"
        if not hfile.is_file():
            return []
        rows: list[dict[str, Any]] = []
        for line in hfile.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
        return list(reversed(rows[-limit:]))


_default_computer: Optional[PersistentComputerService] = None


def get_computer_service() -> PersistentComputerService:
    global _default_computer
    if _default_computer is None:
        _default_computer = PersistentComputerService()
    return _default_computer
