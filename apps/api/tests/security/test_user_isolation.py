"""User isolation: autopilot routes act only as the verified caller, and the
in-RAM memory tiers are purged and bounded."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from hinaa_api.autopilot.contracts import ScheduleType
from hinaa_api.autopilot.service import AutopilotService
from hinaa_api.persistence.advanced_memory import AdvancedMemoryManager
from hinaa_api.routers import autopilot_router


@pytest.fixture
def client(monkeypatch):
    service = AutopilotService(db_path=":memory:")
    monkeypatch.setattr(autopilot_router, "autopilot_service", service)
    app = FastAPI()

    @app.middleware("http")
    async def verified_identity(request: Request, call_next):
        user = request.headers.get("X-Test-User")
        if user:
            request.state.hinaa_auth = SimpleNamespace(user_id=user)
        return await call_next(request)

    app.include_router(autopilot_router.router)
    with TestClient(app) as test_client:
        yield test_client, service


def _create(test_client, user, **body):
    payload = {"name": "n", "goal": "g", "schedule_type": "INTERVAL", "interval_seconds": 3600, **body}
    response = test_client.post("/api/autopilot/schedules", json=payload, headers={"X-Test-User": user})
    assert response.status_code == 200, response.text
    return response.json()["schedule"]


def test_body_identity_is_ignored_for_signed_in_callers(client) -> None:
    test_client, _ = client
    sched = _create(test_client, "alice", tenant_id="bob", user_id="bob")
    assert sched["tenant_id"] == "alice"
    assert sched["owner_user_id"] == "alice"


def test_one_user_cannot_see_or_touch_anothers_schedule(client) -> None:
    test_client, service = client
    sched = _create(test_client, "alice")
    sid = sched["schedule_id"]
    bob = {"X-Test-User": "bob"}
    assert test_client.get(f"/api/autopilot/schedules/{sid}", headers=bob).status_code == 404
    assert test_client.post(f"/api/autopilot/schedules/{sid}/pause", headers=bob).status_code == 404
    assert test_client.delete(f"/api/autopilot/schedules/{sid}", headers=bob).status_code == 404
    listed = test_client.get("/api/autopilot/schedules?tenant_id=alice", headers=bob).json()["schedules"]
    assert listed == []
    assert service.get_schedule(sid) is not None
    assert test_client.get(f"/api/autopilot/schedules/{sid}", headers={"X-Test-User": "alice"}).status_code == 200


def test_one_user_cannot_touch_anothers_job(client) -> None:
    test_client, _ = client
    created = test_client.post("/api/autopilot/jobs", json={"goal": "g"}, headers={"X-Test-User": "alice"})
    assert created.status_code == 200, created.text
    job_id = created.json()["job"]["job_id"]
    bob = {"X-Test-User": "bob"}
    assert test_client.get(f"/api/autopilot/jobs/{job_id}", headers=bob).status_code == 404
    assert test_client.post(f"/api/autopilot/jobs/{job_id}/cancel", json={}, headers=bob).status_code == 404
    assert test_client.post(f"/api/autopilot/jobs/{job_id}/retry", headers=bob).status_code == 404
    assert (
        test_client.post(f"/api/autopilot/approvals/{job_id}/decide", json={"approved": False}, headers=bob).status_code
        == 404
    )
    assert test_client.get("/api/autopilot/jobs?tenant_id=alice", headers=bob).json()["jobs"] == []


def test_local_dev_without_verified_identity_keeps_working(client) -> None:
    test_client, _ = client
    response = test_client.post(
        "/api/autopilot/schedules",
        json={"name": "n", "goal": "g", "schedule_type": "INTERVAL", "interval_seconds": 3600, "tenant_id": "t1"},
    )
    assert response.status_code == 200
    assert response.json()["schedule"]["tenant_id"] == "t1"


def test_forget_user_purges_all_in_ram_tiers() -> None:
    manager = AdvancedMemoryManager()
    manager.process_turn("alice", "c1", "My name is Alice and I live in Patan", "Nice to meet you")
    manager.process_turn("bob", "c2", "I like momo", "Noted")
    assert "alice" in manager._working_by_user
    manager.forget_user("alice")
    assert "alice" not in manager._working_by_user
    assert "alice" not in manager._semantic_by_user
    assert all(getattr(ep, "user_id", None) != "alice" for ep in manager.episodic._episodes)
    assert "bob" in manager._working_by_user
    assert "bob" in manager._semantic_by_user
    assert any(getattr(ep, "user_id", None) == "bob" for ep in manager.episodic._episodes)


def test_working_buffers_are_bounded_but_facts_are_kept() -> None:
    manager = AdvancedMemoryManager()
    manager.MAX_CACHED_USERS = 3
    for i in range(10):
        manager.working_for(f"u{i}")
        manager.semantic_for(f"u{i}")
    assert len(manager._working_by_user) == 3
    # semantic graphs hold the only copy of extracted facts: never evicted
    assert len(manager._semantic_by_user) == 10
    assert list(manager._working_by_user) == ["u7", "u8", "u9"]
    manager.working_for("u7")
    manager.working_for("u10")
    assert list(manager._working_by_user) == ["u9", "u7", "u10"]


def test_same_tenant_different_owner_is_isolated(client) -> None:
    test_client, service = client
    sched = service.create_schedule(
        tenant_id="bob",
        owner_user_id="carol",
        name="n",
        schedule_type=ScheduleType.INTERVAL,
        goal="g",
        interval_seconds=3600,
    )
    bob = {"X-Test-User": "bob"}
    assert test_client.get(f"/api/autopilot/schedules/{sched.schedule_id}", headers=bob).status_code == 404
    assert test_client.get("/api/autopilot/schedules", headers=bob).json()["schedules"] == []


def test_job_cannot_attach_to_someone_elses_schedule(client) -> None:
    test_client, _ = client
    sched = _create(test_client, "alice")
    response = test_client.post(
        "/api/autopilot/jobs",
        json={"goal": "g", "schedule_id": sched["schedule_id"]},
        headers={"X-Test-User": "bob"},
    )
    assert response.status_code == 404


def test_privacy_endpoints_purge_in_ram_memory(tmp_path, monkeypatch) -> None:
    from hinaa_api.config import Settings
    from hinaa_api.main import create_app

    forgotten: list[str] = []
    monkeypatch.setattr(AdvancedMemoryManager, "forget_user", lambda self, uid: forgotten.append(uid))
    settings = Settings(
        HINAA_DATABASE_URL=f"sqlite:///{tmp_path / 'privacy.db'}",
        HINAA_AUTH_MODE="dev",
        HINAA_PERSISTENCE_ENABLED=True,
        HINAA_PROVIDER_MODE="mock",
        HINAA_LOCAL_WORKSPACE_DIR=tmp_path / "ws",
        HINAA_VMC_PORT=0,
        _env_file=None,
    )
    headers = {"X-HINAA-Dev-User": "alice"}
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8000") as app_client:
        assert app_client.delete("/v1/privacy/memories", headers=headers).status_code == 200
        assert len(forgotten) == 1 and forgotten[0]
        assert app_client.delete("/v1/privacy/account", headers=headers).status_code == 200
        assert len(forgotten) == 2 and forgotten[1] == forgotten[0]
