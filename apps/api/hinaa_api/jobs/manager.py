from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any, AsyncGenerator

import psutil

from .models import JobProgressEvent, JobRecord, JobStatus
from .storage import JobStorage

logger = logging.getLogger("hinaa.jobs")

_PROGRESS_RE = re.compile(
    r"(?:PROGRESS|Progress)\s*(?::)?\s*(\d+)(?:\s*/\s*(\d+))?\s*(?:%)?\s*(.*)",
    re.IGNORECASE,
)


def kill_process_tree(pid: int | None, timeout: float = 3.0) -> None:
    """Recursively kill a process and all its child processes using psutil."""
    if not pid or pid <= 0:
        return
    try:
        parent = psutil.Process(pid)
        children = parent.children(recursive=True)
        for child in children:
            try:
                child.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        try:
            parent.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        _, alive = psutil.wait_procs(children + [parent], timeout=timeout)
        for p in alive:
            try:
                p.terminate()
            except Exception:
                pass
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    except Exception as exc:
        logger.warning(f"Error killing process tree for PID {pid}: {exc}")


class JobManager:
    _instance: JobManager | None = None

    def __init__(self, db_path: str | Path = ".hina/jobs.db"):
        self.storage = JobStorage(db_path)
        self.storage.reconcile_on_startup()
        self._active_tasks: dict[str, asyncio.Task[Any]] = {}
        self._active_pids: dict[str, int] = {}
        self._subscribers: dict[str, set[asyncio.Queue[JobProgressEvent]]] = {}
        self._lock = asyncio.Lock()

    @classmethod
    def get_instance(cls, db_path: str | Path = ".hina/jobs.db") -> JobManager:
        if cls._instance is None:
            cls._instance = JobManager(db_path)
        return cls._instance

    def get_job(self, job_id: str) -> JobRecord | None:
        return self.storage.get_job(job_id)

    async def report_progress(
        self,
        job_id: str,
        percent: int,
        message: str,
        status: JobStatus = JobStatus.RUNNING,
        output_paths: list[str] | None = None,
        error: str | None = None,
    ) -> JobProgressEvent:
        percent = max(0, min(100, percent))
        self.storage.update_job(
            job_id,
            progress=percent,
            message=message,
            status=status,
            output_paths=output_paths or [],
            error=error,
            end_time=time.time() if status in (JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.TIMED_OUT, JobStatus.INTERRUPTED) else None,
        )

        event = JobProgressEvent(
            event_id=0,
            job_id=job_id,
            percent=percent,
            message=message,
            status=status,
            timestamp=time.time(),
            output_paths=output_paths or [],
            error=error,
        )
        event_id = self.storage.save_event(event)
        event.event_id = event_id

        # Notify in-memory subscribers
        queues = self._subscribers.get(job_id, set()).copy()
        for q in queues:
            try:
                q.put_nowait(event)
            except Exception:
                pass

        return event

    async def cancel_job(self, job_id: str) -> bool:
        job = self.storage.get_job(job_id)
        if not job or job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.TIMED_OUT, JobStatus.INTERRUPTED):
            return False

        logger.info(f"Cancelling job {job_id} (PID: {job.pid})")
        pid = self._active_pids.get(job_id) or job.pid
        if pid:
            kill_process_tree(pid)

        task = self._active_tasks.get(job_id)
        if task and not task.done():
            task.cancel()

        await self.report_progress(
            job_id=job_id,
            percent=job.progress,
            message="Job cancelled by user",
            status=JobStatus.CANCELLED,
            error="Cancelled",
        )
        return True

    async def retry_job(self, job_id: str) -> JobRecord | None:
        """Retry an interrupted or failed job."""
        job = self.storage.get_job(job_id)
        if not job:
            return None

        # Clean up any residual running task
        if job_id in self._active_tasks:
            await self.cancel_job(job_id)

        params = dict(job.parameters)
        cmd = params.get("_cmd")
        cwd = params.get("_cwd")

        if cmd:
            new_job = await self.run_command_job(
                tool_name=job.tool_name,
                cmd=cmd,
                cwd=cwd,
                parameters=params,
                hard_timeout_seconds=600.0,
                silence_kill_seconds=60.0,
                expected_outputs=job.output_paths,
            )
            return new_job

        if job.tool_name == "create_kinetic_reel":
            from ..tools.kinetic_reel_tool import create_kinetic_reel_handler, KineticReelParams
            clean_params = {k: v for k, v in params.items() if not k.startswith("_")}
            res = await create_kinetic_reel_handler(KineticReelParams(**clean_params))
            new_id = res.get("job_id")
            if new_id:
                return self.storage.get_job(new_id)

        return None

    async def run_command_job(
        self,
        tool_name: str,
        cmd: list[str] | str,
        *,
        job_id: str | None = None,
        cwd: str | Path | None = None,
        env: dict[str, str] | None = None,
        parameters: dict[str, Any] | None = None,
        hard_timeout_seconds: float = 600.0,
        silence_kill_seconds: float = 60.0,
        expected_outputs: list[str] | None = None,
    ) -> JobRecord:
        """Run an asynchronous command as a monitored background job with real progress tracking."""
        job_id = job_id or f"job_{uuid.uuid4().hex[:12]}"
        now = time.time()
        job_params = dict(parameters or {})
        job_params["_cmd"] = cmd
        if cwd:
            job_params["_cwd"] = str(cwd)
        job = JobRecord(
            job_id=job_id,
            tool_name=tool_name,
            status=JobStatus.RUNNING,
            progress=0,
            message=f"Starting {tool_name}...",
            start_time=now,
            parameters=job_params,
            output_paths=expected_outputs or [],
        )
        self.storage.save_job(job)

        runner_coro = self._execute_process_loop(
            job_id=job_id,
            tool_name=tool_name,
            cmd=cmd,
            cwd=str(cwd) if cwd else None,
            env=env,
            hard_timeout=hard_timeout_seconds,
            silence_timeout=silence_kill_seconds,
            expected_outputs=expected_outputs or [],
        )
        task = asyncio.create_task(runner_coro)
        self._active_tasks[job_id] = task

        # Return initial job immediately
        return self.storage.get_job(job_id) or job

    async def _execute_process_loop(
        self,
        job_id: str,
        tool_name: str,
        cmd: list[str] | str,
        cwd: str | None,
        env: dict[str, str] | None,
        hard_timeout: float,
        silence_timeout: float,
        expected_outputs: list[str],
    ) -> None:
        merged_env = os.environ.copy()
        if env:
            merged_env.update(env)

        start_time = time.time()
        last_progress_time = start_time
        process = None

        try:
            if isinstance(cmd, list):
                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    cwd=cwd,
                    env=merged_env,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
            else:
                process = await asyncio.create_subprocess_shell(
                    cmd,
                    cwd=cwd,
                    env=merged_env,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )

            self._active_pids[job_id] = process.pid
            self.storage.update_job(job_id, pid=process.pid, status=JobStatus.RUNNING)

            stderr_lines: list[str] = []

            async def _read_stderr():
                if not process or not process.stderr:
                    return
                while not process.stderr.at_eof():
                    line = await process.stderr.readline()
                    if line:
                        decoded = line.decode("utf-8", errors="replace").strip()
                        if decoded:
                            stderr_lines.append(decoded)
                            if len(stderr_lines) > 50:
                                stderr_lines.pop(0)

            stderr_task = asyncio.create_task(_read_stderr())

            # Read stdout line by line for PROGRESS tags
            assert process.stdout is not None
            current_progress = 0

            while True:
                now = time.time()
                if now - start_time > hard_timeout:
                    logger.warning(f"Job {job_id} exceeded hard timeout ({hard_timeout}s). Terminating process tree.")
                    kill_process_tree(process.pid)
                    await self.report_progress(
                        job_id=job_id,
                        percent=current_progress,
                        message=f"Timed out: exceeded maximum execution limit of {hard_timeout:.0f}s",
                        status=JobStatus.TIMED_OUT,
                        error=f"Hard timeout ({hard_timeout:.0f}s) exceeded",
                    )
                    return

                if now - last_progress_time > silence_timeout:
                    logger.warning(f"Job {job_id} produced no progress output for {silence_timeout}s. Terminating as hung.")
                    kill_process_tree(process.pid)
                    await self.report_progress(
                        job_id=job_id,
                        percent=current_progress,
                        message=f"Timed out: hung with zero progress output for {silence_timeout:.0f}s",
                        status=JobStatus.TIMED_OUT,
                        error=f"Silence timeout ({silence_timeout:.0f}s) exceeded",
                    )
                    return

                try:
                    # Non-blocking read with 1s timeout to allow watchdog checks
                    line_bytes = await asyncio.wait_for(process.stdout.readline(), timeout=1.0)
                except asyncio.TimeoutError:
                    if process.returncode is not None:
                        break
                    continue

                if not line_bytes:
                    if process.returncode is not None:
                        break
                    # Wait briefly before checking EOF
                    if process.stdout.at_eof():
                        break
                    await asyncio.sleep(0.05)
                    continue

                line_str = line_bytes.decode("utf-8", errors="replace").strip()
                if not line_str:
                    continue

                # Reset silence timer on any meaningful stdout
                last_progress_time = time.time()

                # Parse progress markers
                match = _PROGRESS_RE.search(line_str)
                if match:
                    val1 = int(match.group(1))
                    val2 = int(match.group(2)) if match.group(2) else None
                    msg = match.group(3).strip() or line_str

                    if val2 and val2 > 0:
                        calc_pct = int((val1 / val2) * 100)
                    else:
                        calc_pct = val1

                    current_progress = max(current_progress, min(100, calc_pct))
                    await self.report_progress(
                        job_id=job_id,
                        percent=current_progress,
                        message=msg,
                        status=JobStatus.RUNNING,
                    )

            # Wait for process exit
            returncode = await process.wait()
            await stderr_task

            # Resolve verified output paths on disk
            verified_outputs: list[str] = []
            for out_p in expected_outputs:
                p = Path(out_p)
                if p.exists() and p.stat().st_size > 0:
                    verified_outputs.append(str(p.as_posix()))

            if returncode == 0:
                await self.report_progress(
                    job_id=job_id,
                    percent=100,
                    message="Completed successfully",
                    status=JobStatus.SUCCEEDED,
                    output_paths=verified_outputs or expected_outputs,
                )
            else:
                err_detail = "\n".join(stderr_lines[-5:]) if stderr_lines else f"Exited with code {returncode}"
                await self.report_progress(
                    job_id=job_id,
                    percent=current_progress,
                    message=f"Failed with exit code {returncode}",
                    status=JobStatus.FAILED,
                    error=err_detail,
                )

        except asyncio.CancelledError:
            if process and process.returncode is None:
                kill_process_tree(process.pid)
            await self.report_progress(
                job_id=job_id,
                percent=0,
                message="Job cancelled",
                status=JobStatus.CANCELLED,
                error="Cancelled",
            )
        except Exception as exc:
            logger.error(f"Unexpected error in job {job_id}: {exc}", exc_info=True)
            if process and process.returncode is None:
                kill_process_tree(process.pid)
            await self.report_progress(
                job_id=job_id,
                percent=0,
                message=f"Job crashed: {exc}",
                status=JobStatus.FAILED,
                error=str(exc),
            )
        finally:
            self._active_pids.pop(job_id, None)
            self._active_tasks.pop(job_id, None)

    async def stream_job_events(
        self,
        job_id: str,
        last_event_id: int | None = None,
    ) -> AsyncGenerator[str, None]:
        """SSE event generator with Last-Event-ID reconnection replay."""
        queue: asyncio.Queue[JobProgressEvent] = asyncio.Queue()

        if job_id not in self._subscribers:
            self._subscribers[job_id] = set()
        self._subscribers[job_id].add(queue)

        try:
            # 1. Replay historical events from SQLite if last_event_id is specified
            historical = self.storage.get_events(job_id, after_id=last_event_id)
            for ev in historical:
                yield f"id: {ev.event_id}\nevent: job.progress\ndata: {ev.model_dump_json()}\n\n"

            # 2. Check if job is already terminal
            current_job = self.storage.get_job(job_id)
            if current_job and current_job.status in (
                JobStatus.SUCCEEDED,
                JobStatus.FAILED,
                JobStatus.CANCELLED,
                JobStatus.TIMED_OUT,
            ):
                # Send terminal event and close stream
                final_event = JobProgressEvent(
                    event_id=historical[-1].event_id if historical else 1,
                    job_id=job_id,
                    percent=current_job.progress,
                    message=current_job.message,
                    status=current_job.status,
                    timestamp=current_job.end_time or time.time(),
                    output_paths=current_job.output_paths,
                    error=current_job.error,
                )
                yield f"id: {final_event.event_id}\nevent: job.completed\ndata: {final_event.model_dump_json()}\n\n"
                return

            # 3. Stream live events
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    ev_name = "job.completed" if event.status in (
                        JobStatus.SUCCEEDED,
                        JobStatus.FAILED,
                        JobStatus.CANCELLED,
                        JobStatus.TIMED_OUT,
                    ) else "job.progress"
                    yield f"id: {event.event_id}\nevent: {ev_name}\ndata: {event.model_dump_json()}\n\n"
                    if event.status in (JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.TIMED_OUT):
                        break
                except asyncio.TimeoutError:
                    # SSE keepalive heartbeat
                    yield f": heartbeat\n\n"
        finally:
            if job_id in self._subscribers:
                self._subscribers[job_id].discard(queue)
                if not self._subscribers[job_id]:
                    del self._subscribers[job_id]
