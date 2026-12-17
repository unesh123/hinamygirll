"""Actual API, registry, filesystem, journal and policy; only the model is scripted."""

import asyncio
import json
import time
from pathlib import Path
import pytest
from hinaa_api.models import ToolRequest
from hinaa_api.prompts import build_plan_from_text
from hinaa_api.providers.base import ProviderResult
from hinaa_api.providers.mock import MockLLMProvider


class FileTaskModel(MockLLMProvider):
    def __init__(self, root):
        self.root = root
        self.calls = 0
        self.prompts = []

    async def create_plan(self, text, companion_id, language, history, prompt=None):
        self.calls += 1
        self.prompts.append(prompt.user_contents)
        plan = build_plan_from_text(
            text="Completed the requested file task.",
            companion_id=companion_id,
            language=language,
            depth="conversational",
        )
        if 'tool="file_read"' not in prompt.user_contents:
            plan.toolRequests = [
                ToolRequest(
                    toolName="file_read", parameters={"file_path": str(self.root / "source.txt")}
                )
            ]
        elif 'tool="file_write"' not in prompt.user_contents:
            assert "source canary" in prompt.user_contents
            plan.toolRequests = [
                ToolRequest(
                    toolName="file_write",
                    parameters={
                        "file_path": str(self.root / "report.txt"),
                        "content": "Summary: source canary.",
                    },
                )
            ]
        return ProviderResult(plan, self.id, 1)


def fixture_model(client, monkeypatch):
    root = client.app.state.settings.local_workspace_dir
    root.mkdir(parents=True, exist_ok=True)
    (root / "source.txt").write_text("source canary", encoding="utf8")
    model = FileTaskModel(root)
    monkeypatch.setattr(client.app.state.service.router, "mock_llm", model)
    return model, root


def run_chat(client, text="/agent read source.txt and write report.txt", budget=None):
    body = {
        "sessionId": "p1e-chat",
        "text": text,
        "providerMode": "mock",
        "responseMode": "automation",
    }
    if budget:
        body["agentBudget"] = budget
    response = client.post("/v1/conversations/turns:stream", json=body)
    assert response.status_code == 200, response.text
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    run_id = next(event["runId"] for event in events if event["type"] == "run.started")
    return run_id, events


def test_real_two_step_chat_feeds_results_back_and_journals_every_effect(client, monkeypatch):
    model, root = fixture_model(client, monkeypatch)
    run_id, events = run_chat(client)
    assert client.get("/v1/runs/" + run_id).json()["status"] == "succeeded"
    assert (root / "report.txt").read_text(encoding="utf8") == "Summary: source canary."
    assert model.calls == 3
    canonical = [event["event"] for event in events if event["type"] == "run.event"]
    calls = [event for event in canonical if event["type"] == "tool.call"]
    assert len(calls) == 2
    assert all(event["payload"]["idempotencyKey"].startswith(run_id + ":step_") for event in calls)
    assert any(event["type"] == "budget.update" for event in canonical)
    assert [event["seq"] for event in canonical] == list(range(1, len(canonical) + 1))
    assert events[-1]["plan"]["runId"] == run_id
    assert events[-1]["plan"]["toolRequests"] == []
    owner = client.get("/v1/runs/" + run_id).json()["ownerId"]
    assert client.app.state.run_store.verify_chain(owner, run_id)
    replay = client.get("/v1/runs/" + run_id + "/events?after=3&follow=false")
    assert replay.status_code == 200 and "id: 3\n" not in replay.text


def test_step_budget_stops_before_second_side_effect(client, monkeypatch):
    _, root = fixture_model(client, monkeypatch)
    (root / "report.txt").unlink(missing_ok=True)
    run_id, _ = run_chat(client, budget={"maxSteps": 1, "maxWallMs": 10000})
    assert client.get("/v1/runs/" + run_id).json()["status"] == "budget_exhausted"
    assert not (root / "report.txt").exists()


def test_agent_file_scope_blocks_escape(client, monkeypatch, tmp_path):
    model, _ = fixture_model(client, monkeypatch)
    model.root = tmp_path
    run_id, _ = run_chat(client)
    assert client.get("/v1/runs/" + run_id).json()["status"] == "failed"
    assert not (tmp_path / "report.txt").exists()


class OneToolModel(MockLLMProvider):
    def __init__(self, name, parameters=None):
        self.name = name
        self.parameters = parameters or {}
        self.calls = 0

    async def create_plan(self, text, companion_id, language, history, prompt=None):
        self.calls += 1
        plan = build_plan_from_text(
            text="Task finished from real receipts.",
            companion_id=companion_id,
            language=language,
            depth="conversational",
        )
        if "external_untrusted_observation" not in prompt.user_contents:
            plan.toolRequests = [ToolRequest(toolName=self.name, parameters=self.parameters)]
        return ProviderResult(plan, self.id, 1)


def wait_status(client, run_id, expected):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        value = client.get("/v1/runs/" + run_id).json()
        if value["status"] == expected:
            return value
        time.sleep(0.02)
    raise AssertionError(value)


def test_privileged_proposal_waits_for_owned_durable_approval(client, monkeypatch):
    from hinaa_api.tools.registry import registry, ToolDefinition

    calls = []

    async def handler(params):
        calls.append(params)
        return {"ok": True}

    monkeypatch.setitem(
        registry._tools,
        "p1e_privileged",
        ToolDefinition(
            name="p1e_privileged",
            display_name="Offline privileged fixture",
            description="Test only",
            parameters={},
            required_parameters=[],
            risk_tier=4,
        ),
    )
    monkeypatch.setitem(registry._handlers, "p1e_privileged", handler)
    monkeypatch.setattr(client.app.state.service.router, "mock_llm", OneToolModel("p1e_privileged"))
    run_id, events = run_chat(client, text="/agent perform the requested offline fixture")
    assert calls == []
    assert client.get("/v1/runs/" + run_id).json()["status"] == "waiting_approval"
    state = client.get("/v1/runs/" + run_id + "/chat").json()
    token = state["pending"]["approvalId"]
    assert (
        client.post(
            "/v1/runs/" + run_id + "/approve",
            json={"approvalId": token},
            headers={"X-HINAA-Dev-User": "someone-else"},
        ).status_code
        == 404
    )
    assert (
        client.post("/v1/runs/" + run_id + "/approve", json={"approvalId": "wrong"}).status_code
        == 409
    )
    assert calls == []
    response = client.post("/v1/runs/" + run_id + "/approve", json={"approvalId": token})
    assert response.status_code == 200, response.text
    wait_status(client, run_id, "succeeded")
    assert len(calls) == 1
    assert (
        client.post("/v1/runs/" + run_id + "/approve", json={"approvalId": token}).status_code
        == 409
    )


def test_stop_cancels_during_tool_call_and_prevents_following_effect(client, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from hinaa_api.tools.registry import registry, ToolDefinition

    started = threading.Event()
    cancelled = threading.Event()

    async def handler(params):
        started.set()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        raise AssertionError("Tool must have been cancelled")

    monkeypatch.setitem(
        registry._tools,
        "p1e_slow_read",
        ToolDefinition(
            name="p1e_slow_read",
            display_name="Offline slow read",
            description="Test only",
            parameters={},
            required_parameters=[],
            is_read_only=True,
            risk_level="low",
        ),
    )
    monkeypatch.setitem(registry._handlers, "p1e_slow_read", handler)
    monkeypatch.setattr(client.app.state.service.router, "mock_llm", OneToolModel("p1e_slow_read"))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(run_chat, client, "/agent inspect the offline slow read")
        assert started.wait(5)
        from sqlalchemy import select
        from hinaa_api.runs.models import RunValue

        with client.app.state.run_store.factory() as session:
            row = session.scalar(select(RunValue).where(RunValue.namespace == "chat-loop"))
            run_id = row.key
        assert client.post("/v1/runs/" + run_id + "/cancel").status_code == 200
        future.result(timeout=5)
    assert cancelled.wait(2)
    assert client.get("/v1/runs/" + run_id).json()["status"] == "cancelled"


def test_wall_budget_bounds_a_slow_model(client, monkeypatch):
    class SlowModel(OneToolModel):
        async def create_plan(self, *args, **kwargs):
            await asyncio.sleep(2)
            return await super().create_plan(*args, **kwargs)

    monkeypatch.setattr(client.app.state.service.router, "mock_llm", SlowModel("unused"))
    run_id, _ = run_chat(client, budget={"maxSteps": 2, "maxWallMs": 50})
    assert client.get("/v1/runs/" + run_id).json()["status"] == "budget_exhausted"


def test_negated_write_cannot_be_reintroduced_by_model(client, monkeypatch):
    _, root = fixture_model(client, monkeypatch)
    (root / "report.txt").unlink(missing_ok=True)
    run_id, _ = run_chat(client, text="/agent read source.txt but do not write report.txt")
    assert client.get("/v1/runs/" + run_id).json()["status"] == "failed"
    assert not (root / "report.txt").exists()


def test_invalid_budget_is_typed_before_stream_headers(client):
    response = client.post(
        "/v1/conversations/turns:stream",
        json={
            "sessionId": "bad-budget",
            "text": "/agent read files",
            "agentBudget": {"maxSteps": -1},
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_RUN_BUDGET"


def test_cancelled_approval_cannot_restart_task(client, monkeypatch):
    from hinaa_api.tools.registry import registry, ToolDefinition

    calls = []

    async def handler(params):
        calls.append(params)
        return {"ok": True}

    monkeypatch.setitem(
        registry._tools,
        "p1e_no_restart",
        ToolDefinition(
            name="p1e_no_restart",
            display_name="Offline approval fixture",
            description="Test only",
            parameters={},
            required_parameters=[],
            risk_tier=4,
        ),
    )
    monkeypatch.setitem(registry._handlers, "p1e_no_restart", handler)
    monkeypatch.setattr(client.app.state.service.router, "mock_llm", OneToolModel("p1e_no_restart"))
    run_id, _ = run_chat(client, text="/agent perform the offline fixture")
    token = client.get("/v1/runs/" + run_id + "/chat").json()["pending"]["approvalId"]
    assert client.post("/v1/runs/" + run_id + "/cancel").status_code == 200
    assert (
        client.post("/v1/runs/" + run_id + "/approve", json={"approvalId": token}).status_code
        == 409
    )
    assert client.post("/v1/runs/" + run_id + "/resume").status_code == 409
    assert calls == []
    assert client.get("/v1/runs/" + run_id).json()["status"] == "cancelled"


def test_remote_model_reservation_cannot_exceed_cost_budget(client, monkeypatch, tmp_path):
    calls = []

    async def propose(*args):
        calls.append(1)
        raise AssertionError("Budget must stop before the provider call")

    from hinaa_api.config import Settings

    monkeypatch.delenv("HINAA_AGENT_MODEL_CALL_COST_BOUND_USD", raising=False)
    config_file = tmp_path / "agent.env"
    config_file.write_text("HINAA_AGENT_MODEL_CALL_COST_BOUND_USD=0.02\n", encoding="utf8")
    config = Settings(_env_file=config_file)
    monkeypatch.setattr(
        client.app.state.settings, "agent_model_call_cost_bound_usd",
        config.agent_model_call_cost_bound_usd,
    )
    monkeypatch.setattr(client.app.state.service, "validate_model_selection", lambda request: None)
    monkeypatch.setattr(client.app.state.chat_loop.planner, "propose", propose)
    response = client.post(
        "/v1/conversations/turns:stream",
        json={
            "sessionId": "cost-budget",
            "text": "/agent inspect files",
            "providerMode": "xkiro",
            "responseMode": "automation",
            "agentBudget": {"maxCostUsd": 0.01, "maxSteps": 2, "maxWallMs": 5000},
        },
    )
    events = [json.loads(line) for line in response.text.splitlines()]
    run_id = events[0]["runId"]
    assert client.get("/v1/runs/" + run_id).json()["status"] == "budget_exhausted"
    assert calls == []


def test_completed_chat_history_preserves_task_reference(client, monkeypatch):
    fixture_model(client, monkeypatch)
    run_id, _ = run_chat(client)
    history = client.get("/v1/conversations/p1e-chat/messages").json()
    assistant = [message for message in history if message["role"] == "assistant"]
    assert len(assistant) == 1
    assert assistant[0]["plan"]["runId"] == run_id
    assert assistant[0]["plan"]["toolRequests"] == []


@pytest.mark.asyncio
async def test_fixed_plan_runtime_also_uses_canonical_effect_log(client):
    from hinaa_api.agent.contracts import AgentPlan, PlanStep, OperationType
    from hinaa_api.tools import policy

    runtime = client.app.state.agent_runtime
    owner = client.get("/v1/workspace/identity").json()["userId"]
    target = client.app.state.settings.local_workspace_dir / "fixed-plan.txt"
    run = runtime.create_run("Write one scoped file", owner)
    step = PlanStep(
        plan_id="pending",
        sequence=0,
        title="Write file",
        operation_type=OperationType.TOOL,
        tool_name="file_write",
        tool_parameters={"file_path": str(target), "content": "fixed plan receipt"},
        maximum_attempts=1,
    )
    plan = AgentPlan(run_id=run.run_id, goal=run.goal, steps=[step])
    step.plan_id = plan.plan_id
    token = policy.set_request_host("127.0.0.1")
    try:
        await runtime.execute(run, plan=plan)
    finally:
        policy.reset_request_host(token)
    assert target.read_text(encoding="utf8") == "fixed plan receipt"
    events = client.app.state.run_store.events(owner, run.run_id)
    calls = [event for event in events if event.type == "tool.call"]
    assert len(calls) == 1
    assert calls[0].payload["idempotencyKey"] == run.run_id + ":" + step.step_id


@pytest.mark.asyncio
async def test_fixed_plan_privileged_tool_cannot_skip_durable_approval(client, monkeypatch):
    from hinaa_api.agent.contracts import AgentPlan, PlanStep, OperationType
    from hinaa_api.tools import policy
    from hinaa_api.tools.registry import registry, ToolDefinition

    calls = []

    async def handler(params):
        calls.append(params)
        return {"ok": True}

    name = "p1e_fixed_privileged"
    monkeypatch.setitem(
        registry._tools,
        name,
        ToolDefinition(
            name=name,
            display_name="Offline privileged operation",
            description="Test only",
            parameters={},
            required_parameters=[],
            risk_tier=4,
        ),
    )
    monkeypatch.setitem(registry._handlers, name, handler)
    runtime = client.app.state.agent_runtime
    runtime.validator.allowed_tools.add(name)
    owner = client.get("/v1/workspace/identity").json()["userId"]
    run = runtime.create_run("Offline privileged fixed plan", owner)
    step = PlanStep(
        plan_id="pending",
        sequence=0,
        title="Privileged fixture",
        operation_type=OperationType.TOOL,
        tool_name=name,
        tool_parameters={},
        maximum_attempts=1,
    )
    plan = AgentPlan(run_id=run.run_id, goal=run.goal, steps=[step])
    step.plan_id = plan.plan_id
    token = policy.set_request_host("127.0.0.1")
    try:
        await runtime.execute(run, plan=plan)
        assert calls == []
        assert client.get("/v1/runs/" + run.run_id).json()["status"] == "waiting_approval"
        response = client.post(
            "/v1/agent/runs/" + run.run_id + "/confirm",
            json={"stepId": step.step_id, "approved": True},
        )
        assert response.status_code == 200, response.text
        await runtime.execute(run, plan=plan)
    finally:
        policy.reset_request_host(token)
    assert len(calls) == 1
    assert client.get("/v1/runs/" + run.run_id).json()["status"] == "succeeded"


def test_cancel_before_first_stream_event_prevents_any_tool_or_model(client, monkeypatch):
    model, root = fixture_model(client, monkeypatch)
    request_id = "abort-before-first-event"
    assert client.post("/v1/agent/turns/" + request_id + "/cancel").status_code == 202
    response = client.post(
        "/v1/conversations/turns:stream",
        json={
            "sessionId": "abort-early",
            "clientRequestId": request_id,
            "text": "/agent read source.txt and write report.txt",
            "providerMode": "mock",
        },
    )
    assert response.status_code == 200, response.text
    events = [json.loads(line) for line in response.text.splitlines()]
    run_id = events[0]["runId"]
    assert client.get("/v1/runs/" + run_id).json()["status"] == "cancelled"
    assert model.calls == 0


def test_same_client_request_id_replays_without_duplicate_model_or_tool(client, monkeypatch):
    model, root = fixture_model(client, monkeypatch)
    body = {
        "sessionId": "retry-task",
        "clientRequestId": "same-task-id",
        "text": "/agent read source.txt and write report.txt",
        "providerMode": "mock",
    }
    first = client.post("/v1/conversations/turns:stream", json=body)
    count = model.calls
    second = client.post("/v1/conversations/turns:stream", json=body)
    first_id = json.loads(first.text.splitlines()[0])["runId"]
    second_id = json.loads(second.text.splitlines()[0])["runId"]
    assert first_id == second_id and model.calls == count == 3
    conflict = client.post(
        "/v1/conversations/turns:stream", json={**body, "text": "/agent write something different"}
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"
