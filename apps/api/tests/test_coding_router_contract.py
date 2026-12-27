"""Isolated FastAPI contract tests for /v1/coding/tasks (Phase 1B)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hinaa_api.coding.service import CodingService
from hinaa_api.routers import coding_sandbox_router
from hinaa_api.sandbox.isolation_base import IsolationBackendType, SecurityLevel
from hinaa_api.sandbox.runtime_discovery import IsolationHealthReport


def _make_app(tmp_path: Path) -> tuple[FastAPI, CodingService]:
    app = FastAPI()
    svc = CodingService(storage_dir=tmp_path / "tasks")
    app.state.coding_service = svc
    app.include_router(coding_sandbox_router.router)
    return app, svc


def test_coding_router_fails_closed_with_503_when_docker_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, svc = _make_app(tmp_path)
    no_docker = IsolationHealthReport(
        primary_backend=IsolationBackendType.RESTRICTED_HOST_PROCESS,
        available_backends=[IsolationBackendType.RESTRICTED_HOST_PROCESS],
        security_level=SecurityLevel.RESTRICTED,
        can_execute_untrusted_code=False,
    )
    monkeypatch.setattr(svc, "get_sandbox_status", lambda: no_docker)
    client = TestClient(app)

    res = client.post(
        "/v1/coding/tasks",
        json={
            "task_id": "router-fail-closed-01",
            "objective": "Build app safely",
            "workspace_path": "auto",
            "require_high_security": True,
            "max_repair_iterations": 2,
        },
    )
    assert res.status_code == 503
    assert "Refusing silent host-process fallback" in res.json()["detail"]


def test_coding_router_allocates_isolated_workspace_for_auto(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, svc = _make_app(tmp_path)
    no_docker = IsolationHealthReport(
        primary_backend=IsolationBackendType.RESTRICTED_HOST_PROCESS,
        available_backends=[IsolationBackendType.RESTRICTED_HOST_PROCESS],
        security_level=SecurityLevel.RESTRICTED,
        can_execute_untrusted_code=False,
    )
    monkeypatch.setattr(svc, "get_sandbox_status", lambda: no_docker)
    client = TestClient(app)

    res = client.post(
        "/v1/coding/tasks",
        json={
            "task_id": "router-auto-ws-01",
            "objective": "Trusted test task",
            "workspace_path": "auto",
            "require_high_security": False,
            "max_repair_iterations": 1,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["backend_type"] == "RESTRICTED_HOST_PROCESS"
    assert "router-auto-ws-01" in data["workspace_path"]
    assert Path(data["workspace_path"]).exists()
