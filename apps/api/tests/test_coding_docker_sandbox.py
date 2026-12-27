"""Real Docker sandbox integration, fail-closed security, and boundary tests."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from hinaa_api.coding.models import CodingTaskSpec
from hinaa_api.coding.service import CodingService
from hinaa_api.sandbox.docker_adapter import DockerContainerAdapter
from hinaa_api.sandbox.isolation_base import IsolationBackendType, SecurityLevel
from hinaa_api.sandbox.limits import ResourceLimits
from hinaa_api.sandbox.process_adapter import RestrictedProcessAdapter
from hinaa_api.sandbox.runtime_discovery import IsolationHealthReport, RuntimeDiscovery


def _docker_local_ready() -> bool:
    return RuntimeDiscovery.probe_docker() and RuntimeDiscovery.probe_docker_image("python:3.11-slim")


@pytest.mark.asyncio
async def test_coding_service_uses_real_docker_when_available(tmp_path: Path) -> None:
    if not _docker_local_ready():
        pytest.skip("Docker daemon or local python:3.11-slim image not available")

    ws = tmp_path / "ws"
    ws.mkdir()
    store_dir = tmp_path / "tasks"
    svc = CodingService(storage_dir=store_dir)
    spec = CodingTaskSpec(
        task_id="docker-real-01",
        objective="Verify Docker isolation receipt",
        workspace_path=str(ws),
        require_high_security=True,
    )

    loop = svc.create_task(spec)
    # Selected, executed, and reported backend must agree.
    assert isinstance(loop.sandbox, DockerContainerAdapter)
    assert loop.status.backend_type == IsolationBackendType.DOCKER_CONTAINER

    # Run as UID 1000 with --network=none and read/write /workspace
    res = await loop.sandbox.run_command(
        [
            "python3",
            "-c",
            (
                "import os, socket; "
                "uid=os.getuid(); "
                "open('/workspace/probe.txt','w').write(f'uid={uid}'); "
                "net='open'; "
                "\ntry:\n s=socket.create_connection(('1.1.1.1',443),timeout=1); s.close()\n"
                "except Exception as e:\n net=f'blocked:{type(e).__name__}'\n"
                "print(f'uid={uid} net={net}')"
            ),
        ],
        cwd=ws,
        limits=ResourceLimits(timeout_seconds=15, memory_mb_limit=256, max_pids=64, allow_network=False),
    )
    assert res.backend_type == IsolationBackendType.DOCKER_CONTAINER
    assert res.exit_code == 0, f"stderr={res.stderr}"
    assert "uid=1000" in res.stdout
    assert "net=blocked:" in res.stdout
    assert (ws / "probe.txt").read_text(encoding="utf-8") == "uid=1000"
    assert loop.sandbox.active_container_ids == []

    # Workspace escape cwd rejected before launching container
    esc = await loop.sandbox.run_command(["python3", "-c", "print('escape')"], cwd=tmp_path)
    assert esc.exit_code == 126
    assert "WORKSPACE_ESCAPE_REJECTED" in esc.security_violations

    # Privileged / docker.sock flags rejected
    priv = await loop.sandbox.run_command(["python3", "--privileged", "-v", "/var/run/docker.sock"], cwd=ws)
    assert priv.exit_code == 126
    assert "PRIVILEGED_CONTAINER_REJECTED" in priv.security_violations
    assert "DOCKER_SOCKET_MOUNT_REJECTED" in priv.security_violations

    # Verify no leftover hinaa_box_* container
    ps = subprocess.run(
        ["docker", "ps", "-a", "--filter", "name=hinaa_box_", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert ps.stdout.strip() == ""


def test_coding_service_fails_closed_when_docker_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    svc = CodingService(storage_dir=tmp_path / "tasks")

    no_docker_report = IsolationHealthReport(
        primary_backend=IsolationBackendType.RESTRICTED_HOST_PROCESS,
        available_backends=[IsolationBackendType.RESTRICTED_HOST_PROCESS],
        security_level=SecurityLevel.RESTRICTED,
        can_execute_untrusted_code=False,
    )
    monkeypatch.setattr(svc, "get_sandbox_status", lambda: no_docker_report)

    spec_hi = CodingTaskSpec(
        task_id="docker-fail-closed-01",
        objective="Must not silently fall back to host",
        workspace_path=str(ws),
        require_high_security=True,
    )
    with pytest.raises(PermissionError, match="Refusing silent host-process fallback"):
        svc.create_task(spec_hi)

    # Low-security task honestly selects and reports RestrictedProcessAdapter
    spec_lo = CodingTaskSpec(
        task_id="host-honest-01",
        objective="Trusted host execution",
        workspace_path=str(ws),
        require_high_security=False,
    )
    loop_lo = svc.create_task(spec_lo)
    assert isinstance(loop_lo.sandbox, RestrictedProcessAdapter)
    assert loop_lo.status.backend_type == IsolationBackendType.RESTRICTED_HOST_PROCESS


def test_coding_service_fails_closed_when_local_image_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    svc = CodingService(storage_dir=tmp_path / "tasks")

    docker_report = IsolationHealthReport(
        primary_backend=IsolationBackendType.DOCKER_CONTAINER,
        available_backends=[IsolationBackendType.DOCKER_CONTAINER, IsolationBackendType.RESTRICTED_HOST_PROCESS],
        security_level=SecurityLevel.HIGH,
        can_execute_untrusted_code=True,
    )
    monkeypatch.setattr(svc, "get_sandbox_status", lambda: docker_report)
    monkeypatch.setattr(RuntimeDiscovery, "probe_docker_image", classmethod(lambda cls, img="python:3.11-slim": False))

    spec_hi = CodingTaskSpec(
        task_id="docker-no-image-01",
        objective="Must not pull or fall back silently",
        workspace_path=str(ws),
        require_high_security=True,
    )
    with pytest.raises(PermissionError, match="Refusing silent host-process fallback"):
        svc.create_task(spec_hi)


def test_resume_task_fails_closed_without_docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if not _docker_local_ready():
        pytest.skip("Docker daemon or local python:3.11-slim image not available")

    ws = tmp_path / "ws"
    ws.mkdir()
    store_dir = tmp_path / "tasks"
    svc1 = CodingService(storage_dir=store_dir)
    spec = CodingTaskSpec(
        task_id="resume-hi-01",
        objective="Persist high-security task",
        workspace_path=str(ws),
        require_high_security=True,
    )
    svc1.create_task(spec)

    # Simulate restart where Docker is now down
    svc2 = CodingService(storage_dir=store_dir)
    no_docker_report = IsolationHealthReport(
        primary_backend=IsolationBackendType.RESTRICTED_HOST_PROCESS,
        available_backends=[IsolationBackendType.RESTRICTED_HOST_PROCESS],
        security_level=SecurityLevel.RESTRICTED,
        can_execute_untrusted_code=False,
    )
    monkeypatch.setattr(svc2, "get_sandbox_status", lambda: no_docker_report)
    with pytest.raises(PermissionError, match="Refusing silent host-process fallback"):
        svc2.resume_task("resume-hi-01")
