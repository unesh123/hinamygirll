"""The autopilot scheduler must actually run work, and never fake it."""

from __future__ import annotations

import asyncio
import time

from hinaa_api.autopilot.contracts import Job, JobStatus, Schedule, ScheduleType, TaskTemplate
from hinaa_api.autopilot.governor import ResourceGovernor
from hinaa_api.autopilot.service import AutopilotService
from hinaa_api.autopilot.store import AutopilotStore
from hinaa_api.autopilot.worker import AutopilotScheduler, AutopilotWorker


class _Executor:
    def __init__(self):
        self.ran: list[str] = []

    def get_task(self, task_id):
        return {"task_id": task_id}

    def run_task(self, task_id):
        self.ran.append(task_id)
        return {"status": "COMPLETED"}


def _due_schedule(sid: str = "sch-run-1") -> Schedule:
    return Schedule(
        schedule_id=sid,
        tenant_id="t1",
        owner_user_id="u1",
        name="Run me",
        description="",
        schedule_type=ScheduleType.INTERVAL,
        task_template=TaskTemplate(goal="Health check"),
        interval_seconds=60,
        next_fire_time_utc=time.time() - 5,
    )


def _scheduler(executor=None) -> tuple[AutopilotStore, AutopilotScheduler]:
    store = AutopilotStore(db_path=":memory:")
    gov = ResourceGovernor()
    worker = AutopilotWorker("w1", store, gov, agent_service=executor)
    return store, AutopilotScheduler(store, gov, worker)


def test_a_fired_schedule_gets_its_job_executed():
    executor = _Executor()
    store, scheduler = _scheduler(executor)
    store.save_schedule(_due_schedule())
    assert asyncio.run(scheduler.tick_once()) == 1
    assert len(store.list_ready_jobs(time.time())) == 1

    assert asyncio.run(scheduler.drain_ready_jobs()) == 1

    jobs = store.list_jobs("t1")
    assert len(jobs) == 1
    assert jobs[0].status == JobStatus.COMPLETED
    assert jobs[0].attempt_count == 1
    assert executor.ran == [jobs[0].task_id]
    assert store.list_ready_jobs(time.time()) == []


def test_without_an_executor_a_generic_job_fails_instead_of_faking_success():
    store, scheduler = _scheduler(None)
    store.save_schedule(_due_schedule("sch-honest"))
    asyncio.run(scheduler.tick_once())
    asyncio.run(scheduler.drain_ready_jobs())
    job = store.list_jobs("t1")[0]
    assert job.status == JobStatus.FAILED
    assert "AUTOPILOT_EXECUTOR_NOT_CONNECTED" in (job.error_message or "")
    # Permanent: not re-queued for retry.
    assert store.list_ready_jobs(time.time() + 3600) == []


def test_a_job_is_executed_once():
    executor = _Executor()
    store, scheduler = _scheduler(executor)
    store.save_schedule(_due_schedule("sch-run-2"))
    asyncio.run(scheduler.tick_once())
    assert asyncio.run(scheduler.drain_ready_jobs()) == 1
    assert asyncio.run(scheduler.drain_ready_jobs()) == 0
    assert len(executor.ran) == 1
    assert store.list_jobs("t1")[0].status == JobStatus.COMPLETED


def test_future_jobs_wait():
    store, _ = _scheduler()
    store.save_job(
        Job(
            job_id="job-future",
            schedule_id=None,
            tenant_id="t1",
            owner_user_id="u1",
            task_id="tsk-future",
            status=JobStatus.READY,
            ancestry="root",
            scheduled_for_utc=time.time() + 3600,
        )
    )
    assert store.list_ready_jobs(time.time()) == []
    assert [j.job_id for j in store.list_ready_jobs(time.time() + 7200)] == ["job-future"]


def test_due_retries_are_picked_up():
    store, _ = _scheduler()
    store.save_job(
        Job(
            job_id="job-retry",
            schedule_id=None,
            tenant_id="t1",
            owner_user_id="u1",
            task_id="tsk-retry",
            status=JobStatus.RETRY_PENDING,
            ancestry="root",
            scheduled_for_utc=time.time() - 1,
        )
    )
    assert [j.job_id for j in store.list_ready_jobs(time.time())] == ["job-retry"]


def test_health_reports_a_stopped_scheduler_honestly():
    service = AutopilotService(db_path=":memory:")
    health = service.get_health()
    assert health["scheduler_alive"] is False
    assert health["worker_alive"] is False


def test_the_loop_runs_jobs_when_started_and_shuts_down_cleanly():
    executor = _Executor()
    store, scheduler = _scheduler(executor)
    scheduler.tick_interval_seconds = 0.05
    store.save_schedule(_due_schedule("sch-run-3"))

    async def go():
        scheduler.start()
        for _ in range(60):
            await asyncio.sleep(0.05)
            jobs = store.list_jobs("t1")
            if jobs and jobs[0].status == JobStatus.COMPLETED:
                break
        assert scheduler.is_alive
        await scheduler.shutdown()
        assert not scheduler.is_alive

    asyncio.run(go())
    assert store.list_jobs("t1")[0].status == JobStatus.COMPLETED
