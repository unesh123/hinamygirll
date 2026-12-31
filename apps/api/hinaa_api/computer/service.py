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

from ..resources import InsufficientStorageError, UniversalResourceLibrary, get_resource_library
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
        disk = shutil.disk_usage(self.storage_root)
        if disk.free - len(raw) < 32 * 1024 * 1024:
            raise InsufficientStorageError("Host disk free space is below 32 MiB safety floor.")
        if used_bytes - old_size + len(raw) > quota:
            raise InsufficientStorageError(f"Workspace quota exceeded ({quota} bytes limit).")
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

    def edit_file(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        rel_path: str,
        target: str,
        replacement: str,
        replace_all: bool = False,
        conversation_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Exact surgical search/replace edit (Claude-Code style, avoids full-file rewrites)."""
        if not target:
            raise ValueError("Target text must be non-empty.")
        current = self.read_file(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            rel_path=rel_path,
        )
        content = current["content"]
        count = content.count(target)
        if count == 0:
            raise ValueError(f"Target string not found in '{rel_path}'. Read the file first and match exact whitespace.")
        if count > 1 and not replace_all:
            raise ValueError(
                f"Target string matched {count} times in '{rel_path}'. Provide more surrounding context or set replace_all=true."
            )
        updated = content.replace(target, replacement) if replace_all else content.replace(target, replacement, 1)
        saved = self.write_file(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            rel_path=rel_path,
            content=updated,
            conversation_id=conversation_id,
        )
        return {**saved, "replacements": count if replace_all else 1}

    def grep_files(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        pattern: str,
        is_regex: bool = False,
        max_results: int = 80,
    ) -> dict[str, Any]:
        """Fast scoped search across text files inside the project workspace."""
        import re as _re

        q = (pattern or "").strip()
        if not q:
            raise ValueError("Search pattern must be non-empty.")
        flags = _re.IGNORECASE
        compiled = _re.compile(q if is_regex else _re.escape(q), flags)
        skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "dist", "build"}
        fdir = self._files_dir(tenant_id, user_id, project_id)
        matches: list[dict[str, Any]] = []
        files_scanned = 0
        limit = max(1, min(200, int(max_results or 80)))
        for p in sorted(fdir.rglob("*")):
            if len(matches) >= limit:
                break
            if not p.is_file():
                continue
            rel_parts = p.relative_to(fdir).parts
            if any(part in skip_dirs for part in rel_parts):
                continue
            if p.stat().st_size > 1_000_000:
                continue
            raw = p.read_bytes()
            if b"\x00" in raw[:2048]:
                continue
            files_scanned += 1
            text = raw.decode("utf-8", errors="replace")
            rel_str = p.relative_to(fdir).as_posix()
            for lineno, line in enumerate(text.splitlines(), start=1):
                if compiled.search(line):
                    matches.append({"path": rel_str, "line": lineno, "text": line[:240]})
                    if len(matches) >= limit:
                        break
        return {"pattern": q, "files_scanned": files_scanned, "total": len(matches), "matches": matches}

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
        if not fdir.is_dir():
            raise FileNotFoundError(f"Project '{project_id}' not found.")
        buf = io.BytesIO()
        added = 0
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(fdir.rglob("*")):
                if (
                    p.is_file()
                    and not p.is_symlink()
                    and not any(part in {"__pycache__", "node_modules", ".git", ".venv"} for part in p.parts)
                    and p.suffix != ".pyc"
                ):
                    zf.write(p, arcname=p.relative_to(fdir).as_posix())
                    added += 1
        if added == 0:
            raise FileNotFoundError(f"Project '{project_id}' has no files to export.")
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
        meta = self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        max_snaps = int(meta.get("max_snapshots") or 25)
        with self._lock:
            snaps = json.loads(index_path.read_text(encoding="utf-8")) if index_path.is_file() else []
            snaps.append(entry)
            while len(snaps) > max_snaps and max_snaps >= 2:
                evicted = snaps.pop(0)
                (sdir / f"{evicted['snapshot_id']}.zip").unlink(missing_ok=True)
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

    async def _execute_via_remote_sandbox(
        self,
        *,
        fdir: Path,
        pdir: Path,
        exec_id: str,
        project_id: str,
        command: list[str],
        cwd_rel: str,
        started_at: str,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        """Forward isolated commands to `HINAA_SANDBOX_URL` (e.g. `http://sandbox:8090/exec` on Vultr)."""
        import os
        import time as _time
        import httpx

        sandbox_url = (os.environ.get("HINAA_SANDBOX_URL") or "").strip().rstrip("/")
        if not sandbox_url:
            return None
        secret = (os.environ.get("SANDBOX_SECRET") or "").strip()
        # Canonical header matches infra/docker/sandbox_runner.py (`X-Sandbox-Token`).
        headers = {"X-Sandbox-Token": secret} if secret else {}

        # Snapshot workspace files for incremental sync into persistent sandbox workspace.
        files_payload: list[dict[str, str]] = []
        total_bytes = 0
        if fdir.exists():
            for fp in sorted(fdir.rglob("*")):
                if not fp.is_file() or fp.is_symlink():
                    continue
                rel = fp.relative_to(fdir).as_posix()
                if any(part in {"node_modules", ".git", "__pycache__", ".venv"} for part in fp.parts):
                    continue
                try:
                    raw = fp.read_bytes()
                except Exception:
                    continue
                if len(raw) > 2 * 1024 * 1024 or total_bytes + len(raw) > 28 * 1024 * 1024:
                    continue
                total_bytes += len(raw)
                files_payload.append({"path": rel, "content": raw.decode("utf-8", errors="replace")})
                if len(files_payload) >= 480:
                    break

        t0 = _time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=max(5.0, min(float(timeout_seconds) + 10.0, 190.0))) as client:
                resp = await client.post(
                    f"{sandbox_url}/exec",
                    json={
                        "project_id": _safe_slug(project_id, "default"),
                        "cwd": cwd_rel or ".",
                        "files": files_payload,
                        "cmd": command,
                        "timeout": max(1, min(int(timeout_seconds), 180)),
                    },
                    headers=headers,
                )
        except Exception:
            return None

        dur_ms = round((_time.monotonic() - t0) * 1000.0, 2)
        completed_at = _utc_now()
        try:
            data = resp.json()
        except Exception:
            data = {"status": "failed", "error": resp.text[:400]}
        receipt = {
            "exec_id": exec_id,
            "project_id": _safe_slug(project_id, "default"),
            "command": command,
            "cwd": cwd_rel,
            "backend_type": "remote_http_sandbox",
            "status": str(data.get("status") or ("ok" if resp.status_code == 200 and data.get("exit_code") == 0 else "failed")),
            "exit_code": int(data.get("exit_code") if data.get("exit_code") is not None else (-1 if resp.status_code != 200 else 0)),
            "stdout": str(data.get("stdout") or "")[:24_000],
            "stderr": str(data.get("stderr") or data.get("error") or "")[:24_000],
            "duration_ms": dur_ms,
            "timed_out": data.get("status") == "timeout",
            "security_violations": [] if resp.status_code != 403 else [str(data.get("error") or "command blocked by allowlist")],
            "started_at": started_at,
            "completed_at": completed_at,
        }
        with (pdir / "history.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(receipt) + "\n")
        return receipt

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
        exec_id = f"exec-{uuid.uuid4().hex[:10]}"
        started_at = _utc_now()
        try:
            sandbox, backend_type = self._select_sandbox(
                fdir, require_high_security=require_high_security, docker_image=docker_image
            )
        except PermissionError:
            remote_receipt = await self._execute_via_remote_sandbox(
                fdir=fdir,
                pdir=pdir,
                exec_id=exec_id,
                project_id=project_id,
                command=command,
                cwd_rel=cwd_rel,
                started_at=started_at,
                timeout_seconds=timeout_seconds,
            )
            if remote_receipt is not None:
                return remote_receipt
            raise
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

    def update_project_policy(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        quota_bytes: Optional[int] = None,
        max_snapshots: Optional[int] = None,
    ) -> dict[str, Any]:
        meta = self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        pdir = self._project_dir(tenant_id, user_id, project_id)
        with self._lock:
            if quota_bytes is not None:
                if quota_bytes < 4096:
                    raise ValueError("Project quota must be >= 4096 bytes.")
                meta["quota_bytes"] = int(quota_bytes)
            if max_snapshots is not None:
                if max_snapshots < 2:
                    raise ValueError("max_snapshots must be >= 2.")
                meta["max_snapshots"] = int(max_snapshots)
            meta["updated_at"] = _utc_now()
            (pdir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
            return meta

    # =========================================================================
    # Phase A5: Stateful Multi-Tab Sandboxed Terminals (Persistent CWD + Env + History)
    # =========================================================================
    def _terminals_file(self, tenant_id: str, user_id: str, project_id: str) -> Path:
        self.ensure_project(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        return self._project_dir(tenant_id, user_id, project_id) / "terminals.json"

    def _load_terminals(self, tenant_id: str, user_id: str, project_id: str) -> list[dict[str, Any]]:
        tf = self._terminals_file(tenant_id, user_id, project_id)
        if tf.is_file():
            try:
                tabs = json.loads(tf.read_text(encoding="utf-8"))
                if isinstance(tabs, list) and tabs:
                    return tabs
            except Exception:
                pass
        default_tab = {
            "tab_id": "term-main",
            "title": "Shell 1",
            "cwd": ".",
            "env": {},
            "command_history": [],
            "entries": [],
            "created_at": _utc_now(),
            "updated_at": _utc_now(),
        }
        tf.write_text(json.dumps([default_tab], indent=2), encoding="utf-8")
        return [default_tab]

    def _save_terminals(self, tenant_id: str, user_id: str, project_id: str, tabs: list[dict[str, Any]]) -> None:
        tf = self._terminals_file(tenant_id, user_id, project_id)
        tmp = tf.with_suffix(".tmp")
        tmp.write_text(json.dumps(tabs, indent=2), encoding="utf-8")
        os.replace(tmp, tf)

    def list_terminal_tabs(self, *, tenant_id: str, user_id: str, project_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return self._load_terminals(tenant_id, user_id, project_id)

    def create_terminal_tab(self, *, tenant_id: str, user_id: str, project_id: str, title: Optional[str] = None) -> dict[str, Any]:
        with self._lock:
            tabs = self._load_terminals(tenant_id, user_id, project_id)
            tab_id = f"term-{uuid.uuid4().hex[:8]}"
            tab = {
                "tab_id": tab_id,
                "title": (title or f"Shell {len(tabs) + 1}").strip()[:40],
                "cwd": ".",
                "env": {},
                "command_history": [],
                "entries": [],
                "created_at": _utc_now(),
                "updated_at": _utc_now(),
            }
            tabs.append(tab)
            self._save_terminals(tenant_id, user_id, project_id, tabs)
            return tab

    def close_terminal_tab(self, *, tenant_id: str, user_id: str, project_id: str, tab_id: str) -> list[dict[str, Any]]:
        with self._lock:
            tabs = [t for t in self._load_terminals(tenant_id, user_id, project_id) if t["tab_id"] != tab_id]
            if not tabs:
                tabs = [{
                    "tab_id": "term-main",
                    "title": "Shell 1",
                    "cwd": ".",
                    "env": {},
                    "command_history": [],
                    "entries": [],
                    "created_at": _utc_now(),
                    "updated_at": _utc_now(),
                }]
            self._save_terminals(tenant_id, user_id, project_id, tabs)
            return tabs

    async def execute_in_terminal_tab(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        tab_id: str,
        command_line: str,
        require_high_security: bool = True,
        timeout_seconds: int = 30,
    ) -> dict[str, Any]:
        line = (command_line or "").strip()
        if not line:
            raise ValueError("Empty terminal command.")
        fdir = self._files_dir(tenant_id, user_id, project_id)
        with self._lock:
            tabs = self._load_terminals(tenant_id, user_id, project_id)
            tab = next((t for t in tabs if t["tab_id"] == tab_id), None)
            if tab is None:
                raise FileNotFoundError(f"Terminal tab '{tab_id}' not found.")
            cur_cwd = str(tab.get("cwd") or ".")
            cur_env = dict(tab.get("env") or {})

        # Handle pure stateful `export KEY=VAL` or `cd <dir>` as well as arbitrary compound shell pipelines
        forbidden_env = {"LD_PRELOAD", "LD_LIBRARY_PATH", "PYTHONPATH_HOST"}
        m_exp = re.fullmatch(r"export\s+([A-Za-z_][A-Za-z0-9_]*)=(.*)", line)
        if m_exp:
            k, v = m_exp.group(1), m_exp.group(2).strip().strip('"').strip("'")
            if k not in forbidden_env:
                cur_env[k] = v[:500]
            with self._lock:
                tabs = self._load_terminals(tenant_id, user_id, project_id)
                for t in tabs:
                    if t["tab_id"] == tab_id:
                        t["env"] = cur_env
                        t["command_history"] = ([*t.get("command_history", []), line])[-100:]
                        t["updated_at"] = _utc_now()
                self._save_terminals(tenant_id, user_id, project_id, tabs)
            return {
                "tab_id": tab_id,
                "cwd": cur_cwd,
                "command": line,
                "exit_code": 0,
                "stdout": f"{k}={cur_env.get(k, '')}\n",
                "stderr": "",
                "backend_type": "DOCKER_CONTAINER",
                "duration_ms": 0.0,
            }

        m_cd = re.fullmatch(r"cd(?:\s+(.*))?", line)
        if m_cd:
            arg = (m_cd.group(1) or "").strip().strip('"').strip("'")
            if not arg or arg in {"~", "/workspace"}:
                next_rel = "."
            else:
                base = fdir if cur_cwd in {"", "."} else (fdir / cur_cwd).resolve()
                cand = (fdir / arg.lstrip("/")) if arg.startswith("/workspace") else (base / arg)
                if arg.startswith("/workspace"):
                    sub = arg[len("/workspace"):].lstrip("/")
                    cand = (fdir / sub).resolve() if sub else fdir.resolve()
                else:
                    cand = cand.resolve()
                if not cand.is_relative_to(fdir.resolve()):
                    return {
                        "tab_id": tab_id,
                        "cwd": cur_cwd,
                        "command": line,
                        "exit_code": 126,
                        "stdout": "",
                        "stderr": "Security Policy Violation: WORKSPACE_ESCAPE_REJECTED (cannot cd outside /workspace)\n",
                        "backend_type": "DOCKER_CONTAINER",
                        "duration_ms": 0.0,
                    }
                if not cand.is_dir():
                    return {
                        "tab_id": tab_id,
                        "cwd": cur_cwd,
                        "command": line,
                        "exit_code": 1,
                        "stdout": "",
                        "stderr": f"cd: no such directory: {arg}\n",
                        "backend_type": "DOCKER_CONTAINER",
                        "duration_ms": 0.0,
                    }
                rel_p = cand.relative_to(fdir.resolve()).as_posix()
                next_rel = "." if rel_p in {"", "."} else rel_p
            with self._lock:
                tabs = self._load_terminals(tenant_id, user_id, project_id)
                for t in tabs:
                    if t["tab_id"] == tab_id:
                        t["cwd"] = next_rel
                        t["command_history"] = ([*t.get("command_history", []), line])[-100:]
                        t["updated_at"] = _utc_now()
                self._save_terminals(tenant_id, user_id, project_id, tabs)
            return {
                "tab_id": tab_id,
                "cwd": next_rel,
                "command": line,
                "exit_code": 0,
                "stdout": "",
                "stderr": "",
                "backend_type": "DOCKER_CONTAINER",
                "duration_ms": 0.0,
            }

        sandbox, backend_type = self._select_sandbox(fdir, require_high_security=require_high_security)
        cwd_path = fdir if cur_cwd in {"", "."} else self._resolve_file(fdir, cur_cwd)
        wrapped_script = f'{line}\n__hina_rc=$?\nprintf "\\n__HINA_PWD__:%s\\n" "$(pwd)"\nexit $__hina_rc'
        limits = ResourceLimits(timeout_seconds=max(2, min(int(timeout_seconds), 300)), allow_network=False)
        res = await sandbox.run_command(
            ["sh", "-c", wrapped_script],
            cwd=cwd_path,
            env={"PYTHONDONTWRITEBYTECODE": "1", **cur_env},
            limits=limits,
        )
        raw_out = res.stdout or ""
        next_cwd = cur_cwd
        m_pwd = re.search(r"\n?__HINA_PWD__:([^\r\n]+)\r?\n?$", raw_out)
        if m_pwd:
            obs_pwd = m_pwd.group(1).strip()
            raw_out = raw_out[: m_pwd.start()]
            if obs_pwd == "/workspace":
                next_cwd = "."
            elif obs_pwd.startswith("/workspace/"):
                cand_rel = obs_pwd[len("/workspace/"):].strip("/")
                try:
                    resolved = self._resolve_file(fdir, cand_rel)
                    if resolved.is_dir():
                        next_cwd = resolved.relative_to(fdir.resolve()).as_posix()
                except Exception:
                    pass

        entry = {
            "tab_id": tab_id,
            "cwd": next_cwd,
            "command": line,
            "exit_code": res.exit_code,
            "stdout": raw_out[:24_000],
            "stderr": (res.stderr or "")[:24_000],
            "backend_type": res.backend_type.value,
            "duration_ms": res.duration_ms,
            "timestamp": _utc_now(),
        }
        pdir = self._project_dir(tenant_id, user_id, project_id)
        with (pdir / "history.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"exec_id": f"term-{uuid.uuid4().hex[:8]}", "project_id": project_id, **entry}) + "\n")

        with self._lock:
            tabs = self._load_terminals(tenant_id, user_id, project_id)
            for t in tabs:
                if t["tab_id"] == tab_id:
                    t["cwd"] = next_cwd
                    t["command_history"] = ([*t.get("command_history", []), line])[-100:]
                    t["entries"] = ([*t.get("entries", []), entry])[-60:]
                    t["updated_at"] = _utc_now()
            self._save_terminals(tenant_id, user_id, project_id, tabs)
        return entry


_default_computer: Optional[PersistentComputerService] = None


def get_computer_service() -> PersistentComputerService:
    global _default_computer
    if _default_computer is None:
        _default_computer = PersistentComputerService()
    return _default_computer
