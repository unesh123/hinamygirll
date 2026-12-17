from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

from hinaa_api.agent.contracts import RunStatus
from hinaa_api.config import Settings
from hinaa_api.main import create_app


def test_stream_turn_creates_and_completes_agent_run_when_enabled():
    settings = Settings(
        HINAA_PROVIDER_MODE="mock",
        HINAA_DATABASE_URL="sqlite+pysqlite:///:memory:",
        HINAA_AUTH_MODE="dev",
        HINAA_PERSISTENCE_ENABLED=True,
        HINAA_AGENT_RUNTIME_ENABLED=True,
        HINAA_VMC_PORT=0,
        _env_file=None,
    )
    app = create_app(settings)
    client = TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1:8000", headers={"X-HINAA-Dev-User":"stream-test"})
    runtime = app.state.agent_runtime

    r = client.post(
        "/v1/conversations/turns:stream",
        json={
            "sessionId": "sess-stream-1",
            # A slash command is an explicit agent request: plain chat no
            # longer routes to the agent runtime (81692fc), so this is the
            # request shape that must still produce a full agent lifecycle.
            "text": "/agent Tell me about Tokyo",
            "companionId": "hinaa",
            "language": "mixed",
            "providerMode": "mock",
        },
    )
    assert r.status_code == 200
    lines = [json.loads(line) for line in r.text.split("\n") if line.strip()]
    assert len(lines) > 0
    canonical = [line["event"] for line in lines if line.get("type") == "run.event"]
    event_types = [event["type"] for event in canonical]
    assert "run.started" in event_types
    assert "plan.created" in event_types
    assert "text.delta" in event_types
    assert canonical[-1]["type"] == "run.finished"
    assert canonical[-1]["payload"]["status"] == "succeeded"
    # A final answer with no proposed tool must not invent a tool step.
    assert "tool.call" not in event_types

    # Verify AgentRun was created and tracked to COMPLETED
    runs = list(runtime.runs.values())
    assert len(runs) >= 1
    # Runs are keyed by goal, and create_run stores the full text.
    stream_run = next((run for run in runs if run.goal.endswith("Tell me about Tokyo")), None)
    assert stream_run is not None
    assert stream_run.status == RunStatus.COMPLETED
    assert stream_run.started_at is not None
    assert stream_run.completed_at is not None

    # Verify persisted in SQLite
    if runtime.persistence:
        persisted = runtime.persistence.get_run(stream_run.run_id)
        assert persisted is not None
        assert persisted.status == RunStatus.COMPLETED
        assert persisted.completed_at is not None
        persisted_steps = runtime.get_steps(stream_run.run_id, stream_run.user_id)
        assert persisted_steps is not None
        assert persisted_steps == []
        persisted_events = runtime.get_events(stream_run.run_id, stream_run.user_id)
        assert persisted_events is not None
        assert [event.event_type for event in persisted_events][-1] == "run.finished"


def test_stream_turn_enforces_runtime_deadline_and_persists_failure():
    settings = Settings(
        HINAA_PROVIDER_MODE="mock",
        HINAA_DATABASE_URL="sqlite+pysqlite:///:memory:",
        HINAA_AUTH_MODE="dev",
        HINAA_PERSISTENCE_ENABLED=True,
        HINAA_AGENT_RUNTIME_ENABLED=True,
        HINAA_VMC_PORT=0,
        _env_file=None,
    )
    app = create_app(settings)
    runtime = app.state.agent_runtime
    runtime.run_timeout = 0.01

    async def never_finishes(*_args, **_kwargs):
        await asyncio.sleep(1)
    app.state.chat_loop.planner.propose = never_finishes
    client = TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1:8000", headers={"X-HINAA-Dev-User":"stream-test"})

    response = client.post(
        "/v1/conversations/turns:stream",
        json={
            "sessionId": "sess-stream-timeout",
            # Explicit agent request -- plain chat no longer reaches the agent
            # runtime, and this test exercises the agent run deadline.
            "text": "/agent Wait forever",
            "agentBudget": {"maxWallMs":10,"maxSteps":2},
            "companionId": "hinaa",
            "language": "mixed",
            "providerMode": "mock",
        },
    )

    assert response.status_code == 200
    lines = [json.loads(line) for line in response.text.split("\n") if line.strip()]
    canonical = [line["event"] for line in lines if line.get("type") == "run.event"]
    assert any(event["type"] == "error" and event["payload"]["code"] == "BUDGET_EXHAUSTED" for event in canonical)
    assert canonical[-1]["payload"]["status"] == "budget_exhausted"
    timed_out_run = next(run for run in runtime.runs.values() if run.goal.endswith("Wait forever"))
    assert timed_out_run.status == RunStatus.FAILED
    assert timed_out_run.failure_code == "BUDGET_EXHAUSTED"
    assert timed_out_run.completed_at is not None


def test_stream_turn_without_agent_runtime_enabled():
    settings = Settings(
        HINAA_PROVIDER_MODE="mock",
        HINAA_DATABASE_URL="sqlite+pysqlite:///:memory:",
        HINAA_AUTH_MODE="dev",
        HINAA_PERSISTENCE_ENABLED=True,
        HINAA_AGENT_RUNTIME_ENABLED=False,
        HINAA_VMC_PORT=0,
        _env_file=None,
    )
    app = create_app(settings)
    client = TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1:8000", headers={"X-HINAA-Dev-User":"stream-test"})

    r = client.post(
        "/v1/conversations/turns:stream",
        json={
            "sessionId": "sess-stream-disabled",
            "text": "Hello without agent runtime",
            "companionId": "hinaa",
            "language": "mixed",
            "providerMode": "mock",
        },
    )
    assert r.status_code == 200
    lines = [json.loads(line) for line in r.text.split("\n") if line.strip()]
    assert any(line.get("type") == "plan" for line in lines)
