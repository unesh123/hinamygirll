import pytest
from fastapi.testclient import TestClient

from hinaa_api.cognitive.structured_planning import (
    StructuredPlan,
    StructuredPlanningEngine,
    StructuredStep,
    get_planning_engine,
)
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app


def test_plan_goal_decomposition_and_dag():
    """Verify goal decomposition generates a valid DAG with correct ready steps."""
    engine = StructuredPlanningEngine()
    plan = engine.create_plan_from_goal("Build a full-stack portfolio website for HINA")

    assert plan.id.startswith("plan_")
    assert len(plan.steps) >= 3
    assert plan.status == "pending"
    assert plan.has_circular_dependencies() is False

    # Initially, only step 1 (with empty depends_on) should be ready
    ready = plan.get_ready_steps()
    assert len(ready) == 1
    assert ready[0].step_id == "step_scaffold"


def test_circular_dependency_detection():
    """Verify cycle detector flags circular dependencies."""
    s1 = StructuredStep(step_id="A", title="Step A", skill_id="tool", depends_on=["B"])
    s2 = StructuredStep(step_id="B", title="Step B", skill_id="tool", depends_on=["A"])
    cyclic_plan = StructuredPlan(id="plan_cycle", goal="Cyclic Goal", steps=[s1, s2])

    assert cyclic_plan.has_circular_dependencies() is True


def test_step_transitions_and_plan_state_cascade():
    """Verify step transitions unlock downstream steps and cascade plan state."""
    engine = StructuredPlanningEngine()
    plan = engine.create_plan_from_goal("Build a notes web app")

    step1_id = plan.steps[0].step_id
    step2_id = plan.steps[1].step_id

    # 1. Start step 1 -> plan becomes in_progress
    engine.update_step(plan.id, step1_id, status="running")
    assert plan.status == "in_progress"
    assert plan.get_step(step1_id).started_at is not None

    # 2. Complete step 1 -> unlocks step 2 in ready_steps
    engine.update_step(plan.id, step1_id, status="completed", output={"files": ["package.json"]})
    ready = plan.get_ready_steps()
    ready_ids = [s.step_id for s in ready]
    assert step2_id in ready_ids

    # 3. Complete remaining steps -> plan becomes completed
    for step in plan.steps[1:]:
        engine.update_step(plan.id, step.step_id, status="completed")

    assert plan.status == "completed"


def test_step_failure_cascades_plan_to_failed():
    """Verify any step failure sets plan status to failed."""
    engine = StructuredPlanningEngine()
    plan = engine.create_plan_from_goal("Security audit and patch")
    s1_id = plan.steps[0].step_id

    engine.update_step(plan.id, s1_id, status="failed", error="Access denied")
    assert plan.status == "failed"
    assert plan.get_step(s1_id).error == "Access denied"


def test_structured_planning_rest_endpoints():
    """Verify REST API endpoints for structured plans."""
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

    # 1. POST /v1/plans
    r_create = client.post(
        "/v1/plans",
        json={"goal": "Build an AI chat web application"},
        headers=headers,
    )
    assert r_create.status_code == 200
    plan_data = r_create.json()["plan"]
    plan_id = plan_data["id"]
    step1_id = plan_data["steps"][0]["step_id"]

    # 2. GET /v1/plans
    r_list = client.get("/v1/plans", headers=headers)
    assert r_list.status_code == 200
    assert r_list.json()["count"] >= 1

    # 3. GET /v1/plans/{id}
    r_get = client.get(f"/v1/plans/{plan_id}", headers=headers)
    assert r_get.status_code == 200
    assert r_get.json()["has_cycles"] is False
    assert len(r_get.json()["ready_steps"]) >= 1

    # 4. PATCH /v1/plans/{id}/steps/{step_id}
    r_patch = client.patch(
        f"/v1/plans/{plan_id}/steps/{step1_id}",
        json={"status": "completed", "duration_ms": 120},
        headers=headers,
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["plan"]["steps"][0]["status"] == "completed"

    # 5. Unauthorized request blocked
    r_unauth = client.get("/v1/plans")
    assert r_unauth.status_code == 401
