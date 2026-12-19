"""Health and inventory expose actual readiness without invoking tools."""

from types import SimpleNamespace

from hinaa_api.memory.embeddings import HASH_ID
from hinaa_api.memory.health import memory_runtime
from hinaa_api.tool_audit import classify_probe


def test_hash_fallback_is_degraded_and_extraction_is_explicit(settings):
    settings.memory_llm_extraction_enabled = False
    memory = SimpleNamespace(embeddings=SimpleNamespace(last_model=HASH_ID, degraded=True))
    state = memory_runtime(settings, memory)
    assert state["status"] == "degraded" and state["degraded"]
    assert state["activeProvider"] == "hash" and not state["extractionEnabled"]
    assert "semantic embeddings are unavailable" in state["message"]


def test_local_encoder_must_actually_be_used_before_ready(settings):
    memory = SimpleNamespace(embeddings=SimpleNamespace(last_model=None, degraded=False))
    assert memory_runtime(settings, memory)["status"] == "initializing"
    memory.embeddings.last_model = "local:e5-small"
    assert memory_runtime(settings, memory)["activeProvider"] == "local"


def test_capabilities_and_health_report_memory_and_inventory(client):
    response = client.get("/capabilities")
    assert response.status_code == 200
    data = response.json()
    assert data["toolAudit"]["total"] == len(data["toolAudit"]["tools"])
    assert data["toolAudit"]["total"] >= 100
    assert all(not row["enabled"] for row in data["toolAudit"]["tools"] if row["ownerOnly"])
    assert "extractionEnabled" in data["memoryRuntime"]
    health = client.get("/health").json()
    assert "memoryRuntime" in health
    assert "api_key" not in str(data["memoryRuntime"]).lower()


def test_empty_positive_search_receipt_is_not_working_search():
    assert (
        classify_probe({"status": "success", "data": {"results": []}}, 200, tool_name="web_search")[
            0
        ]
        == "broken"
    )
