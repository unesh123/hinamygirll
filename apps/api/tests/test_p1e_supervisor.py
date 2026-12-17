"""Real dispatch receipts and honest remaining simulations through the API."""

from hinaa_api.agents.contracts import (
    TaskNode,
    TaskStatus,
    AgentRole,
    PermissionTier,
    ExecutionMode,
    TaskSpec,
)


def task_with_node(client, tool, role, arguments):
    response = client.post("/api/agents/tasks", json={"goal": "Offline scoped task"})
    assert response.status_code == 200, response.text
    service = client.app.state.agent_service
    seed = response.json()["task"]
    task = TaskSpec(
        user_id=seed["user_id"],
        tenant_id=seed["tenant_id"],
        goal="Offline scoped fixture",
        execution_mode=ExecutionMode.FLAT_MULTI_AGENT,
        status=TaskStatus.READY,
    )
    task.nodes = [
        TaskNode(
            task_id=task.task_id,
            title="Scoped tool",
            specialist_role=role,
            allowed_tools=[tool],
            input_data=arguments,
            permission_tier=PermissionTier.TIER_B_SCOPED_DEV,
            status=TaskStatus.READY,
        )
    ]
    service.task_store.save_task(task)
    return task


def test_supervisor_file_alias_dispatches_real_journaled_tool(client):
    root = client.app.state.settings.local_workspace_dir
    target = root / "supervisor.txt"
    task = task_with_node(
        client,
        "sandbox_write",
        AgentRole.ENGINEER,
        {"path": str(target), "content": "real tool receipt"},
    )
    response = client.post("/api/agents/tasks/" + task.task_id + "/run")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["simulated"] is False
    assert data["result"]["simulated"] is False
    assert data["result"]["receipts"][0]["simulated"] is False
    assert target.read_text(encoding="utf8") == "real tool receipt"
    import hashlib

    expected = hashlib.sha256(target.read_bytes()).hexdigest()
    assert any(artifact["sha256"] == expected for artifact in data["result"]["artifacts"])

    run = client.get("/v1/runs/" + task.task_id)
    assert run.json()["status"] == "succeeded"
    replay = client.get("/v1/runs/" + task.task_id + "/events?follow=false")
    assert "tool.call" in replay.text and "tool.result" in replay.text


def test_missing_qa_tool_stays_simulated_without_test_pass_claim(client):
    task = task_with_node(client, "run_test_suite", AgentRole.QA, {})
    response = client.post("/api/agents/tasks/" + task.task_id + "/run")
    data = response.json()
    assert data["simulated"] is True
    assert data["result"]["receipts"][0]["simulated"] is True
    node = client.app.state.agent_service.get_task(task.task_id).nodes[0]
    assert node.result_data["qa_passed"] is None
    assert node.result_data["tests_executed"] is False


def test_real_supervisor_approval_is_owner_scoped(client, monkeypatch):
    from hinaa_api.tools.registry import registry

    calls = []

    async def navigate(params):
        calls.append(params)
        return {"ok": True}

    monkeypatch.setitem(registry._handlers, "browser_navigate", navigate)
    task = task_with_node(
        client, "browser_navigate", AgentRole.BROWSER_OPERATOR, {"url": "https://example.test/"}
    )
    response = client.post("/api/agents/tasks/" + task.task_id + "/run")
    assert response.json()["result"]["status"] == "WAITING_APPROVAL", response.text
    assert calls == []
    pending = (
        client.app.state.agent_service.get_task(task.task_id).nodes[0].result_data["approvalId"]
    )
    endpoint = "/api/agents/tasks/" + task.task_id + "/approve"
    assert (
        client.post(
            endpoint, json={"approval_id": pending}, headers={"X-HINAA-Dev-User": "intruder"}
        ).status_code
        == 404
    )
    response = client.post(endpoint, json={"approval_id": pending})
    assert response.status_code == 200, response.text
    assert len(calls) == 1
    assert client.get("/v1/runs/" + task.task_id).json()["status"] == "succeeded"
