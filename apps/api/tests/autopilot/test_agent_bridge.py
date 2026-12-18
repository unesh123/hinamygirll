"""A scheduled goal must run through Hina's real agent loop, never fake it."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

from hinaa_api.autopilot.agent_bridge import ChatLoopGoalRunner
from hinaa_api.autopilot.contracts import JobStatus, Schedule, ScheduleType, TaskTemplate
from hinaa_api.autopilot.governor import ResourceGovernor
from hinaa_api.autopilot.store import AutopilotStore
from hinaa_api.autopilot.worker import AutopilotScheduler, AutopilotWorker


class _Store:
    def __init__(self, statuses):
        self.statuses = list(statuses)
        self.current = "queued"

    def get(self, owner, run_id):
        if self.statuses:
            self.current = self.statuses.pop(0)
        return {"status": self.current}


class _ChatLoop:
    def __init__(self, statuses, final_plan=None):
        self.store = _Store(statuses)
        self.started = []
        self.cancelled = []
        self.final_plan = final_plan

    def start(self, request, owner, host, budget):
        self.started.append((request, owner, host, budget))
        return "run_chat_" + request.clientRequestId

    def state(self, run_id, owner):
        return {"finalPlan": self.final_plan}

    def cancel(self, run_id, owner):
        self.cancelled.append((run_id, owner))


SETTINGS = SimpleNamespace(
    agent_max_steps=6, agent_run_timeout_seconds=60, agent_default_max_cost_usd=0.5, provider_mode="mock"
)


def _schedule(sid="sch-agent-1", goal="Summarise open GitHub issues"):
    return Schedule(
        schedule_id=sid,
        tenant_id="t1",
        owner_user_id="u1",
        name="Morning summary",
        description="",
        schedule_type=ScheduleType.INTERVAL,
        task_template=TaskTemplate(goal=goal),
        interval_seconds=3600,
        next_fire_time_utc=time.time() - 5,
    )


def _run_once(chat_loop, schedule=None, **runner_kwargs):
    store = AutopilotStore(db_path=":memory:")
    gov = ResourceGovernor()
    runner = ChatLoopGoalRunner(chat_loop, SETTINGS, poll_seconds=0, **runner_kwargs)
    worker = AutopilotWorker("w1", store, gov, goal_runner=runner)
    scheduler = AutopilotScheduler(store, gov, worker)
    store.save_schedule(schedule or _schedule())
    asyncio.run(scheduler.tick_once())
    asyncio.run(scheduler.drain_ready_jobs())
    return store, store.list_jobs("t1")[0]


def test_scheduled_goal_runs_through_the_chat_agent_and_completes():
    loop = _ChatLoop(["running", "succeeded"], final_plan={"text": "3 issues open, 1 urgent."})
    store, job = _run_once(loop)

    assert job.status == JobStatus.COMPLETED
    request, owner, host, budget = loop.started[0]
    assert owner == "u1" and host is None
    assert request.text == "Summarise open GitHub issues"
    assert request.agentMode is True and request.responseMode == "automation"
    assert request.userId == "u1"
    assert budget.maxSteps == 6 and budget.maxCostUsd == 0.5
    assert job.artifacts[0]["run_id"].startswith("run_chat_ap-")
    assert job.artifacts[0]["summary"] == "3 issues open, 1 urgent."


def test_retry_reuses_the_same_client_request_id():
    loop = _ChatLoop(["succeeded"])
    _, job = _run_once(loop)
    assert loop.started[0][0].clientRequestId == "ap-" + job.job_id


def test_a_step_needing_approval_parks_the_job_and_notifies_instead_of_running():
    loop = _ChatLoop(["running", "waiting_approval"])
    store, job = _run_once(loop)

    assert job.status == JobStatus.WAITING_APPROVAL
    assert job.artifacts[0]["run_id"]
    # Not re-queued: the owner approves in chat, the job does not loop.
    assert store.list_ready_jobs(time.time() + 3600) == []
    notes = store.list_notifications("t1", "u1")
    assert any(n.event_type == "job.waiting_approval" and n.job_id == job.job_id for n in notes)


def test_a_failed_agent_run_fails_the_job_and_is_retried():
    loop = _ChatLoop(["failed"])
    store, job = _run_once(loop)
    assert job.status == JobStatus.RETRY_PENDING
    assert "AUTOPILOT_RUN_FAILED" in (job.error_message or "")


def test_a_run_that_never_finishes_is_cancelled_at_the_deadline():
    loop = _ChatLoop([])  # stays "queued"
    store, job = _run_once(loop, timeout_seconds=0)
    assert loop.cancelled and loop.cancelled[0][1] == "u1"
    assert job.status in {JobStatus.RETRY_PENDING, JobStatus.FAILED}
    assert "AUTOPILOT_RUN_TIMEOUT" in (job.error_message or "")


def test_runner_refuses_a_job_without_goal_text():
    loop = _ChatLoop(["succeeded"])
    runner = ChatLoopGoalRunner(loop, SETTINGS, poll_seconds=0)
    job = SimpleNamespace(metadata={"goal": "   "}, owner_user_id="u1", job_id="job-1", schedule_id=None)
    result = asyncio.run(runner.run_goal(job))
    assert result["status"] == "FAILED" and "AUTOPILOT_GOAL_MISSING" in result["error"]
    assert loop.started == []


def test_session_id_is_sanitised_for_the_turn_request_pattern():
    loop = _ChatLoop(["succeeded"])
    runner = ChatLoopGoalRunner(loop, SETTINGS, poll_seconds=0)
    job = SimpleNamespace(metadata={"goal": "hi"}, owner_user_id="u1", job_id="job:1/x", schedule_id="sch 1:a")
    asyncio.run(runner.run_goal(job))
    request = loop.started[0][0]
    assert request.sessionId == "autopilot-sch-1-a"
    assert request.clientRequestId == "ap-job-1-x"


def test_the_app_wires_autopilot_to_the_chat_agent(client):
    service = client.app.state.autopilot_service
    runner = service.worker.goal_runner
    assert isinstance(runner, ChatLoopGoalRunner)
    assert runner.chat_loop is client.app.state.chat_loop
