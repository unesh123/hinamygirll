from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from .models import JobProgressEvent, JobRecord, JobStatus


class JobStorage:
    def __init__(self, db_path: Path | str = ".hina/jobs.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        # Enable WAL mode for high concurrency
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def init_db(self) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    tool_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress INTEGER NOT NULL,
                    message TEXT NOT NULL,
                    start_time REAL NOT NULL,
                    end_time REAL,
                    output_paths TEXT NOT NULL,
                    error TEXT,
                    parameters TEXT NOT NULL,
                    pid INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS job_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    percent INTEGER NOT NULL,
                    message TEXT NOT NULL,
                    status TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    output_paths TEXT NOT NULL,
                    error TEXT,
                    FOREIGN KEY (job_id) REFERENCES jobs(job_id)
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_job_events_job_id ON job_events(job_id);")
            conn.commit()

    def save_job(self, job: JobRecord) -> None:
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, tool_name, status, progress, message,
                    start_time, end_time, output_paths, error,
                    parameters, pid, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status=excluded.status,
                    progress=excluded.progress,
                    message=excluded.message,
                    end_time=excluded.end_time,
                    output_paths=excluded.output_paths,
                    error=excluded.error,
                    pid=excluded.pid,
                    updated_at=excluded.updated_at
                """,
                (
                    job.job_id,
                    job.tool_name,
                    job.status.value,
                    job.progress,
                    job.message,
                    job.start_time,
                    job.end_time,
                    json.dumps(job.output_paths),
                    job.error,
                    json.dumps(job.parameters),
                    job.pid,
                    job.created_at,
                    now,
                ),
            )
            conn.commit()

    def get_job(self, job_id: str) -> JobRecord | None:
        with self._get_connection() as conn:
            cursor = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,))
            row = cursor.fetchone()
            if not row:
                return None
            return JobRecord(
                job_id=row["job_id"],
                tool_name=row["tool_name"],
                status=JobStatus(row["status"]),
                progress=row["progress"],
                message=row["message"],
                start_time=row["start_time"],
                end_time=row["end_time"],
                output_paths=json.loads(row["output_paths"]),
                error=row["error"],
                parameters=json.loads(row["parameters"]),
                pid=row["pid"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )

    def update_job(self, job_id: str, **kwargs: Any) -> JobRecord | None:
        job = self.get_job(job_id)
        if not job:
            return None
        data = job.model_dump()
        data.update(kwargs)
        data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        updated_job = JobRecord(**data)
        self.save_job(updated_job)
        return updated_job

    def save_event(self, event: JobProgressEvent) -> int:
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO job_events (
                    job_id, percent, message, status, timestamp, output_paths, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.job_id,
                    event.percent,
                    event.message,
                    event.status.value if isinstance(event.status, JobStatus) else str(event.status),
                    event.timestamp,
                    json.dumps(event.output_paths),
                    event.error,
                ),
            )
            conn.commit()
            return cursor.lastrowid or 0

    def get_events(self, job_id: str, after_id: int | None = None) -> list[JobProgressEvent]:
        with self._get_connection() as conn:
            if after_id is not None:
                cursor = conn.execute(
                    "SELECT * FROM job_events WHERE job_id = ? AND id > ? ORDER BY id ASC",
                    (job_id, after_id),
                )
            else:
                cursor = conn.execute(
                    "SELECT * FROM job_events WHERE job_id = ? ORDER BY id ASC",
                    (job_id,),
                )
            rows = cursor.fetchall()
            return [
                JobProgressEvent(
                    event_id=row["id"],
                    job_id=row["job_id"],
                    percent=row["percent"],
                    message=row["message"],
                    status=JobStatus(row["status"]),
                    timestamp=row["timestamp"],
                    output_paths=json.loads(row["output_paths"]),
                    error=row["error"],
                )
                for row in rows
            ]

    def reconcile_on_startup(self) -> int:
        """Mark orphaned running/queued jobs as interrupted upon backend restart."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                UPDATE jobs
                SET status = 'interrupted',
                    error = 'Process interrupted: backend restarted while job was running',
                    message = 'Interrupted by backend restart',
                    end_time = ?
                WHERE status IN ('running', 'queued')
                """,
                (time.time(),),
            )
            conn.commit()
            return cursor.rowcount

    def list_jobs(self, limit: int = 20) -> list[JobRecord]:
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM jobs ORDER BY start_time DESC LIMIT ?",
                (max(1, min(int(limit), 100)),),
            )
            rows = cursor.fetchall()
            return [
                JobRecord(
                    job_id=row["job_id"],
                    tool_name=row["tool_name"],
                    status=JobStatus(row["status"]),
                    progress=row["progress"],
                    message=row["message"],
                    start_time=row["start_time"],
                    end_time=row["end_time"],
                    output_paths=json.loads(row["output_paths"]),
                    error=row["error"],
                    parameters=json.loads(row["parameters"]),
                    pid=row["pid"],
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
                for row in rows
            ]
