import asyncio
import pytest
from hinaa_api.tools.subagent import invoke_subagent_handler, _SUBAGENT_SEMAPHORE


@pytest.mark.asyncio
async def test_subagent_concurrency_guard():
    """Verify max 3 parallel subagents can acquire the semaphore."""
    # The semaphore initial value is 3
    assert _SUBAGENT_SEMAPHORE._value == 3

    # Acquire 3 slots
    await _SUBAGENT_SEMAPHORE.acquire()
    await _SUBAGENT_SEMAPHORE.acquire()
    await _SUBAGENT_SEMAPHORE.acquire()
    assert _SUBAGENT_SEMAPHORE._value == 0

    # 4th acquire cannot proceed immediately without blocking
    acquired_fourth = False

    async def try_acquire():
        nonlocal acquired_fourth
        await _SUBAGENT_SEMAPHORE.acquire()
        acquired_fourth = True
        _SUBAGENT_SEMAPHORE.release()

    task = asyncio.create_task(try_acquire())
    await asyncio.sleep(0.05)
    assert not acquired_fourth

    # Release one slot, then 4th acquires
    _SUBAGENT_SEMAPHORE.release()
    await asyncio.sleep(0.05)
    assert acquired_fourth

    # Release remaining 2 slots
    _SUBAGENT_SEMAPHORE.release()
    _SUBAGENT_SEMAPHORE.release()
    assert _SUBAGENT_SEMAPHORE._value == 3


@pytest.mark.asyncio
async def test_subagent_permission_clamping(monkeypatch):
    """Subagent cannot request tools outside parent safe permissions."""
    from hinaa_api.agent.react_runner import AutonomousReActRunner
    from hinaa_api.agent.state import AgentResult

    # Mock runner.run to return instantly
    async def mock_run(self, *args, **kwargs):
        return AgentResult(
            goal_id="g_test",
            status="completed",
            steps_executed=[],
            final_answer="Subtask completed cleanly",
        )
    monkeypatch.setattr(AutonomousReActRunner, "run", mock_run)

    events = []

    async def mock_emit(event: str, data: dict):
        events.append((event, data))

    # Request dangerous tool 'terminal_execute' in allowed_tools
    res = await invoke_subagent_handler(
        task="Test task",
        allowed_tools=["read_file", "terminal_execute", "format_disk"],
        budget=10,  # should clamp to 8
        role="tester",
        emit_event=mock_emit,
    )

    # Check that started event recorded clamped tools and budget
    start_event = next(d for e, d in events if e == "subagent.started")
    assert start_event["budget"] == 8  # Clamped to max 8
    # Dangerous tools stripped: only 'read_file' kept
    assert start_event["allowedTools"] == ["read_file"]
    assert res["ok"] is True
    assert res["role"] == "tester"
