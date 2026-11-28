import asyncio
import os
import sys
import time
from pathlib import Path
import pytest
import psutil

from hinaa_api.jobs.models import JobProgressEvent, JobRecord, JobStatus
from hinaa_api.jobs.storage import JobStorage
from hinaa_api.jobs.manager import JobManager, kill_process_tree


@pytest.mark.asyncio
async def test_job_storage_persistence_survives_restart(tmp_path):
    """Test that jobs and events persist in SQLite and survive restarts."""
    db_file = tmp_path / "jobs.db"
    storage1 = JobStorage(db_file)

    job1 = JobRecord(
        job_id="job_test_001",
        tool_name="test_tool",
        status=JobStatus.RUNNING,
        progress=25,
        message="Running stage 1",
        parameters={"topic": "quantum"},
    )
    storage1.save_job(job1)

    ev1 = JobProgressEvent(
        event_id=0,
        job_id="job_test_001",
        percent=25,
        message="Running stage 1",
        status=JobStatus.RUNNING,
    )
    ev_id = storage1.save_event(ev1)
    assert ev_id > 0

    # Simulate restart with a new storage instance pointing to same SQLite database
    storage2 = JobStorage(db_file)
    restored = storage2.get_job("job_test_001")
    assert restored is not None
    assert restored.job_id == "job_test_001"
    assert restored.progress == 25
    assert restored.parameters.get("topic") == "quantum"

    events = storage2.get_events("job_test_001")
    assert len(events) == 1
    assert events[0].percent == 25
    assert events[0].message == "Running stage 1"

    # Test startup reconciliation
    reconciled = storage2.reconcile_on_startup()
    assert reconciled == 1
    after_reconcile = storage2.get_job("job_test_001")
    assert after_reconcile.status == JobStatus.INTERRUPTED
    assert "restart" in (after_reconcile.error or "")


@pytest.mark.asyncio
async def test_job_real_progress_parsing_and_events(tmp_path):
    """Test that PROGRESS lines from stdout are parsed and streamed as events."""
    db_file = tmp_path / "jobs.db"
    manager = JobManager(db_file)

    script = tmp_path / "progress_script.py"
    script.write_text(
        "import sys, time\n"
        "print('PROGRESS 20% Initializing models...', flush=True)\n"
        "time.sleep(0.2)\n"
        "print('PROGRESS 60/100 Processing tensors...', flush=True)\n"
        "time.sleep(0.2)\n"
        "print('PROGRESS 100% Completed successfully!', flush=True)\n"
    )

    cmd = [sys.executable, str(script)]
    job = await manager.run_command_job(
        tool_name="test_progress",
        cmd=cmd,
        hard_timeout_seconds=30.0,
        silence_kill_seconds=10.0,
    )

    task = manager._active_tasks.get(job.job_id)
    assert task is not None
    await task

    final_job = manager.get_job(job.job_id)
    assert final_job is not None
    assert final_job.status == JobStatus.SUCCEEDED
    assert final_job.progress == 100

    events = manager.storage.get_events(job.job_id)
    assert len(events) >= 3
    percents = [e.percent for e in events]
    assert 20 in percents
    assert 60 in percents
    assert 100 in percents


@pytest.mark.asyncio
async def test_job_hung_tool_killed_on_silence_timeout(tmp_path):
    """Test that a hung tool with no progress output is killed after silence timeout."""
    db_file = tmp_path / "jobs.db"
    manager = JobManager(db_file)

    script = tmp_path / "hung_script.py"
    script.write_text(
        "import sys, time\n"
        "print('Starting and freezing...', flush=True)\n"
        "while True:\n"
        "    time.sleep(1)\n"
    )

    cmd = [sys.executable, str(script)]
    job = await manager.run_command_job(
        tool_name="test_hung",
        cmd=cmd,
        hard_timeout_seconds=30.0,
        silence_kill_seconds=2.0,  # Fast 2s silence timeout for unit test
    )

    task = manager._active_tasks.get(job.job_id)
    assert task is not None
    await task

    final_job = manager.get_job(job.job_id)
    assert final_job is not None
    assert final_job.status == JobStatus.TIMED_OUT
    assert "silence" in (final_job.error or "").lower()

    # Verify process tree is dead
    if final_job.pid:
        assert not psutil.pid_exists(final_job.pid)


@pytest.mark.asyncio
async def test_job_cancel_kills_process_tree(tmp_path):
    """Test that cancel_job kills the process and all child processes recursively."""
    db_file = tmp_path / "jobs.db"
    manager = JobManager(db_file)

    # Parent script spawns a child process and both wait
    script = tmp_path / "parent_child.py"
    script.write_text(
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "print(f'PROGRESS 10% Spawned child PID {child.pid}', flush=True)\n"
        "child.wait()\n"
    )

    cmd = [sys.executable, str(script)]
    job = await manager.run_command_job(
        tool_name="test_cancel",
        cmd=cmd,
        hard_timeout_seconds=60.0,
        silence_kill_seconds=30.0,
    )

    # Wait for process to spawn
    await asyncio.sleep(0.8)
    assert job.job_id in manager._active_pids
    parent_pid = manager._active_pids[job.job_id]

    # Find child PIDs
    parent_proc = psutil.Process(parent_pid)
    children = parent_proc.children(recursive=True)

    # Cancel the job
    ok = await manager.cancel_job(job.job_id)
    assert ok is True

    await asyncio.sleep(0.3)
    final_job = manager.get_job(job.job_id)
    assert final_job is not None
    assert final_job.status == JobStatus.CANCELLED

    # Verify parent and all children are terminated
    assert not psutil.pid_exists(parent_pid)
    for c in children:
        assert not psutil.pid_exists(c.pid)


@pytest.mark.asyncio
async def test_job_sse_reconnection_and_fastapi_endpoints(client, tmp_path, monkeypatch):
    """Test GET /v1/jobs/{id}, SSE reconnect with Last-Event-ID, and cancel endpoint."""
    from hinaa_api.jobs.manager import JobManager

    db_file = tmp_path / "api_jobs.db"
    manager = JobManager(db_file)
    monkeypatch.setattr(JobManager, "get_instance", classmethod(lambda cls: manager))

    script = tmp_path / "api_script.py"
    script.write_text(
        "import sys, time\n"
        "print('PROGRESS 25% Stage A', flush=True)\n"
        "time.sleep(0.1)\n"
        "print('PROGRESS 75% Stage B', flush=True)\n"
        "time.sleep(0.1)\n"
        "print('PROGRESS 100% Done', flush=True)\n"
    )

    cmd = [sys.executable, str(script)]
    job = await manager.run_command_job("test_api", cmd)
    task = manager._active_tasks.get(job.job_id)
    await task

    # 1. GET /v1/jobs/{id}
    res = client.get(f"/v1/jobs/{job.job_id}")
    assert res.status_code == 200
    data = res.json()
    assert data["job_id"] == job.job_id
    assert data["status"] == "succeeded"
    assert data["progress"] == 100

    # 2. Reconnect SSE with Last-Event-ID
    res_sse = client.get(f"/v1/jobs/{job.job_id}/events", headers={"Last-Event-ID": "1"})
    assert res_sse.status_code == 200
    assert "text/event-stream" in res_sse.headers["content-type"]
    text = res_sse.text
    assert "job.completed" in text or "job.progress" in text

    # 3. Cancel non-existent
    res_bad = client.post("/v1/jobs/job_missing_xyz/cancel")
    assert res_bad.status_code == 404
