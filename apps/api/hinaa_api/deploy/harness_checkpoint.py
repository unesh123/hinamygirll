"""Durable replay checkpoint store for HINA multi-step agent runs.

Keyed by `(run_id, step, op_seq)` in SQLite WAL so resumed or retried runs
replay cached tool/file/command/deploy receipts instead of repeating side effects.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, TypeVar

T = TypeVar("T")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_db_path() -> Path:
    raw = (os.getenv("DATA_DIR") or os.getenv("HINAA_DATA_DIR") or "").strip()
    base = Path(raw) if raw else (Path(__file__).resolve().parents[2] / "data")
    base.mkdir(parents=True, exist_ok=True)
    return base / "harness_checkpoints.db"


class HarnessCheckpointStore:
    """Thread-safe durable step checkpoint ledger supporting idempotent replay."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = (db_path or _default_db_path()).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(str(self.db_path), timeout=15.0)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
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
                CREATE TABLE IF NOT EXISTS run_checkpoints (
                    run_id TEXT NOT NULL,
                    step INTEGER NOT NULL,
                    op_seq INTEGER NOT NULL,
                    op_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, step, op_seq)
                )
                """
            )

    def get(self, *, run_id: str, step: int, op_seq: int) -> dict[str, Any] | None:
        with self._lock, self._conn() as con:
            row = con.execute(
                "SELECT op_name, status, result_json, created_at FROM run_checkpoints WHERE run_id = ? AND step = ? AND op_seq = ?",
                (run_id, int(step), int(op_seq)),
            ).fetchone()
        if row is None:
            return None
        try:
            res = json.loads(str(row["result_json"]))
        except json.JSONDecodeError:
            res = {}
        return {
            "runId": run_id,
            "step": int(step),
            "opSeq": int(op_seq),
            "opName": str(row["op_name"]),
            "status": str(row["status"]),
            "result": res,
            "replayed": True,
            "createdAt": str(row["created_at"]),
        }

    def record(
        self,
        *,
        run_id: str,
        step: int,
        op_seq: int,
        op_name: str,
        status: str,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        now = _utc_now()
        with self._lock, self._conn() as con:
            con.execute(
                """
                INSERT OR REPLACE INTO run_checkpoints (run_id, step, op_seq, op_name, status, result_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (run_id, int(step), int(op_seq), op_name, status, json.dumps(result)[:64000], now),
            )
        return {
            "runId": run_id,
            "step": int(step),
            "opSeq": int(op_seq),
            "opName": op_name,
            "status": status,
            "result": result,
            "replayed": False,
            "createdAt": now,
        }

    def list_run(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock, self._conn() as con:
            rows = con.execute(
                """
                SELECT step, op_seq, op_name, status, result_json, created_at
                FROM run_checkpoints
                WHERE run_id = ?
                ORDER BY step ASC, op_seq ASC
                """,
                (run_id,),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                res = json.loads(str(r["result_json"]))
            except json.JSONDecodeError:
                res = {}
            out.append({
                "step": int(r["step"]),
                "opSeq": int(r["op_seq"]),
                "opName": str(r["op_name"]),
                "status": str(r["status"]),
                "result": res,
                "createdAt": str(r["created_at"]),
            })
        return out

    def run_once(
        self,
        *,
        run_id: str,
        step: int,
        op_seq: int,
        op_name: str,
        fn: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        """Execute `fn()` at most once for `(run_id, step, op_seq)`; replay cached receipt thereafter."""
        existing = self.get(run_id=run_id, step=step, op_seq=op_seq)
        if existing is not None:
            return existing
        result = fn()
        return self.record(
            run_id=run_id,
            step=step,
            op_seq=op_seq,
            op_name=op_name,
            status=str(result.get("status") or "ok"),
            result=result,
        )


_STORE: HarnessCheckpointStore | None = None
_LOCK = threading.Lock()


def get_checkpoint_store() -> HarnessCheckpointStore:
    global _STORE
    with _LOCK:
        if _STORE is None:
            _STORE = HarnessCheckpointStore()
        return _STORE
