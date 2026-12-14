"""The autopilot scheduler must actually run work, not just mark schedules fired."""

from __future__ import annotations

import asyncio
import time

from hinaa_api.autopilot.contracts import JobStatus, Schedule, ScheduleType, TaskTemplate
from hinaa_api.autopilot.governor import ResourceGovernor
from hinaa_api.autopilot.service import AutopilotService
from hinaa_api.autopilot.store import AutopilotStore
from hinaa_api.autopilot.worker import AutopilotScheduler, AutopilotWorker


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


def _scheduler() -> tuple[AutopilotStore, AutopilotScheduler]:
    store = AutopilotStore(db_path=":memory:")
    gov = ResourceGovernor()
    worker = AutopilotWorker("w1", store, gov)
    return store, AutopilotScheduler(store, gov, worker)


def test_a_fired_schedule_gets_its_job_executed():
    store, scheduler = _scheduler()
    store.save_schedule(_due_schedule())
    assert asyncio.run(scheduler.tick_once()) == 1
    assert len(store.list_ready_jobs(time.time())) == 1

    assert asyncio.run(scheduler.drain_ready_jobs()) == 1

    jobs = store.list_jobs("t1")
    assert len(jobs) == 1
    assert jobs[0].status != JobStatus.READY
    assert jobs[0].attempt_count == 1
    assert store.list_ready_jobs(time.time()) == []


def test_a_job_is_executed_once():
    store, scheduler = _scheduler()
    store.save_schedule(_due_schedule("sch-run-2"))
    asyncio.run(scheduler.tick_once())
    assert asyncio.run(scheduler.drain_ready_jobs()) == 1
    assert asyncio.run(scheduler.drain_ready_jobs()) == 0


def test_future_jobs_wait():
    store, _ = _scheduler()
    assert store.list_ready_jobs(time.time() - 3600) == []


def test_health_reports_a_stopped_scheduler_honestly():
    service = AutopilotService(db_path=":memory:")
    health = service.get_health()
    assert health["scheduler_alive"] is False
    assert health["worker_alive"] is False
    assert health["status"] == "SCHEDULER_STOPPED"


def test_the_loop_runs_jobs_when_started():
    store, scheduler = _scheduler()
    scheduler.tick_interval_seconds = 0.05
    store.save_schedule(_due_schedule("sch-run-3"))

    async def go():
        scheduler.start()
        try:
            for _ in range(60):
                await asyncio.sleep(0.05)
                jobs = store.list_jobs("t1")
                if jobs and jobs[0].status != JobStatus.READY:
                    break
            assert scheduler.is_alive
        finally:
            scheduler.stop()

    asyncio.run(go())
    jobs = store.list_jobs("t1")
    assert jobs and jobs[0].status != JobStatus.READY
