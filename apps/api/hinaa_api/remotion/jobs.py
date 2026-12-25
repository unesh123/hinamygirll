"""Disk-persisted background Remotion render job manager with SSE progress, cancel, and resume."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import time
from typing import Any, AsyncIterator, Literal
import uuid

from pydantic import BaseModel, Field

from ..config import DATA_DIR
from .renderer import render_remotion_video

logger = logging.getLogger("hinaa.remotion.jobs")

RemotionJobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RemotionJobRecord(BaseModel):
    """Serializable persistent state for a background Remotion render job."""

    job_id: str
    status: RemotionJobStatus = "queued"
    stage: str = "queued"
    message: str = "Queued for background Remotion render"
    progress: float = 0.0
    created_at: str = Field(default_factory=_utc_now)
    updated_at: str = Field(default_factory=_utc_now)
    started_at: str | None = None
    finished_at: str | None = None
    tenant_id: str = "default_tenant"
    user_id: str = "default_user"
    params: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    error: str | None = None
    cancel_requested: bool = False
    resume_count: int = 0
    pid: int | None = None

    def to_public_dict(self) -> dict[str, Any]:
        payload = self.model_dump()
        spec_j = self.params.get("spec_json") if isinstance(self.params.get("spec_json"), dict) else {}
        fps_val = int(self.params.get("fps") or spec_j.get("fps") or 30)
        dur_val = float(self.params.get("duration_seconds") or spec_j.get("duration") or 12.0)
        total_frames = max(1, int(round(dur_val * fps_val)))
        prog = max(0.0, min(1.0, float(self.progress or 0.0)))
        current_frame = total_frames if self.status == "completed" else int(round(prog * total_frames))

        eta_sec: float | None = None
        if self.status == "completed":
            eta_sec = 0.0
        elif self.started_at and prog > 0.01 and prog < 1.0:
            with contextlib.suppress(Exception):
                elapsed = max(0.1, (datetime.now(timezone.utc) - datetime.fromisoformat(self.started_at)).total_seconds())
                eta_sec = round(elapsed * (1.0 - prog) / prog, 2)

        res = self.result or {}
        if res.get("frames"):
            total_frames = int(res["frames"])
            if self.status == "completed":
                current_frame = total_frames

        payload["jobId"] = self.job_id
        payload["fps"] = int(res.get("output", {}).get("fps") or fps_val) if isinstance(res.get("output"), dict) else fps_val
        payload["frame"] = current_frame
        payload["totalFrames"] = total_frames
        payload["etaSec"] = eta_sec
        payload["url"] = res.get("video_url") or res.get("url") or res.get("download_url")
        raw_receipt = res.get("receipt")
        receipt_probe = raw_receipt.get("probe") if isinstance(raw_receipt, dict) and isinstance(raw_receipt.get("probe"), dict) else None
        out_block = res.get("output") if isinstance(res.get("output"), dict) else {}
        merged_probe: dict[str, Any] = {}
        if isinstance(raw_receipt, dict):
            merged_probe.update(
                {
                    k: v
                    for k, v in raw_receipt.items()
                    if k
                    in {
                        "width",
                        "height",
                        "fps",
                        "video_codec",
                        "duration_s",
                        "frame_count",
                        "size_bytes",
                        "ffprobe_verified",
                        "beats_count",
                        "bpm",
                        "render_seconds",
                    }
                    and v is not None
                }
            )
            audio_meta = raw_receipt.get("audio")
            if isinstance(audio_meta, dict):
                if audio_meta.get("codec"):
                    merged_probe["audio_codec"] = audio_meta["codec"]
                loud = audio_meta.get("loudness")
                if isinstance(loud, dict) and loud.get("integrated_lufs") is not None:
                    merged_probe["loudness_lufs"] = loud["integrated_lufs"]
        if receipt_probe:
            merged_probe.update(receipt_probe)
        for k, v in out_block.items():
            if v is not None and k not in merged_probe and not isinstance(v, (dict, list)):
                merged_probe[k] = v
        ffprobe_flat = res.get("ffprobe") or (merged_probe if merged_probe else None)
        payload["ffprobe"] = ffprobe_flat
        payload["receipt"] = raw_receipt or ffprobe_flat
        payload["poll_url"] = f"/api/v1/jobs/{self.job_id}"
        payload["events_url"] = f"/api/v1/jobs/{self.job_id}/events"
        payload["remotion_poll_url"] = f"/api/v1/remotion/jobs/{self.job_id}"
        payload["cancel_url"] = f"/api/v1/jobs/{self.job_id}/cancel"
        payload["resume_url"] = f"/api/v1/jobs/{self.job_id}/resume"
        return payload


class RemotionRenderJobManager:
    """Manages async Remotion renders independently from HTTP/chat turn timeouts."""

    def __init__(self, storage_dir: Path | None = None) -> None:
        self._storage_dir = (storage_dir or (DATA_DIR / "remotion_jobs")).resolve()
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        self._records: dict[str, RemotionJobRecord] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._processes: dict[str, asyncio.subprocess.Process | None] = {}
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}
        self._last_flush: dict[str, float] = {}

    def _job_file(self, job_id: str) -> Path:
        safe_id = "".join(ch for ch in job_id if ch.isalnum() or ch in ("-", "_"))
        if not safe_id:
            raise ValueError("Invalid remotion job_id")
        return self._storage_dir / f"{safe_id}.json"

    def _save_record(self, record: RemotionJobRecord) -> None:
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        target = self._job_file(record.job_id)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record.model_dump(), indent=2), encoding="utf-8")
        tmp.replace(target)
        self._records[record.job_id] = record
        self._last_flush[record.job_id] = time.monotonic()

    def _load_record(self, job_id: str) -> RemotionJobRecord | None:
        cached = self._records.get(job_id)
        if cached is not None:
            return cached
        path = self._job_file(job_id)
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            rec = RemotionJobRecord.model_validate(raw)
            self._records[job_id] = rec
            return rec
        except Exception as exc:
            logger.warning("Failed to load remotion job %s: %s", job_id, exc)
            return None

    def _notify(self, record: RemotionJobRecord, event_name: str = "progress") -> None:
        queues = self._subscribers.get(record.job_id)
        if not queues:
            return
        payload = {"event": event_name, "job": record.to_public_dict()}
        for queue in list(queues):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    def _terminate_process(self, job_id: str) -> None:
        proc = self._processes.get(job_id)
        if proc is None or proc.returncode is not None:
            return
        with contextlib.suppress(ProcessLookupError, OSError):
            proc.terminate()
        with contextlib.suppress(ProcessLookupError, OSError):
            if proc.returncode is None:
                proc.kill()

    def get(self, job_id: str) -> dict[str, Any] | None:
        rec = self._load_record(job_id)
        return rec.to_public_dict() if rec is not None else None

    def list_jobs(self, *, limit: int = 30) -> list[dict[str, Any]]:
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        for path in self._storage_dir.glob("*.json"):
            if path.stem not in self._records:
                self._load_record(path.stem)
        records = sorted(self._records.values(), key=lambda r: r.created_at, reverse=True)
        return [rec.to_public_dict() for rec in records[: max(1, min(limit, 200))]]

    def submit(
        self,
        *,
        params: dict[str, Any],
        tenant_id: str = "default_tenant",
        user_id: str = "default_user",
        job_id: str | None = None,
    ) -> dict[str, Any]:
        jid = job_id or f"remotion-{uuid.uuid4().hex[:12]}"
        now = _utc_now()
        clean_params = {k: v for k, v in dict(params).items() if k != "background"}
        rec = RemotionJobRecord(
            job_id=jid,
            status="queued",
            stage="queued",
            message="Queued for background Remotion render",
            progress=0.0,
            created_at=now,
            updated_at=now,
            tenant_id=tenant_id,
            user_id=user_id,
            params=clean_params,
        )
        self._save_record(rec)
        self._notify(rec, "queued")
        self._tasks[jid] = asyncio.create_task(self._execute(jid), name=f"remotion-job-{jid}")
        return rec.to_public_dict()

    async def cancel(self, job_id: str) -> dict[str, Any] | None:
        rec = self._load_record(job_id)
        if rec is None:
            return None
        if rec.status in TERMINAL_STATUSES:
            return rec.to_public_dict()

        rec.cancel_requested = True
        rec.status = "cancelled"
        rec.stage = "cancelled"
        rec.message = "Render job cancelled by request"
        rec.updated_at = _utc_now()
        rec.finished_at = rec.updated_at
        self._save_record(rec)
        self._terminate_process(job_id)

        task = self._tasks.get(job_id)
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(asyncio.shield(task), timeout=2.0)

        self._notify(rec, "cancelled")
        return rec.to_public_dict()

    def resume(self, job_id: str) -> dict[str, Any] | None:
        rec = self._load_record(job_id)
        if rec is None:
            return None
        if rec.status == "completed" and rec.result:
            return rec.to_public_dict()
        existing = self._tasks.get(job_id)
        if existing is not None and not existing.done() and rec.status in ("queued", "running"):
            return rec.to_public_dict()

        now = _utc_now()
        rec.cancel_requested = False
        rec.status = "queued"
        rec.stage = "resuming"
        rec.message = f"Resuming background Remotion render (attempt #{rec.resume_count + 1})"
        rec.progress = 0.0
        rec.error = None
        rec.finished_at = None
        rec.updated_at = now
        rec.resume_count += 1
        self._save_record(rec)
        self._notify(rec, "queued")
        self._tasks[job_id] = asyncio.create_task(self._execute(job_id), name=f"remotion-job-{job_id}")
        return rec.to_public_dict()

    def recover_interrupted_jobs(self) -> list[dict[str, Any]]:
        """Auto-resume persisted queued/running Remotion jobs after backend restart."""
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        resumed: list[dict[str, Any]] = []
        for path in sorted(self._storage_dir.glob("*.json")):
            rec = self._load_record(path.stem)
            if rec is None or rec.cancel_requested or rec.status in TERMINAL_STATUSES:
                continue
            existing = self._tasks.get(rec.job_id)
            if existing is not None and not existing.done():
                continue
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                logger.warning("Cannot auto-resume remotion job %s without running event loop", rec.job_id)
                continue
            job_dict = self.resume(rec.job_id)
            if job_dict is not None:
                resumed.append(job_dict)
        return resumed

    async def stream_events(self, job_id: str) -> AsyncIterator[str]:
        rec = self._load_record(job_id)
        if rec is None:
            yield f"event: error\ndata: {json.dumps({'error': 'Remotion job not found'})}\n\n"
            return

        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=128)
        self._subscribers.setdefault(job_id, set()).add(queue)
        try:
            init_event = "done" if rec.status in TERMINAL_STATUSES else "progress"
            yield f"event: {init_event}\ndata: {json.dumps(rec.to_public_dict())}\n\n"
            if rec.status in TERMINAL_STATUSES:
                return

            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    job_payload = msg["job"]
                    status = job_payload.get("status")
                    event_name = "done" if status in TERMINAL_STATUSES else msg.get("event", "progress")
                    yield f"event: {event_name}\ndata: {json.dumps(job_payload)}\n\n"
                    if status in TERMINAL_STATUSES:
                        return
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            subs = self._subscribers.get(job_id)
            if subs is not None:
                subs.discard(queue)
                if not subs:
                    self._subscribers.pop(job_id, None)

    async def _execute(self, job_id: str) -> None:
        rec = self._load_record(job_id)
        if rec is None:
            return
        if rec.cancel_requested:
            rec.status = "cancelled"
            rec.finished_at = rec.finished_at or _utc_now()
            self._save_record(rec)
            self._notify(rec, "cancelled")
            return

        now = _utc_now()
        rec.status = "running"
        rec.stage = "planning"
        rec.message = "Directing Remotion scenes and preparing render"
        rec.started_at = rec.started_at or now
        rec.updated_at = now
        self._save_record(rec)
        self._notify(rec, "progress")

        async def _on_progress(stage: str, progress: float, message: str = "") -> None:
            if rec.cancel_requested:
                return
            clamped = max(0.0, min(1.0, float(progress)))
            stage_changed = stage != rec.stage
            rec.stage = stage
            rec.progress = round(clamped, 4)
            if message:
                rec.message = message
            rec.updated_at = _utc_now()
            last = self._last_flush.get(job_id, 0.0)
            if stage_changed or (time.monotonic() - last) >= 1.0 or clamped >= 0.99:
                self._save_record(rec)
            self._notify(rec, "progress")

        def _on_process(proc: asyncio.subprocess.Process | None) -> None:
            self._processes[job_id] = proc
            rec.pid = getattr(proc, "pid", None) if proc is not None else None
            rec.updated_at = _utc_now()
            self._save_record(rec)

        try:
            call_kwargs = dict(rec.params)
            call_kwargs["tenant_id"] = rec.tenant_id
            call_kwargs["user_id"] = rec.user_id
            call_kwargs["progress_callback"] = _on_progress
            call_kwargs["process_hook"] = _on_process

            result = await render_remotion_video(**call_kwargs)
            if rec.cancel_requested:
                rec.status = "cancelled"
                rec.stage = "cancelled"
                rec.message = "Render job cancelled"
                rec.finished_at = _utc_now()
                rec.updated_at = rec.finished_at
                self._save_record(rec)
                self._notify(rec, "cancelled")
                return

            rec.status = "completed"
            rec.stage = "completed"
            rec.progress = 1.0
            rec.message = "Remotion MP4 rendered and QC-verified"
            rec.result = result
            rec.error = None
            rec.pid = None
            rec.finished_at = _utc_now()
            rec.updated_at = rec.finished_at
            self._save_record(rec)
            self._notify(rec, "done")
        except asyncio.CancelledError:
            self._terminate_process(job_id)
            rec.status = "cancelled"
            rec.stage = "cancelled"
            rec.message = "Render job cancelled"
            rec.pid = None
            rec.finished_at = _utc_now()
            rec.updated_at = rec.finished_at
            self._save_record(rec)
            self._notify(rec, "cancelled")
        except Exception as exc:
            logger.exception("Remotion background job %s failed: %s", job_id, exc)
            self._terminate_process(job_id)
            rec.status = "failed"
            rec.stage = "failed"
            rec.error = str(exc)
            rec.message = f"Render failed: {exc}"
            rec.pid = None
            rec.finished_at = _utc_now()
            rec.updated_at = rec.finished_at
            self._save_record(rec)
            self._notify(rec, "done")
        finally:
            self._processes.pop(job_id, None)


remotion_job_service = RemotionRenderJobManager()
