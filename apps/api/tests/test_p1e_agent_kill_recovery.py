"""Hard-kill autonomous agent execution, not the direct-tools endpoint."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import socket, subprocess, sys, time
import httpx
import pytest

HELPER = Path(__file__).parent / "helpers" / "agent_kill_api.py"


def wait_for(predicate, timeout=75):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except httpx.HTTPError, OSError, KeyError:
            pass
        time.sleep(0.05)
    raise AssertionError("Agent API did not reach the expected durable state")


@pytest.mark.parametrize("case", ["between_steps", "pending_approval"])
def test_agent_process_kill_recovers_without_duplicate_effects(tmp_path, case):
    with socket.socket() as socket_:
        socket_.bind(("127.0.0.1", 0))
        port = socket_.getsockname()[1]
    workspace = tmp_path / "workspace"
    counter = tmp_path / "effects.txt"
    marker = tmp_path / "between-steps.txt"
    env = dict(os.environ)
    for key in list(env):
        if "API_KEY" in key.upper() or "API_KEYS" in key.upper():
            env[key] = ""
    env.update(
        {
            "PYTHONUTF8": "1",
            "HINAA_PROVIDER_MODE": "mock",
            "HINAA_AUTH_MODE": "dev",
            "HINAA_PERSISTENCE_ENABLED": "true",
            "HINAA_DATABASE_URL": os.environ.get("HINAA_TEST_DATABASE_URL")
            or "sqlite+pysqlite:///" + str(tmp_path / "api.db"),
            "HINAA_LOCAL_WORKSPACE_DIR": str(workspace),
            "HINAA_DATA_DIR": str(tmp_path / "data"),
            "HINAA_IDENTITY_PATH": str(tmp_path / "identity.json"),
            "HINAA_VMC_PORT": "0",
            "HINAA_REMINDER_SCHEDULER_ENABLED": "false",
            "HINAA_NEWS_SCHEDULER_ENABLED": "false",
            "HINAA_AUTOPILOT_SCHEDULER_ENABLED": "false",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "KILL_TEST_PORT": str(port),
            "KILL_TEST_COUNTER": str(counter),
            "KILL_AGENT_CASE": case,
        }
    )
    if case == "between_steps":
        env.update(HINAA_RUN_TESTING="1", HINAA_AGENT_TEST_BETWEEN_STEPS=str(marker))
    process = None
    log = (tmp_path / "api.log").open("wb")
    client = httpx.Client(
        base_url="http://127.0.0.1:" + str(port),
        headers={"X-HINAA-Dev-User": "kill-agent-owner"},
        timeout=60,
        trust_env=False,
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

        def healthy():
            if process.poll() is not None:
                raise AssertionError(
                    (tmp_path / "api.log").read_text(encoding="utf8", errors="replace")[-7000:]
                )
            return client.get("/health/live").status_code == 200

        wait_for(healthy)

    def kill():
        process.kill()
        process.wait(timeout=15)

    def turn():
        return client.post(
            "/v1/conversations/turns:stream",
            json={
                "sessionId": "agent-kill",
                "text": "/agent complete the two-step offline task",
                "providerMode": "mock",
                "responseMode": "automation",
            },
        )

    try:
        start()
        if case == "between_steps":
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(turn)
                wait_for(marker.exists)
                run_id = marker.read_text(encoding="utf8")
                assert run_id.startswith("run_chat_"), "A visible marker must contain a complete run ID"
                assert (workspace / "first.txt").read_text(encoding="utf8") == "first once"
                assert not (workspace / "second.txt").exists()
                assert counter.read_text(encoding="utf8").splitlines() == ["first.txt"]
                kill()
                try:
                    future.result(timeout=15)
                except httpx.HTTPError:
                    pass
        else:
            import json

            response = turn()
            assert response.status_code == 200, response.text
            run_id = next(
                json.loads(line)["runId"]
                for line in response.text.splitlines()
                if json.loads(line).get("type") == "run.started"
            )
            state = client.get("/v1/runs/" + run_id + "/chat").json()
            assert state["status"] == "waiting_approval"
            token = state["pending"]["approvalId"]
            assert not counter.exists()
            kill()
        env.pop("HINAA_RUN_TESTING", None)
        env.pop("HINAA_AGENT_TEST_BETWEEN_STEPS", None)
        start()
        if case == "pending_approval":
            assert client.get("/v1/runs/" + run_id).json()["status"] == "waiting_approval"
            assert not counter.exists()
            approved = client.post("/v1/runs/" + run_id + "/approve", json={"approvalId": token})
            assert approved.status_code == 200, approved.text
        result = wait_for(
            lambda: (
                value
                if (value := client.get("/v1/runs/" + run_id).json()).get("status") == "succeeded"
                else None
            )
        )
        assert result["runId"] == run_id
        expected = ["first.txt", "second.txt"] if case == "between_steps" else ["approved.txt"]
        assert counter.read_text(encoding="utf8").splitlines() == expected
        if case == "between_steps":
            assert (workspace / "second.txt").read_text(encoding="utf8") == "second once"
        replay = client.get("/v1/runs/" + run_id + "/events?after=0&follow=false")
        assert replay.status_code == 200 and "tool.result" in replay.text
    finally:
        if process and process.poll() is None:
            kill()
        client.close()
        log.close()
