from hinaa_api.agents.service import AgentOrchestrationService
from hinaa_api.routers import agents_router


def test_simulated_dispatch_is_labelled_in_api_receipts_and_events(client, tmp_path, monkeypatch):
    service = AgentOrchestrationService(tmp_path / "events.db", tmp_path / "tasks.db")
    monkeypatch.setattr(client.app.state, "agent_service", service)
    response = client.post("/api/agents/tasks", json={"goal": "write file and test code"})
    assert response.json()["simulated"] is True
    task_id = response.json()["task"]["task_id"]
    result = client.post(f"/api/agents/tasks/{task_id}/run").json()
    assert result["simulated"] is True
    assert result["result"]["simulated"] is True
    assert result["result"]["receipts"]
    assert all(r["simulated"] for r in result["result"]["receipts"])
    task = client.get(f"/api/agents/tasks/{task_id}").json()["task"]
    qa = next(n for n in task["nodes"] if n["specialist_role"] == "qa")
    assert qa["simulated"] is True
    assert qa["result_data"]["tests_executed"] is False
    assert qa["result_data"]["qa_passed"] is None
    assert "passed_tests" not in qa["result_data"]
    events = service.get_task_events(task_id)
    assert events and all(event.simulated for event in events)
