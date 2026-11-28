"""API test for /api/v1/cockpit/telemetry (Phases 97-100)."""
from __future__ import annotations

from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.main import create_app


def test_cockpit_telemetry_endpoint_returns_real_metrics(tmp_path):
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=str(tmp_path),
    )
    app = create_app(settings)
    client = TestClient(app)

    res = client.get("/api/v1/cockpit/telemetry")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert 0.0 <= data["system"]["cpu_percent"] <= 100.0
    assert data["system"]["memory_total_gb"] > 0
    assert data["system"]["disk_free_gb"] >= 0
    assert "router" in data
    assert "counts" in data
    assert isinstance(data["jobs"], list)
