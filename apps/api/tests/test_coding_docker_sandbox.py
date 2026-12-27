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


@pytest.mark.asyncio
async def test_multifile_project_fail_repair_pass_in_docker(tmp_path: Path) -> None:
    """End-to-end nontrivial multi-file project: snapshot -> buggy patch -> failing Docker test -> repair -> pass."""
    if not _docker_local_ready():
        pytest.skip("Docker daemon or local python:3.11-slim image not available")

    ws = tmp_path / "ledger_app"
    (ws / "src").mkdir(parents=True)
    (ws / "tests").mkdir(parents=True)
    (ws / "src" / "__init__.py").write_text("", encoding="utf-8")
    (ws / "src" / "money.py").write_text(
        "def format_cents(cents: int) -> str:\n"
        "    return f'${cents / 100:.2f}'\n",
        encoding="utf-8",
    )
    (ws / "src" / "cart.py").write_text(
        "from src.money import format_cents\n\n"
        "def total_cents(items: list[dict]) -> int:\n"
        "    return sum(i['price_cents'] * i.get('qty', 1) for i in items)\n\n"
        "def summary(items: list[dict]) -> str:\n"
        "    return format_cents(total_cents(items))\n",
        encoding="utf-8",
    )
    (ws / "tests" / "test_cart.py").write_text(
        "import unittest\n"
        "from src.cart import total_cents, summary\n\n"
        "class TestCart(unittest.TestCase):\n"
        "    def test_total_with_qty(self):\n"
        "        items = [{'price_cents': 500, 'qty': 2}, {'price_cents': 250, 'qty': 1}]\n"
        "        self.assertEqual(total_cents(items), 1250)\n"
        "        self.assertEqual(summary(items), '$12.50')\n\n"
        "    def test_discount_floors_at_zero(self):\n"
        "        items = [{'price_cents': 500, 'qty': 1}, {'price_cents': -900, 'qty': 1}]\n"
        "        self.assertEqual(total_cents(items), 0)\n\n"
        "if __name__ == '__main__':\n"
        "    unittest.main()\n",
        encoding="utf-8",
    )

    store_dir = tmp_path / "tasks"
    svc = CodingService(storage_dir=store_dir)
    spec = CodingTaskSpec(
        task_id="multifile-repair-01",
        objective="Floor cart total at zero while preserving qty math",
        workspace_path=str(ws),
        require_high_security=True,
        max_repair_iterations=2,
    )
    loop = svc.create_task(spec)
    assert isinstance(loop.sandbox, DockerContainerAdapter)
    assert loop.status.backend_type == IsolationBackendType.DOCKER_CONTAINER

    status = await loop.execute_task(
        target_file="src/cart.py",
        target_content="    return sum(i['price_cents'] * i.get('qty', 1) for i in items)",
        # Induced bug: drops qty multiplier -> fails test_total_with_qty in Docker!
        replacement_content="    return max(0, sum(i['price_cents'] for i in items))",
        test_command=["python3", "-m", "unittest", "discover", "-s", "tests", "-v"],
        repair_patches=[
            {
                "target_file": "src/cart.py",
                "target_content": "    return max(0, sum(i['price_cents'] for i in items))",
                "replacement_content": "    return max(0, sum(i['price_cents'] * i.get('qty', 1) for i in items))",
            }
        ],
    )
    assert status.backend_type == IsolationBackendType.DOCKER_CONTAINER
    assert status.state.value == "COMPLETED", f"state={status.state} err={status.error}"
    assert len(status.step_results) == 2
    assert status.step_results[0].exit_code == 1
    assert status.step_results[1].exit_code == 0
    assert any("exit code 0" in ev for ev in status.verification_evidence)
    events = svc.get_events("multifile-repair-01")
    event_types = [e.type for e in events]
    assert "run.started" in event_types
    assert "run.completed" in event_types
    assert "max(0, sum(i['price_cents'] * i.get('qty', 1) for i in items))" in (ws / "src" / "cart.py").read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_execute_goal_feedback_repair_loop_in_docker(tmp_path: Path) -> None:
    """Verify execute_goal feeds REAL Docker failure logs back into the planner (no repair_patches).

    Uses a deterministic mock planner (NOT a live LLM) to prove the loop contract deterministically:
    attempt 0 runs a buggy edit -> Docker unittest fails (exit 1) -> stderr is fed back into
    execute_goal's repair prompt -> planner diagnoses AssertionError and fixes src/cart.py ->
    Docker unittest passes (exit 0).
    """
    if not _docker_local_ready():
        pytest.skip("Docker daemon or local python:3.11-slim image not available")

    ws = tmp_path / "calc_app"
    (ws / "src").mkdir(parents=True)
    (ws / "tests").mkdir(parents=True)
    (ws / "src" / "__init__.py").write_text("", encoding="utf-8")
    (ws / "src" / "tax.py").write_text(
        "def add_tax(cents: int, rate_pct: int) -> int:\n"
        "    return cents + (cents * rate_pct) // 100\n",
        encoding="utf-8",
    )
    (ws / "tests" / "test_tax.py").write_text(
        "import unittest\n"
        "from src.tax import add_tax\n\n"
        "class TestTax(unittest.TestCase):\n"
        "    def test_ten_percent(self):\n"
        "        self.assertEqual(add_tax(1000, 10), 1100)\n"
        "    def test_zero_floor(self):\n"
        "        self.assertEqual(add_tax(-500, 10), 0)\n\n"
        "if __name__ == '__main__':\n"
        "    unittest.main()\n",
        encoding="utf-8",
    )

    seen_goals: list[str] = []

    async def deterministic_planner(transcript, step_num):
        text = str(transcript)
        if step_num == 1:
            seen_goals.append(text)
            if "FAILED in DOCKER_CONTAINER" not in text:
                # Attempt 0: finish immediately so Docker runs and exposes the real failing test.
                return {"action": "final", "summary": "Running baseline verification in Docker."}
            # Attempt 1: diagnose the real Docker failure log and patch src/tax.py!
            assert "AssertionError" in text
            return {
                "action": "call_tool",
                "tool": "workspace_write_file",
                "arguments": {
                    "file_path": "src/tax.py",
                    "content": (
                        "def add_tax(cents: int, rate_pct: int) -> int:\n"
                        "    return max(0, cents + (cents * rate_pct) // 100)\n"
                    ),
                    "overwrite": True,
                },
            }
        return {"action": "final", "summary": "Fixed negative-cents floor after Docker AssertionError."}

    svc = CodingService(storage_dir=tmp_path / "tasks")
    spec = CodingTaskSpec(
        task_id="goal-repair-docker-01",
        objective="Ensure add_tax floors negative inputs at 0 and passes unit tests.",
        workspace_path=str(ws),
        require_high_security=True,
        max_repair_iterations=2,
    )
    loop = svc.create_task(spec)
    assert isinstance(loop.sandbox, DockerContainerAdapter)

    status = await loop.execute_goal(
        planner=deterministic_planner,
        test_command=["python3", "-m", "unittest", "discover", "-s", "tests", "-v"],
        max_steps=4,
        allowed_tools={"workspace_write_file"},
    )
    assert status.backend_type == IsolationBackendType.DOCKER_CONTAINER
    assert status.state.value == "COMPLETED", f"state={status.state} err={status.error}"
    assert status.current_iteration == 1
    assert len(status.step_results) == 2
    assert status.step_results[0].exit_code == 1
    assert "AssertionError" in (status.step_results[0].stderr + status.step_results[0].stdout)
    assert status.step_results[1].exit_code == 0
    assert any("DOCKER_CONTAINER" in ev and "exit 0" in ev for ev in status.verification_evidence)
    assert any(e.type == "repair.started" for e in svc.get_events("goal-repair-docker-01"))
    assert "max(0," in (ws / "src" / "tax.py").read_text(encoding="utf-8")


