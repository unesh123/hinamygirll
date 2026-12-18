"""Let Hina create and manage her own scheduled tasks from chat.

"Every morning at 8, summarise my open GitHub issues" becomes a durable
autopilot schedule whose runs go through the same agent loop as chat
(see autopilot/agent_bridge.py). The owner always comes from the run in flight
(policy.current_run_owner), never from model-written arguments, so one user's
chat cannot create, see or change another user's schedules.

schedule_create needs the owner's approval (a recurring task is a standing
commitment); listing is a read; pausing and resuming only touch the owner's
own schedules.
"""

from __future__ import annotations

from datetime import datetime, timezone as dt_timezone
from typing import Any, Literal, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from ..autopilot.contracts import ScheduleType
from ..autopilot.cron_parser import CronSyntaxError, ScheduleValidationError
from . import policy
from .registry import ToolDefinition, registry

TENANT = "default"
_state: dict[str, Any] = {"service": None, "settings": None}


def bind_autopilot_service(service: Any, settings: Any = None) -> None:
    """Called once at startup with the app's AutopilotService."""
    _state["service"], _state["settings"] = service, settings


def _service_and_owner():
    service, owner = _state["service"], policy.current_run_owner()
    if service is None:
        return None, None, {"status": "error", "error": "Scheduling is not available in this process."}
    if not owner:
        return None, None, {"status": "error", "error": "Schedules can only be managed from an authenticated agent run."}
    return service, owner, None


def _local(ts: Optional[float], tz: str) -> Optional[str]:
    if not ts:
        return None
    try:
        zone = ZoneInfo(tz)
    except Exception:
        zone = dt_timezone.utc
    return datetime.fromtimestamp(ts, zone).strftime("%Y-%m-%d %H:%M %Z")


def _view(schedule) -> dict[str, Any]:
    return {
        "scheduleId": schedule.schedule_id,
        "name": schedule.name,
        "goal": schedule.task_template.goal,
        "type": schedule.schedule_type.value,
        "cron": schedule.cron_expr,
        "intervalSeconds": schedule.interval_seconds,
        "timezone": schedule.timezone,
        "paused": schedule.is_paused,
        "runCount": schedule.run_count,
        "nextRun": _local(schedule.next_fire_time_utc, schedule.timezone),
    }


def _scheduler_note() -> Optional[str]:
    settings = _state["settings"]
    if settings is not None and not getattr(settings, "autopilot_scheduler_enabled", False):
        return "Saved, but the scheduler is off: set HINAA_AUTOPILOT_SCHEDULER_ENABLED=true for it to fire."
    return None


class ScheduleCreateParams(BaseModel):
    model_config = {"extra": "ignore"}
    name: str = Field(..., min_length=1, max_length=120)
    goal: str = Field(..., min_length=3, max_length=4000)
    cron: Optional[str] = Field(default=None, max_length=120)
    interval_minutes: Optional[int] = Field(default=None, ge=5, le=60 * 24 * 31)
    run_once_at: Optional[str] = Field(default=None, description="ISO time for a one-off run")
    timezone: str = Field(default="Asia/Kathmandu", max_length=64)
    max_runs: Optional[int] = Field(default=None, ge=1, le=10000)


async def schedule_create_handler(params: ScheduleCreateParams):
    service, owner, error = _service_and_owner()
    if error:
        return error
    given = [v is not None for v in (params.cron, params.interval_minutes, params.run_once_at)]
    if sum(given) != 1:
        return {"status": "error", "error": "Give exactly one of cron, interval_minutes or run_once_at."}
    kwargs: dict[str, Any] = {}
    if params.cron:
        stype, kwargs["cron_expr"] = ScheduleType.CRON, params.cron.strip()
    elif params.interval_minutes:
        stype, kwargs["interval_seconds"] = ScheduleType.INTERVAL, params.interval_minutes * 60
    else:
        try:
            moment = datetime.fromisoformat(params.run_once_at.replace("Z", "+00:00"))
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=ZoneInfo(params.timezone))
        except Exception:
            return {"status": "error", "error": f"Could not read run_once_at: {params.run_once_at!r}"}
        if moment.timestamp() <= datetime.now(dt_timezone.utc).timestamp():
            return {"status": "error", "error": "run_once_at is in the past."}
        # A one-shot is an interval that fires once at the requested moment.
        stype = ScheduleType.INTERVAL
        delay = int(moment.timestamp() - datetime.now(dt_timezone.utc).timestamp())
        kwargs["interval_seconds"] = max(delay, 60)
        kwargs["max_runs"] = 1
    try:
        schedule = service.create_schedule(
            tenant_id=TENANT, owner_user_id=owner, name=params.name, schedule_type=stype,
            goal=params.goal, timezone=params.timezone,
            max_runs=kwargs.pop("max_runs", params.max_runs), **kwargs,
        )
    except (CronSyntaxError, ScheduleValidationError, ValueError) as exc:
        return {"status": "error", "error": str(exc)}
    result = {"status": "success", "schedule": _view(schedule)}
    note = _scheduler_note()
    if note:
        result["note"] = note
    return result


class ScheduleListParams(BaseModel):
    model_config = {"extra": "ignore"}
    include_paused: bool = True


async def schedule_list_handler(params: ScheduleListParams):
    service, owner, error = _service_and_owner()
    if error:
        return error
    mine = [s for s in service.list_schedules(tenant_id=TENANT, include_paused=params.include_paused)
            if s.owner_user_id == owner]
    return {"status": "success", "schedules": [_view(s) for s in mine]}


class ScheduleChangeParams(BaseModel):
    model_config = {"extra": "ignore"}
    schedule_id: str = Field(..., max_length=80)
    action: Literal["pause", "resume"]


async def schedule_change_handler(params: ScheduleChangeParams):
    service, owner, error = _service_and_owner()
    if error:
        return error
    schedule = service.get_schedule(params.schedule_id)
    if schedule is None or schedule.owner_user_id != owner:
        return {"status": "error", "error": "No schedule with that id belongs to you."}
    ok = service.pause_schedule(params.schedule_id) if params.action == "pause" else service.resume_schedule(params.schedule_id)
    if not ok:
        return {"status": "error", "error": f"Could not {params.action} that schedule."}
    return {"status": "success", "schedule": _view(service.get_schedule(params.schedule_id))}


registry.register(ToolDefinition(
    name="schedule_create", display_name="Create Scheduled Task",
    description=(
        "Create a recurring or one-off task Hina runs on her own, through her normal agent loop. "
        "Use when the user asks for something 'every day/morning/Monday', 'every N hours' or 'at <time>'. "
        "Give exactly one of: cron (5 fields, e.g. '0 8 * * *' = 08:00 daily, '0 9 * * 1' = Mondays 09:00), "
        "interval_minutes (>=5), or run_once_at (ISO time). goal is the full instruction for each run, written "
        "so it makes sense with no chat history. Timezone defaults to Asia/Kathmandu. Needs the owner's approval."
    ),
    parameters={
        "name": {"type": "string", "description": "Short name, e.g. 'Morning GitHub summary'"},
        "goal": {"type": "string", "description": "Self-contained instruction for every run"},
        "cron": {"type": "string", "description": "5-field cron expression"},
        "interval_minutes": {"type": "integer", "description": "Repeat every N minutes (>=5)"},
        "run_once_at": {"type": "string", "description": "ISO date-time for a single run"},
        "timezone": {"type": "string", "description": "IANA timezone, default Asia/Kathmandu"},
        "max_runs": {"type": "integer", "description": "Stop after this many runs"},
    },
    required_parameters=["name", "goal"],
    requires_confirmation=True, risk_level="medium", risk_tier=2, audit_category="general",
    voice_aliases=["every morning", "schedule this", "remind and do", "automate this"],
), schedule_create_handler)

registry.register(ToolDefinition(
    name="schedule_list", display_name="List Scheduled Tasks",
    description="List the user's scheduled tasks with their next run time, pause state and run count.",
    parameters={"include_paused": {"type": "boolean", "description": "Include paused schedules (default true)"}},
    required_parameters=[], requires_confirmation=False, risk_level="low", risk_tier=1,
    is_read_only=True, voice_aliases=["my schedules", "what's scheduled"],
), schedule_list_handler)

registry.register(ToolDefinition(
    name="schedule_update", display_name="Pause or Resume Scheduled Task",
    description="Pause or resume one of the user's scheduled tasks by schedule_id (from schedule_list).",
    parameters={
        "schedule_id": {"type": "string", "description": "Id from schedule_list"},
        "action": {"type": "string", "description": "pause or resume"},
    },
    required_parameters=["schedule_id", "action"], requires_confirmation=False, risk_level="low", risk_tier=2,
    voice_aliases=["pause schedule", "stop the daily task", "resume schedule"],
), schedule_change_handler)
