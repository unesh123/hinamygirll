import pytest
from fastapi.testclient import TestClient

from hinaa_api.cognitive.subagent_swarm import (
    SubagentSwarmCoordinator,
    WorkerState,
    get_swarm_coordinator,
)
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app


def test_swarm_worker_spawn_and_blackboard():
    coord = SubagentSwarmCoordinator(max_concurrent=5, max_depth=3)

    # 1. Spawn a researcher
    w1 = coord.spawn_worker(
        name="researcher_alice",
        role="Codebase Researcher",
        brief="Explore all tool definitions in apps/api/hinaa_api/tools",
        model_tier="fast",
    )
    assert w1.name == "researcher_alice"
    assert w1.role == "Codebase Researcher"
    assert w1.state == WorkerState.WAITING
    assert w1.depth == 1

    # 2. Check blackboard assignment
    msgs = coord.get_messages()
    assert len(msgs) >= 1
    assert any("Explore all tool definitions" in m.content for m in msgs)

    # 3. Post a finding
    msg = coord.post_message(
        author="researcher_alice",
        recipient="all",
        kind="finding",
        content="Discovered 32 built-in tools and 5 dynamic tools.",
    )
    assert msg.author == "researcher_alice"
    assert msg.kind == "finding"

    # 4. Update worker state to completed
    coord.update_worker_state(
        w1.id,
        state=WorkerState.COMPLETED,
        output_summary="Completed catalog exploration.",
    )
    assert coord.get_worker(w1.id).state == WorkerState.COMPLETED


def test_swarm_depth_and_concurrency_limits():
    coord = SubagentSwarmCoordinator(max_concurrent=3, max_depth=3)

    # Depth 1
    w1 = coord.spawn_worker(name="root", role="Architect", brief="Root task")
    assert w1.depth == 1

    # Depth 2
    w2 = coord.spawn_worker(name="child", role="Tech Lead", brief="Child task", parent_id=w1.id)
    assert w2.depth == 2

    # Depth 3
    w3 = coord.spawn_worker(name="grandchild", role="Developer", brief="Leaf task", parent_id=w2.id)
    assert w3.depth == 3

    # Depth 4 should be rejected by recursion limit
    with pytest.raises(ValueError, match="depth limit exceeded"):
        coord.spawn_worker(name="great_grandchild", role="Intern", brief="Too deep", parent_id=w3.id)

    # Concurrency limit: we have 3 active workers, 4th must fail
    with pytest.raises(ValueError, match="Maximum concurrent swarm workers reached"):
        coord.spawn_worker(name="parallel_extra", role="Helper", brief="Exceeds concurrency")

    # Terminate one, now spawning is permitted again
    coord.terminate_worker(w1.id)
    w_new = coord.spawn_worker(name="replacement", role="Helper", brief="Fits in limit")
    assert w_new.name == "replacement"


def test_swarm_api_endpoints():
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
    r_unauth = client.get("/v1/swarm/status")
    assert r_unauth.status_code == 401

    # 2. Spawn worker via POST /v1/swarm/spawn
    r_spawn = client.post(
        "/v1/swarm/spawn",
        headers=headers,
        json={
            "name": "tester_bob",
            "role": "QA Engineer",
            "brief": "Run automated test harness across all modules",
            "model_tier": "fast",
        },
    )
    assert r_spawn.status_code == 200
    w_data = r_spawn.json()["worker"]
    worker_id = w_data["id"]
    assert w_data["name"] == "tester_bob"

    # 3. Query status via GET /v1/swarm/status
    r_status = client.get("/v1/swarm/status", headers=headers)
    assert r_status.status_code == 200
    st = r_status.json()
    assert st["ok"] is True
    assert st["total_workers"] >= 1
    assert any(w["id"] == worker_id for w in st["workers"])

    # 4. Post message via POST /v1/swarm/message
    r_msg = client.post(
        "/v1/swarm/message",
        headers=headers,
        json={
            "author": "tester_bob",
            "content": "All 15 test suites passed with 0 failures.",
            "kind": "finding",
        },
    )
    assert r_msg.status_code == 200
    assert r_msg.json()["ok"] is True

    # 5. Terminate worker via POST /v1/swarm/terminate
    r_term = client.post(
        "/v1/swarm/terminate",
        headers=headers,
        json={"worker_id": worker_id},
    )
    assert r_term.status_code == 200
    assert r_term.json()["terminated"] is True
