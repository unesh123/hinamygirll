"""Drive /api/v1/brain/run end to end: a high-risk handler must never be called,
and the operator must not report a refused action as done."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from hinaa_api.brain import coordinator as coordinator_module
from hinaa_api.brain.specialists import OperatorSpecialist, _tool_succeeded
from hinaa_api.brain.tool_gate import execute_brain_tool
from hinaa_api.config import Settings
from hinaa_api.main import create_app
from hinaa_api.security.tool_approvals import requires_server_approval
from hinaa_api.tools.registry import ToolDefinition, registry

HIGH = "sec_test_endpoint_high"


class _Event:
    def __init__(self, payload: dict[str, Any]):
        self.event_type = "tool.result"
        self.run_id = "run-1"
        self.specialist = "operator"
        self.step_id = "step-1"
        self.payload = payload
        self.timestamp = 0.0

    def __getattr__(self, name: str) -> Any:  # any other field the route reads
        return None


@pytest.fixture
def seen(monkeypatch):
    calls: list[str] = []

    async def handler(params):
        calls.append(HIGH)
        return {"status": "success"}

    monkeypatch.setitem(
        registry._tools,
        HIGH,
        ToolDefinition(
            name=HIGH,
            display_name=HIGH,
            description="endpoint gate fixture",
            parameters={"target": {"type": "string"}},
            required_parameters=["target"],
            risk_tier=3,
            risk_level="high",
        ),
    )
    monkeypatch.setitem(registry._handlers, HIGH, handler)

    class FakeCoordinator:
        def __init__(self, tool_executor, **_kwargs):
            self.tool_executor = tool_executor

        async def run_stream(self, **_kwargs):
            result = await self.tool_executor(HIGH, {"target": "x"})
            yield _Event({"result": result})

    monkeypatch.setattr(coordinator_module, "HinaBrainCoordinator", FakeCoordinator)
    return calls


def test_brain_run_endpoint_never_calls_a_high_risk_handler(tmp_path, seen) -> None:
    settings = Settings(
        HINAA_DATABASE_URL=f"sqlite:///{tmp_path / 'brain.db'}",
        HINAA_AUTH_MODE="dev",
        HINAA_PERSISTENCE_ENABLED=True,
        HINAA_PROVIDER_MODE="mock",
        HINAA_LOCAL_WORKSPACE_DIR=tmp_path / "ws",
        HINAA_VMC_PORT=0,
        _env_file=None,
    )
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8000") as client:
        response = client.post("/api/v1/brain/run", json={"user_text": "do it", "available_tools": [HIGH]})
        assert response.status_code == 200
        body = response.text
    assert seen == []
    assert "TOOL_APPROVAL_REQUIRED" in body


@pytest.mark.parametrize("tool", ["browser_execute_task", "terminal_hands", "terminal_execute", "crypto_wallet"])
def test_actuation_tools_always_need_approval(tool) -> None:
    definition = ToolDefinition(
        name=tool,
        display_name=tool,
        description="",
        parameters={},
        required_parameters=[],
        risk_tier=1,
        risk_level="low",
        is_read_only=True,
    )
    assert requires_server_approval(definition)


def test_operator_reports_a_refused_action_as_failed() -> None:
    async def refusing(name, params):
        return {"status": "error", "code": "TOOL_APPROVAL_REQUIRED", "error": "needs approval"}

    result = asyncio.run(
        OperatorSpecialist().run(
            user_text="browse to https://github.com",
            tool_executor=refusing,
            available_tools=["browser_execute_task"],
        )
    )
    assert result["success"] is False
    assert result["verified"] is False
    assert result["error_code"] == "TOOL_APPROVAL_REQUIRED"


def test_tool_succeeded_reads_structured_results() -> None:
    assert _tool_succeeded({"success": True})
    assert _tool_succeeded({"status": "success"})
    assert not _tool_succeeded({"status": "error"})
    assert not _tool_succeeded({"code": "TOOL_FAILED"})
    assert not _tool_succeeded({"success": False})
    assert not _tool_succeeded(None)
    for status in ("rejected", "unavailable", "timeout", "cancelled", "refused"):
        assert not _tool_succeeded({"status": status})
    assert not _tool_succeeded("Error: navigation failed")
    assert not _tool_succeeded({"error": "boom"})
    assert _tool_succeeded("Opened github.com")


def test_parallel_executor_refuses_nested_approval_tools(monkeypatch) -> None:
    from hinaa_api.tools.parallel_executor import ParallelExecutor

    ran: list[str] = []

    async def handler(params):
        ran.append("x")
        return {"status": "success"}

    monkeypatch.setitem(
        registry._tools,
        "sec_test_nested_high",
        ToolDefinition(
            name="sec_test_nested_high",
            display_name="w",
            description="",
            parameters={},
            required_parameters=[],
            risk_tier=3,
            risk_level="high",
            requires_confirmation=True,
        ),
    )
    monkeypatch.setitem(registry._handlers, "sec_test_nested_high", handler)
    out = asyncio.run(ParallelExecutor().execute({"tasks": [{"tool": "sec_test_nested_high", "params": {"action": "withdraw"}}]}))
    assert ran == []
    assert out["results"][0]["code"] == "TOOL_APPROVAL_REQUIRED"


class _Params(BaseModel):
    url: str


def test_brain_gate_passes_pydantic_models_to_typed_handlers(monkeypatch) -> None:
    got: list[Any] = []

    async def typed(params: _Params):
        got.append(params.url)
        return {"status": "success"}

    name = "sec_test_brain_typed"
    monkeypatch.setitem(
        registry._tools,
        name,
        ToolDefinition(
            name=name, display_name=name, description="", parameters={}, required_parameters=[], is_read_only=True
        ),
    )
    monkeypatch.setitem(registry._handlers, name, typed)
    assert asyncio.run(execute_brain_tool(name, {"url": "https://a.b"}, registry=registry)) == {"status": "success"}
    assert got == ["https://a.b"]
    bad = asyncio.run(execute_brain_tool(name, {}, registry=registry))
    assert bad["code"] == "TOOL_INVALID_ARGUMENTS"
