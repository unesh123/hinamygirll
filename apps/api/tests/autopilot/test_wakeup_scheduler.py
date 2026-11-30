"""Tests for P29 durable wake-ups: bounds, per-run limit, JSON safety, worker kill + restart recovery."""

from __future__ import annotations

from pathlib import Path

import pytest

from hinaa_api.autopilot.service import AutopilotService
from hinaa_api.errors import HinaaError
from hinaa_api.harness.loop_tools import validate_action
from hinaa_api.harness.tool_surface import build_surface


def test_wakeup_enforces_min_5m_max_30d_and_json_serializable(tmp_path: Path) -> None:
    svc = AutopilotService(db_path=str(tmp_path / "wakeups_bounds.db"))

    with pytest.raises(HinaaError) as too_short:
        svc.schedule_wakeup(run_id="run_short", delay_seconds=60, resume_goal="Too fast")
    assert too_short.value.code == "WAKEUP_BOUNDS_ERROR"

    with pytest.raises(HinaaError) as too_long:
        svc.schedule_wakeup(run_id="run_long", delay_seconds=31 * 86400, resume_goal="Too far")
    assert too_long.value.code == "WAKEUP_BOUNDS_ERROR"

    with pytest.raises(HinaaError) as bad_payload:
        svc.schedule_wakeup(
            run_id="run_closure",
            delay_seconds=300,
            resume_goal="Non-JSON closure",
            resume_payload={"cb": lambda x: x + 1},
        )
    assert bad_payload.value.code == "WAKEUP_PAYLOAD_NOT_SERIALIZABLE"


def test_wakeup_max_one_pending_per_run_and_cancel_unlocks(tmp_path: Path) -> None:
    svc = AutopilotService(db_path=str(tmp_path / "wakeups_limit.db"))
    first = svc.schedule_wakeup(
        run_id="run_alpha",
        delay_seconds=300,
        resume_goal="Check downstream asset export",
        resume_payload={"clip_id": "clip-1"},
        now_utc=1_000_000.0,
    )
    assert first["status"] == "PENDING"

    with pytest.raises(HinaaError) as dup:
        svc.schedule_wakeup(
            run_id="run_alpha",
            delay_seconds=600,
            resume_goal="Second pending blocked",
            now_utc=1_000_005.0,
        )
    assert dup.value.code == "WAKEUP_LIMIT_EXCEEDED"

    # Separate run_id works concurrently
    other = svc.schedule_wakeup(run_id="run_beta", delay_seconds=300, resume_goal="Parallel run")
    assert len(svc.list_wakeups(status="PENDING")) == 2
    assert other["run_id"] == "run_beta"

    # Cancelling run_alpha unlocks scheduling a replacement wake-up
    assert svc.cancel_wakeup(first["wakeup_id"]) is True
    replacement = svc.schedule_wakeup(
        run_id="run_alpha",
        delay_seconds=300,
        resume_goal="Replacement wake-up",
    )
    assert replacement["wakeup_id"] != first["wakeup_id"]


@pytest.mark.asyncio
async def test_wakeup_survives_worker_kill_and_resumes_after_restart(tmp_path: Path) -> None:
    db_file = tmp_path / "durable_wakeups.db"
    t0 = 1_700_000_000.0

    # Process/Worker 1 schedules a durable wake-up and then crashes / is killed mid-wait
    svc1 = AutopilotService(db_path=str(db_file))
    scheduled = svc1.schedule_wakeup(
        run_id="run_restart_check",
        delay_seconds=300,
        resume_goal="Resume beat-synced export verification",
        resume_payload={"phase": "export_zip", "artifact": "render_15s.mp4", "attempt": 2},
        now_utc=t0,
    )
    svc1.scheduler.start()
    early_fired = await svc1.scheduler.tick_once(now_utc=t0 + 100.0)
    assert early_fired == 0

    # Kill worker/scheduler mid-wait
    svc1.scheduler.stop()
    del svc1

    # Fresh Process/Worker 2 boots cleanly against the exact same SQLite DB
    svc2 = AutopilotService(db_path=str(db_file))
    recovered_pending = svc2.list_wakeups(run_id="run_restart_check", status="PENDING")
    assert len(recovered_pending) == 1
    assert recovered_pending[0]["wakeup_id"] == scheduled["wakeup_id"]
    assert recovered_pending[0]["resume_payload"] == {
        "phase": "export_zip",
        "artifact": "render_15s.mp4",
        "attempt": 2,
    }

    # Advance past fire_at_utc (+305s) on restarted worker -> fires exactly once
    fired_count = await svc2.scheduler.tick_once(now_utc=t0 + 305.0)
    assert fired_count == 1

    # Second tick must NOT double-fire
    second_tick = await svc2.scheduler.tick_once(now_utc=t0 + 310.0)
    assert second_tick == 0

    after = svc2.list_wakeups(run_id="run_restart_check")
    assert len(after) == 1
    assert after[0]["status"] == "FIRED"
    assert after[0]["fired_job_id"] is not None

    job = svc2.get_job(after[0]["fired_job_id"])
    assert job is not None
    assert job.metadata["run_id"] == "run_restart_check"
    assert job.metadata["resume_payload"]["artifact"] == "render_15s.mp4"

    events = svc2.get_events("default")
    assert any(e.event_type == "wakeup.fired" and e.payload["wakeup_id"] == scheduled["wakeup_id"] for e in events)


def test_wakeup_tools_on_runtime_a_surface_and_rejected_when_unwired() -> None:
    surface = {s.name: s for s in build_surface()}
    for name in ("schedule_wakeup", "list_wakeups", "cancel_wakeup"):
        assert name in surface

    spec, parsed, err = validate_action(
        {
            "type": "schedule_wakeup",
            "run_id": "r1",
            "delay_seconds": 300,
            "resume_goal": "Check export",
            "confirm": True,
        },
        surface=surface,
    )
    assert err is None and spec is not None and parsed is not None

    unwired = {s.name: s for s in build_surface(enabled={"read_file"})}
    bad_spec, _, bad_err = validate_action(
        {"type": "schedule_wakeup", "run_id": "r1", "delay_seconds": 300, "resume_goal": "Check", "confirm": True},
        surface=unwired,
    )
    assert bad_spec is None and bad_err and "unknown action type" in bad_err
