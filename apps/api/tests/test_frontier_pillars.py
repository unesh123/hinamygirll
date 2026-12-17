import threading

import pytest
from hinaa_api.vmc_bridge import vmc_bridge


# Use conftest's function-scoped client/settings. A module-scoped portal
# must not outlive the per-test VMC, ledger and database cleanup.
def test_companion_briefing_endpoint(client):
    response = client.get("/v1/companion/briefing")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert "greeting" in data
    assert "timeOfDay" in data
    assert "suggestions" in data
    assert len(data["suggestions"]) >= 1


def test_vision_observe_endpoint_invalid_data(client):
    # Missing or invalid payload
    response = client.post("/v1/vision/observe", json={"frame": "not_an_image", "query": "hello"})
    assert response.status_code == 200
    data = response.json()
    # LiveVisionService returns clean error dict instead of 500
    assert "ok" in data


def test_swarm_execution_endpoint_structure(client):
    response = client.post(
        "/v1/agents/swarm/execute",
        json={
            "mission": "Quantum Key Distribution",
            "tasks": ["research"],
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert "deliverables" in data
    assert "research" in data["deliverables"]


@pytest.fixture(scope="module")
def frontier_client_history():
    previous = []
    yield previous
    previous.clear()


@pytest.mark.parametrize("cycle", range(3))
def test_frontier_client_resources_are_owned_per_test(client, frontier_client_history, cycle):
    # Keep prior clients alive so GC cannot hide a missing explicit teardown.
    for previous in frontier_client_history:
        assert previous.portal is None
        assert client.app is not previous.app
    assert client.portal is not None
    assert client.portal.call(threading.get_ident) != threading.get_ident()
    # A module-scoped app loses this transport to conftest's per-test reset.
    assert vmc_bridge.listening
    assert client.get("/health/live").status_code == 200
    frontier_client_history.append(client)
