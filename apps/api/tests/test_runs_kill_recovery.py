"""Hard-kill the real API, then restart using the same durable database.

These tests are not marked manual/slow and run in both full CI jobs.
The Postgres CI environment uses its actual Postgres URL.
"""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import httpx
import pytest

HELPER = Path(__file__).parent / "helpers" / "run_kill_api.py"
HEADERS = {"X-HINAA-Dev-User": "kill-owner"}


def wait_for(predicate, timeout=75):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except httpx.HTTPError, OSError:
            pass
        time.sleep(0.05)
    raise AssertionError("Timed out waiting for real API state")


@pytest.mark.parametrize("kill_point", ["after_write", "pending_approval"])
def test_hard_kill_resume_has_zero_duplicate_side_effects(tmp_path, kill_point):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    target = tmp_path / "output.txt"
    counter = tmp_path / "write-count.txt"
    marker = tmp_path / "write-barrier.txt"
    env = dict(os.environ)
    for name in list(env):
        if "API_KEY" in name.upper() or "API_KEYS" in name.upper():
            env[name] = ""
    database = os.environ.get("HINAA_TEST_DATABASE_URL") or "sqlite+pysqlite:///" + str(
        tmp_path / "api.db"
    )
    env.update(
        {
            "PYTHONUTF8": "1",
            "HINAA_PROVIDER_MODE": "mock",
            "HINAA_AUTH_MODE": "dev",
            "HINAA_PERSISTENCE_ENABLED": "true",
            "HINAA_DATABASE_URL": database,
            "HINAA_DATA_DIR": str(tmp_path / "data"),
            "HINAA_LOCAL_WORKSPACE_DIR": str(tmp_path / "workspace"),
            "HINAA_IDENTITY_PATH": str(tmp_path / "identity.json"),
            "HINAA_VMC_PORT": "0",
            "HINAA_REMINDER_SCHEDULER_ENABLED": "false",
            "HINAA_NEWS_SCHEDULER_ENABLED": "false",
            "HINAA_AUTOPILOT_SCHEDULER_ENABLED": "false",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "KILL_TEST_PORT": str(port),
            "KILL_TEST_TARGET": str(target),
            "KILL_TEST_COUNTER": str(counter),
        }
    )
    if kill_point == "after_write":
        env.update(HINAA_RUN_TESTING="1", HINAA_RUN_TEST_WRITE_BARRIER=str(marker))
    process = None
    log = (tmp_path / "api.log").open("wb")
    client = httpx.Client(
        base_url=f"http://127.0.0.1:{port}", headers=HEADERS, timeout=60, trust_env=False
    )

    def start():
        nonlocal process
        process = subprocess.Popen(
            [sys.executable, "-u", str(HELPER)],
            cwd=tmp_path,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )

        def alive():
            if process.poll() is not None:
                log.flush()
                raise AssertionError(
                    "API exited: "
                    + (tmp_path / "api.log").read_text(encoding="utf8", errors="replace")[-6000:]
                )
            return client.get("/health/live").status_code == 200

        wait_for(alive)

    def kill():
        process.kill()  # SIGKILL / TerminateProcess: no lifespan cleanup.
        process.wait(timeout=15)

    body = {
        "toolName": "file_write",
        "parameters": {"file_path": str(target), "content": "one real side effect"},
        "idempotencyKey": "kill-" + kill_point,
        "confirmed": True,
        "approvalSource": "user",
    }
    try:
        start()
        challenge = client.post("/v1/tools/execute", json=body)
        assert challenge.status_code == 409, challenge.text
        data = challenge.json()
        token = data["approvalToken"]
        run_id = data["runtimeRunId"]
        assert client.get("/v1/runs/" + run_id).json()["status"] == "waiting_approval"
        if kill_point == "after_write":
            assert (
                client.post(
                    "/v1/tools/approvals/confirm", json={"approvalToken": token}
                ).status_code
                == 200
            )
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(
                    client.post, "/v1/tools/execute", json={**body, "approvalToken": token}
                )
                wait_for(marker.exists)
                assert target.read_text(encoding="utf8") == "one real side effect"
                assert counter.read_text(encoding="utf8").splitlines() == ["write"]
                kill()
                try:
                    future.result(timeout=15)
                except httpx.HTTPError:
                    pass
        else:
            assert not target.exists()
            kill()
        env.pop("HINAA_RUN_TESTING", None)
        env.pop("HINAA_RUN_TEST_WRITE_BARRIER", None)
        start()
        if kill_point == "pending_approval":
            assert client.get("/v1/runs/" + run_id).json()["status"] == "waiting_approval"
            assert (
                client.post(
                    "/v1/tools/approvals/confirm", json={"approvalToken": token}
                ).status_code
                == 200
            )
            result = client.post("/v1/tools/execute", json={**body, "approvalToken": token})
            assert result.status_code == 200, result.text
        result = wait_for(
            lambda: (
                view
                if (view := client.get("/v1/runs/" + run_id).json())["status"] == "succeeded"
                else None
            )
        )
        assert result["runId"] == run_id
        assert target.read_text(encoding="utf8") == "one real side effect"
        assert counter.read_text(encoding="utf8").splitlines() == ["write"]
        replay = client.get(f"/v1/runs/{run_id}/events", params={"follow": "false"})
        assert replay.status_code == 200
        assert "tool.result" in replay.text and "[DONE]" in replay.text
        # The old token cannot produce a second execution.
        assert (
            client.post("/v1/tools/execute", json={**body, "approvalToken": token}).status_code
            == 403
        )
        assert counter.read_text(encoding="utf8").splitlines() == ["write"]
    finally:
        if process and process.poll() is None:
            kill()
        client.close()
        log.close()
