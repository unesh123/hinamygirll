import pytest
from fastapi.testclient import TestClient

from hinaa_api.cognitive.event_bus import (
    EngineEvent,
    EventBus,
    get_event_bus,
)
from hinaa_api.cognitive.unified_orchestrator import (
    TaskStatus,
    UnifiedTaskOrchestrator,
    get_task_orchestrator,
)
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app


def test_event_bus_pub_sub_and_wildcards():
    bus = EventBus(max_history=50)
    received = []

    def handle_tool_event(e: EngineEvent):
        received.append(e)

    # Subscribe to tool.* pattern
    bus.subscribe("tool.*", handle_tool_event)

    # 1. Publish tool.call
    e1 = bus.publish(
        event_type="tool.call",
        run_id="run_101",
        payload={"tool": "read_file", "path": "test.txt"},
    )
    assert len(received) == 1
    assert received[0].event_type == "tool.call"

    # 2. Publish run.started (should not match tool.*)
    bus.publish(event_type="run.started", run_id="run_101", payload={"goal": "test"})
    assert len(received) == 1

    # 3. Publish tool.result (matches tool.*)
    bus.publish(event_type="tool.result", run_id="run_101", payload={"lines": 20})
    assert len(received) == 2

    # Query history
    evs = bus.get_events(run_id="run_101")
    assert len(evs) == 3

    tool_evs = bus.get_events(event_prefix="tool.")
    assert len(tool_evs) == 2


def test_unified_task_orchestrator_lifecycle():
    orch = UnifiedTaskOrchestrator()

    # 1. Create task with deep reasoning effort
    task = orch.create_task(
        goal="Synthesize robust authentication middleware",
        reasoning_effort="deep",
        session_id="sess_core_001",
        budget_tokens=50_000,
    )
    assert task.status == TaskStatus.RUNNING
    assert task.reasoning_effort == "deep"

    # 2. Add steps
    s1 = orch.add_step(
        task.task_id,
        title="Analyze existing bridge auth",
        tool_name="read_file",
        parameters={"path": "auth.py"},
    )
    assert s1.title == "Analyze existing bridge auth"

    # 3. Update step to completed
    updated = orch.update_step(
        task.task_id,
        step_id=s1.step_id,
        status="completed",
        result={"found": True},
        duration_ms=45.0,
    )
    assert updated is True

    # 4. Pause task
    paused = orch.pause_task(task.task_id, reason="Hold for user input")
    assert paused is True
    assert orch.get_task(task.task_id).status == TaskStatus.PAUSED

    # 5. Resume task with redirected guidance
    resumed = orch.resume_task(
        task.task_id,
        redirection="Skip database migration, use existing schema",
    )
    assert resumed is True
    assert orch.get_task(task.task_id).status == TaskStatus.RUNNING
    assert orch.get_task(task.task_id).redirection == "Skip database migration, use existing schema"

    # 6. Attach artifact
    art = orch.attach_artifact(
        task.task_id,
        artifact_type="document",
        title="Security Architecture Spec",
        uri="output/spec.md",
    )
    assert art["title"] == "Security Architecture Spec"

    # 7. Complete task
    completed = orch.complete_task(task.task_id, summary="Task fulfilled with 0 vulnerabilities")
    assert completed is True
    assert orch.get_task(task.task_id).status == TaskStatus.COMPLETED


def test_orchestrator_api_endpoints():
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
    r_unauth = client.get("/v1/orchestrator/tasks")
    assert r_unauth.status_code == 401

    # 2. Create task via POST /v1/orchestrator/tasks
    r_create = client.post(
        "/v1/orchestrator/tasks",
        headers=headers,
        json={
            "goal": "Build Antigravity Activity Timeline component",
            "reasoning_effort": "balanced",
            "session_id": "sess_test_ui",
        },
    )
    assert r_create.status_code == 200
    task_data = r_create.json()["task"]
    task_id = task_data["task_id"]
    assert task_data["reasoning_effort"] == "balanced"

    # 3. Get task via GET /v1/orchestrator/tasks/{task_id}
    r_get = client.get(f"/v1/orchestrator/tasks/{task_id}", headers=headers)
    assert r_get.status_code == 200
    assert r_get.json()["task"]["task_id"] == task_id

    # 4. Pause task via POST /v1/orchestrator/tasks/{task_id}/pause
    r_pause = client.post(
        f"/v1/orchestrator/tasks/{task_id}/pause",
        headers=headers,
        json={"reason": "Waiting for review"},
    )
    assert r_pause.status_code == 200
    assert r_pause.json()["paused"] is True

    # 5. Resume task via POST /v1/orchestrator/tasks/{task_id}/resume
    r_resume = client.post(
        f"/v1/orchestrator/tasks/{task_id}/resume",
        headers=headers,
        json={"redirection": "Proceed with dark terminal styling"},
    )
    assert r_resume.status_code == 200
    assert r_resume.json()["resumed"] is True

    # 6. Stop task via POST /v1/orchestrator/tasks/{task_id}/stop
    r_stop = client.post(
        f"/v1/orchestrator/tasks/{task_id}/stop",
        headers=headers,
        json={"reason": "User completed manually"},
    )
    assert r_stop.status_code == 200
    assert r_stop.json()["stopped"] is True

    # 7. Query events via GET /v1/orchestrator/events
    r_ev = client.get(f"/v1/orchestrator/events?run_id={task_id}", headers=headers)
    assert r_ev.status_code == 200
    assert r_ev.json()["total"] >= 1
