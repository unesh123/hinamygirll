"""/api/v1/brain/run must not be a way around the tool approval gate."""

from __future__ import annotations

import asyncio

from hinaa_api.brain.tool_gate import execute_brain_tool
from hinaa_api.tools.registry import ToolDefinition, registry

HIGH = "sec_test_brain_high_risk"
LOW = "sec_test_brain_low_risk"


def _definition(name: str, **overrides) -> ToolDefinition:
    base = dict(
        name=name,
        display_name=name,
        description="brain gate regression fixture",
        parameters={"target": {"type": "string"}},
        required_parameters=["target"],
    )
    base.update(overrides)
    return ToolDefinition(**base)


def _install(monkeypatch, seen):
    def make(name):
        async def handler(params):
            seen.append(name)
            return {"status": "success"}
        return handler

    monkeypatch.setitem(registry._tools, HIGH, _definition(HIGH, risk_tier=3, risk_level="high"))
    monkeypatch.setitem(registry._handlers, HIGH, make(HIGH))
    monkeypatch.setitem(registry._tools, LOW, _definition(LOW, risk_tier=1, risk_level="low", is_read_only=True))
    monkeypatch.setitem(registry._handlers, LOW, make(LOW))


def test_brain_run_refuses_tools_that_need_approval(monkeypatch) -> None:
    seen: list[str] = []
    _install(monkeypatch, seen)
    result = asyncio.run(execute_brain_tool(HIGH, {"target": "x"}, registry=registry))
    assert result["code"] == "TOOL_APPROVAL_REQUIRED"
    assert seen == []


def test_brain_run_still_runs_safe_tools(monkeypatch) -> None:
    seen: list[str] = []
    _install(monkeypatch, seen)
    result = asyncio.run(execute_brain_tool(LOW, {"target": "x"}, registry=registry))
    assert result == {"status": "success"}
    assert seen == [LOW]


def test_brain_run_reports_unknown_and_failing_tools(monkeypatch) -> None:
    async def boom(params):
        raise RuntimeError("disk full")

    monkeypatch.setitem(registry._tools, "sec_test_brain_boom", _definition("sec_test_brain_boom", is_read_only=True))
    monkeypatch.setitem(registry._handlers, "sec_test_brain_boom", boom)
    missing = asyncio.run(execute_brain_tool("no_such_tool_xyz", {}, registry=registry))
    failed = asyncio.run(execute_brain_tool("sec_test_brain_boom", {}, registry=registry))
    assert missing["code"] == "TOOL_NOT_FOUND"
    assert failed == {"status": "error", "code": "TOOL_FAILED", "error": "disk full"}
