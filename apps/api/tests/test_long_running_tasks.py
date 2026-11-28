import shutil
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from hinaa_api.cognitive.long_running_tasks import (
    AutonomousTaskStatus,
    LongRunningTaskManager,
    get_long_running_task_manager,
)
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app


def test_long_running_task_filesystem_lifecycle():
    temp_dir = tempfile.mkdtemp()
    try:
        mgr = LongRunningTaskManager(workspace_root=temp_dir)

        # 1. Initialize Task
        task = mgr.initialize_task(
            title="Refactor Storage Subsystem",
            objective="Migrate from JSON store to indexed SQLite database with transactions",
            milestones=["Schema migration", "DAO implementation", "Integration verification"],
        )
        assert task.status == AutonomousTaskStatus.RUNNING
        assert len(task.milestones) == 3

        task_p = Path(task.task_dir)
        assert (task_p / "PLAN.md").exists()
        assert (task_p / "PROGRESS.md").exists()
        assert (task_p / "DECISIONS.md").exists()
        assert (task_p / "NEXT.md").exists()

        # 2. Record Milestone 1
        res_m1 = mgr.record_milestone_progress(
            task.task_id,
            milestone_index=1,
            proof="Ran migration script; 0 errors.",
        )
        assert res_m1 is True
        plan_text = (task_p / "PLAN.md").read_text(encoding="utf-8")
        assert "1. [x]" in plan_text
        assert "2. [ ]" in plan_text

        # 3. Record architectural decision
        res_dec = mgr.record_decision(
            task.task_id,
            title="Use SQLite WAL mode",
            rationale="Enables concurrent non-blocking reads during long background writes",
        )
        assert res_dec is True
        dec_text = (task_p / "DECISIONS.md").read_text(encoding="utf-8")
        assert "Use SQLite WAL mode" in dec_text

        # 4. Context handoff summary
        handoff = mgr.create_handoff_summary(task.task_id)
        assert handoff["task_id"] == task.task_id
        assert handoff["verified_milestones"] == "1/3"
        assert handoff["context_reset_ready"] is True

        # 5. Complete remaining milestones
        mgr.record_milestone_progress(task.task_id, 2, proof="DAO passes unit tests")
        mgr.record_milestone_progress(task.task_id, 3, proof="Full integration tests 100% pass")
        assert task.status == AutonomousTaskStatus.COMPLETED
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_autonomous_tasks_api_endpoints():
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=".",
    )
    app = create_app(settings)
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    # 1. Unauthenticated request rejected
    r_unauth = client.post("/v1/tasks/autonomous", json={"objective": "Test"})
    assert r_unauth.status_code == 401

    # 2. Initialize task via POST /v1/tasks/autonomous
    r_init = client.post(
        "/v1/tasks/autonomous",
        headers=headers,
        json={
            "title": "Autonomous Overnight Verification",
            "objective": "Verify 26 phases of HINA OS master roadmap",
            "milestones": ["Audit foundation", "Verify cognition", "Build UI"],
            "max_hours": 12.0,
        },
    )
    assert r_init.status_code == 200
    task_data = r_init.json()["task"]
    task_id = task_data["task_id"]
    assert task_data["title"] == "Autonomous Overnight Verification"

    # 3. Query task via GET /v1/tasks/autonomous/{task_id}
    r_get = client.get(f"/v1/tasks/autonomous/{task_id}", headers=headers)
    assert r_get.status_code == 200
    assert r_get.json()["task"]["task_id"] == task_id

    # 4. Record milestone via POST /v1/tasks/autonomous/{task_id}/milestone
    r_mile = client.post(
        f"/v1/tasks/autonomous/{task_id}/milestone",
        headers=headers,
        json={
            "milestone_index": 1,
            "proof": "Phases 1-14 verified with pytest + tsc",
            "status": "verified",
        },
    )
    assert r_mile.status_code == 200
    assert r_mile.json()["recorded"] is True

    # 5. Record decision via POST /v1/tasks/autonomous/{task_id}/decision
    r_dec = client.post(
        f"/v1/tasks/autonomous/{task_id}/decision",
        headers=headers,
        json={
            "title": "Use Antigravity ActivityTimeline stream",
            "rationale": "Matches user's exact dark monospace prompt UI specifications",
        },
    )
    assert r_dec.status_code == 200
    assert r_dec.json()["recorded"] is True

    # 6. Generate handoff summary via POST /v1/tasks/autonomous/{task_id}/handoff
    r_hand = client.post(f"/v1/tasks/autonomous/{task_id}/handoff", headers=headers)
    assert r_hand.status_code == 200
    assert r_hand.json()["handoff"]["context_reset_ready"] is True
