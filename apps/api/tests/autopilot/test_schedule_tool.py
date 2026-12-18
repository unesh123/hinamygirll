"""Hina can schedule her own work from chat, and only ever for the run's owner."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from hinaa_api.autopilot.service import AutopilotService
from hinaa_api.tools import policy, schedule_tool
from hinaa_api.tools.schedule_tool import (
    ScheduleChangeParams,
    ScheduleCreateParams,
    ScheduleListParams,
    schedule_change_handler,
    schedule_create_handler,
    schedule_list_handler,
)


@pytest.fixture
def service(tmp_path):
    svc = AutopilotService(db_path=str(tmp_path / "ap.db"))
    schedule_tool.bind_autopilot_service(svc, SimpleNamespace(autopilot_scheduler_enabled=True))
    yield svc
    schedule_tool.bind_autopilot_service(None, None)


def as_owner(owner, coro_fn, params):
    async def run():
        token = policy.set_run_owner(owner)
        try:
            return await coro_fn(params)
        finally:
            policy.reset_run_owner(token)
    return asyncio.run(run())


def test_daily_cron_schedule_is_created_for_the_run_owner(service):
    result = as_owner("u1", schedule_create_handler, ScheduleCreateParams(
        name="Morning GitHub summary", goal="Summarise my open GitHub issues", cron="0 8 * * *"))
    assert result["status"] == "success", result
    view = result["schedule"]
    assert view["type"] == "CRON" and view["cron"] == "0 8 * * *" and view["timezone"] == "Asia/Kathmandu"
    assert view["nextRun"].endswith(("+0545", "NPT")) or "08:00" in view["nextRun"]
    stored = service.get_schedule(view["scheduleId"])
    assert stored.owner_user_id == "u1" and stored.task_template.goal == "Summarise my open GitHub issues"
    assert "note" not in result


def test_model_cannot_pick_another_owner(service):
    params = ScheduleCreateParams.model_validate(
        {"name": "x", "goal": "do it", "interval_minutes": 60, "userId": "victim", "owner_user_id": "victim"})
    result = as_owner("u1", schedule_create_handler, params)
    assert service.get_schedule(result["schedule"]["scheduleId"]).owner_user_id == "u1"


def test_without_an_authenticated_run_nothing_is_created(service):
    result = asyncio.run(schedule_create_handler(ScheduleCreateParams(name="x", goal="do it", interval_minutes=60)))
    assert result["status"] == "error" and "authenticated" in result["error"]
    assert service.list_schedules("default") == []


def test_exactly_one_timing_is_required(service):
    both = as_owner("u1", schedule_create_handler, ScheduleCreateParams(
        name="x", goal="do it", cron="0 8 * * *", interval_minutes=30))
    none = as_owner("u1", schedule_create_handler, ScheduleCreateParams(name="x", goal="do it"))
    assert both["status"] == none["status"] == "error"


def test_bad_cron_is_explained_not_saved(service):
    result = as_owner("u1", schedule_create_handler, ScheduleCreateParams(name="x", goal="do it", cron="99 * *"))
    assert result["status"] == "error"
    assert service.list_schedules("default") == []


def test_one_off_runs_once(service):
    when = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    result = as_owner("u1", schedule_create_handler, ScheduleCreateParams(name="x", goal="do it", run_once_at=when))
    assert result["status"] == "success"
    assert service.get_schedule(result["schedule"]["scheduleId"]).max_runs == 1


def test_past_one_off_is_refused(service):
    when = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    result = as_owner("u1", schedule_create_handler, ScheduleCreateParams(name="x", goal="do it", run_once_at=when))
    assert result["status"] == "error" and "past" in result["error"]


def test_list_and_pause_only_see_the_owners_schedules(service):
    mine = as_owner("u1", schedule_create_handler, ScheduleCreateParams(name="mine", goal="check mine", interval_minutes=60))
    theirs = as_owner("u2", schedule_create_handler, ScheduleCreateParams(name="theirs", goal="check theirs", interval_minutes=60))
    listed = as_owner("u1", schedule_list_handler, ScheduleListParams())
    assert [s["name"] for s in listed["schedules"]] == ["mine"]

    blocked = as_owner("u1", schedule_change_handler, ScheduleChangeParams(
        schedule_id=theirs["schedule"]["scheduleId"], action="pause"))
    assert blocked["status"] == "error"
    assert service.get_schedule(theirs["schedule"]["scheduleId"]).is_paused is False

    paused = as_owner("u1", schedule_change_handler, ScheduleChangeParams(
        schedule_id=mine["schedule"]["scheduleId"], action="pause"))
    assert paused["status"] == "success" and paused["schedule"]["paused"] is True


def test_disabled_scheduler_is_reported_honestly(service):
    schedule_tool.bind_autopilot_service(service, SimpleNamespace(autopilot_scheduler_enabled=False))
    result = as_owner("u1", schedule_create_handler, ScheduleCreateParams(name="x", goal="do it", interval_minutes=60))
    assert "HINAA_AUTOPILOT_SCHEDULER_ENABLED" in result["note"]


def test_create_needs_approval_but_pause_and_list_do_not():
    from hinaa_api.agent.tool_execution import classify

    settings = SimpleNamespace()
    assert classify("schedule_create", {"name": "x", "goal": "y"}, settings)[0] == "privileged"
    assert classify("schedule_list", {}, settings)[0] == "read"
    assert classify("schedule_update", {"schedule_id": "s", "action": "pause"}, settings)[0] == "write_local"


def test_app_binds_the_schedule_tools_to_its_autopilot(client):
    assert schedule_tool._state["service"] is client.app.state.autopilot_service
