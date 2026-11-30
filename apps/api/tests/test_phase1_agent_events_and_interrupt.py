"""Phase 1 tests: non-blocking event bus, SSE stream/stop endpoints, render progress, and interrupt safety."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import pytest

API_DIR = Path(__file__).resolve().parents[1]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from hinaa_api.agent.agentic_runner import AgenticLoopRunner
from hinaa_api.agent.live_agentic_service import (
    AgenticRunStore,
    build_agentic_messages,
    cancel_active_agentic_run,
    launch_background_agentic_job,
    subscribe_agentic_events,
)
from hinaa_api.tools.registry import ToolDefinition, registry


def test_build_agentic_messages_closes_dangling_tool_calls() -> None:
    transcript = [
        {"role": "user", "content": "Build dashboard"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "call_interrupted_1", "type": "function", "function": {"name": "workspace_write_file", "arguments": "{}"}}
            ],
        },
        {"role": "user", "content": "Actually change direction"},
    ]
    msgs = build_agentic_messages(set(), transcript, step_num=2, max_steps=8)
    tool_msgs = [m for m in msgs if m.get("role") == "tool"]
    assert len(tool_msgs) == 1
    assert tool_msgs[0]["tool_call_id"] == "call_interrupted_1"
    body = json.loads(tool_msgs[0]["content"])
    assert body["status"] == "cancelled"


@pytest.mark.asyncio
async def test_agentic_runner_emits_thought_render_progress_and_artifacts(tmp_path: Path) -> None:
    events: list[tuple[str, dict[str, Any]]] = []

    async def _on_event(name: str, payload: dict[str, Any]) -> None:
        events.append((name, payload))

    tool_name = "pdf_generate"
    assert registry.get(tool_name) is not None

    call_idx = 0

    async def _planner(_transcript: list[dict[str, Any]], step: int) -> str:
        nonlocal call_idx
        call_idx += 1
        if step == 1:
            return json.dumps({
                "action": "call_tool",
                "tool": "pdf_generate",
                "arguments": {
                    "title": "Phase One Event Verification",
                    "author": "HINAA",
                    "markdown_content": "# Phase 1 Brief\n\nDetailed prose explaining event architecture.\n\n## Details\n\nVerified stream table and checks.",
                    "theme": "minimal_swiss",
                    "style": "technical",
                },
                "thought": "Planning technical PDF generation with live progress telemetry.",
                "rationale": "Generate PDF artifact and emit render progress events.",
            })
        return json.dumps({
            "action": "final",
            "summary": "Generated verified PDF document.",
        })

    runner = AgenticLoopRunner(max_steps=4, workspace_root=str(tmp_path))
    result = await runner.run(
        goal="Create a technical PDF brief",
        planner=_planner,
        allowed_tools={"pdf_generate"},
        on_event=_on_event,
        run_id="run-phase1-events",
    )
    assert result.status == "completed"
    names = [n for n, _ in events]
    assert "thought.delta" in names
    assert "tool.started" in names
    assert "render.progress" in names
    assert "tool.completed" in names
    assert "artifact.ready" in names
    assert "agentic.completed" in names

    rp_events = [p for n, p in events if n == "render.progress"]
    assert rp_events[0]["pct"] == pytest.approx(0.2)
    assert rp_events[-1]["pct"] == pytest.approx(1.0)


@pytest.mark.asyncio
async def test_background_session_stream_and_cancel_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx
    from hinaa_api.config import Settings
    from hinaa_api.main import create_app

    monkeypatch.setenv("HINAA_AGENTIC_RUNS_DIR", str(tmp_path / "runs"))
    app = create_app(Settings(provider_mode="mock"))

    run_id = "sess-phase1-cancel"
    rec = launch_background_agentic_job(
        goal="Inspect workspace mock",
        router=None,
        settings=Settings(provider_mode="mock"),
        provider_mode="mock",
        user_id="test_user",
        workspace_root=str(tmp_path),
        run_id=run_id,
    )
    assert rec.run_id == run_id

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        stop_res = await client.post(f"/api/v1/sessions/{run_id}/stop")
        assert stop_res.status_code == 200
        assert stop_res.json()["sessionId"] == run_id

        await asyncio.sleep(0.05)
        sse_res = await client.get(f"/api/v1/sessions/{run_id}/events", timeout=5.0)
        assert sse_res.status_code == 200
        assert "text/event-stream" in sse_res.headers.get("content-type", "")
        assert "data:" in sse_res.text
