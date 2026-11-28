"""File Undo and Snapshot Engine for HINAA OS (Phase 3).

Captures pre-mutation snapshots before any destructive or overwriting file
modifications (write_file overwrite, edit_file), maintaining a rollback journal
and providing instant surgical undo capabilities.
"""
from __future__ import annotations

import difflib
import json
import logging
import os
import shutil
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .file_sandbox import get_default_workspace_roots, resolve_sandboxed_path

logger = logging.getLogger("hinaa.security.file_undo")


@dataclass
class FileSnapshotRecord:
    snapshot_id: str
    original_path: str
    backup_path: str
    timestamp: float
    file_size_bytes: int
    operation: str
    restored: bool = False


class FileUndoManager:
    """Manages pre-mutation file backups and rollback operations."""

    def __init__(self, workspace_root: Path | None = None) -> None:
        self.workspace_root = workspace_root or get_default_workspace_roots()[0]
        self.snapshots_dir = self.workspace_root / ".hina" / "snapshots"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.journal_file = self.snapshots_dir / "journal.json"
        self._journal: list[FileSnapshotRecord] = self._load_journal()

    def _load_journal(self) -> list[FileSnapshotRecord]:
        if not self.journal_file.exists():
            return []
        try:
            data = json.loads(self.journal_file.read_text(encoding="utf-8"))
            return [FileSnapshotRecord(**item) for item in data]
        except Exception as exc:
            logger.warning("Could not read snapshot journal: %s", exc)
            return []

    def _save_journal(self) -> None:
        try:
            data = [asdict(r) for r in self._journal]
            self.journal_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.error("Failed to save snapshot journal: %s", exc)

    def capture_snapshot(
        self,
        file_path: str | Path,
        operation: str = "edit",
    ) -> str | None:
        """Capture a snapshot of a file prior to modification if it exists.

        Returns snapshot_id if captured, or None if file does not exist yet.
        """
        try:
            target = resolve_sandboxed_path(file_path, allowed_roots=[self.workspace_root])
        except Exception as exc:
            logger.warning("Cannot snapshot out-of-bounds path: %s (%s)", file_path, exc)
            return None

        if not target.is_file():
            return None

        snapshot_id = f"snap_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        snapshot_subdir = self.snapshots_dir / snapshot_id
        snapshot_subdir.mkdir(parents=True, exist_ok=True)

        backup_file = snapshot_subdir / target.name
        try:
            shutil.copy2(target, backup_file)
            rel_orig = str(target.relative_to(self.workspace_root)).replace("\\", "/")
            rel_backup = str(backup_file.relative_to(self.workspace_root)).replace("\\", "/")

            record = FileSnapshotRecord(
                snapshot_id=snapshot_id,
                original_path=rel_orig,
                backup_path=rel_backup,
                timestamp=time.time(),
                file_size_bytes=target.stat().st_size,
                operation=operation,
                restored=False,
            )
            self._journal.append(record)
            self._save_journal()
            logger.info("Captured snapshot %s for file %s", snapshot_id, rel_orig)
            return snapshot_id
        except Exception as exc:
            logger.error("Failed to create backup copy for %s: %s", target, exc)
            return None

    def list_snapshots(self, limit: int = 20) -> list[dict[str, Any]]:
        """List recorded snapshots in descending order."""
        records = sorted(self._journal, key=lambda r: r.timestamp, reverse=True)[:limit]
        return [asdict(r) for r in records]

    def restore_snapshot(self, snapshot_id: str | None = None) -> dict[str, Any]:
        """Restore a file from a snapshot.

        If snapshot_id is None, restores the most recent unrestored snapshot.
        """
        if not self._journal:
            return {"error": "No file snapshots available to restore.", "status": "no_snapshots"}

        target_record: FileSnapshotRecord | None = None
        if snapshot_id:
            for r in reversed(self._journal):
                if r.snapshot_id == snapshot_id:
                    target_record = r
                    break
        else:
            # Pick most recent unrestored snapshot
            for r in reversed(self._journal):
                if not r.restored:
                    target_record = r
                    break
            # If all are marked restored, pick most recent anyway
            if not target_record:
                target_record = self._journal[-1]

        if not target_record:
            return {"error": f"Snapshot '{snapshot_id}' not found.", "status": "not_found"}

        backup_full = (self.workspace_root / target_record.backup_path).resolve()
        original_full = (self.workspace_root / target_record.original_path).resolve()

        if not backup_full.is_file():
            return {
                "error": f"Backup file for snapshot '{target_record.snapshot_id}' is missing from disk.",
                "status": "backup_missing",
            }

        try:
            # Capture current content for diff report before overwrite
            current_content = original_full.read_text(encoding="utf-8", errors="replace") if original_full.is_file() else ""
            backup_content = backup_full.read_text(encoding="utf-8", errors="replace")

            # Restore original file
            original_full.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup_full, original_full)
            target_record.restored = True
            self._save_journal()

            # Generate reversal diff
            diff = "".join(
                difflib.unified_diff(
                    current_content.splitlines(keepends=True),
                    backup_content.splitlines(keepends=True),
                    fromfile=f"current/{target_record.original_path}",
                    tofile=f"restored/{target_record.original_path}",
                    n=3,
                )
            )

            logger.info("Successfully restored snapshot %s to %s", target_record.snapshot_id, target_record.original_path)
            return {
                "status": "success",
                "snapshot_id": target_record.snapshot_id,
                "file_path": target_record.original_path,
                "bytes_restored": len(backup_content.encode("utf-8")),
                "reversal_diff": diff[:3000],
            }
        except Exception as exc:
            logger.error("Failed to restore snapshot %s: %s", target_record.snapshot_id, exc)
            return {"error": f"Failed to restore file: {exc}", "status": "error"}


_undo_manager_instance: FileUndoManager | None = None


def get_undo_manager() -> FileUndoManager:
    global _undo_manager_instance
    current_root = get_default_workspace_roots()[0]
    if _undo_manager_instance is None or _undo_manager_instance.workspace_root != current_root:
        _undo_manager_instance = FileUndoManager(workspace_root=current_root)
    return _undo_manager_instance
