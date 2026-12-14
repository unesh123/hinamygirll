"""Defect 5: the instant-action shortcut must not leave an orphaned brain task.

ConversationService.stream_turn started create_live_plan as an asyncio task and
then, on the instant-action path, returned without awaiting or cancelling it.
That task was an unowned LLM call, and it was also the only thing that wrote
"remind me ..." reminders, so whether a confirmed reminder existed depended on
a task nobody tracked. Now the instant path starts no task at all, writes the
reminder and the turn itself, and the full path awaits (or cancels) its task.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.main import create_app
from hinaa_api.services import ConversationService

USER = {"X-HINAA-Dev-User": "reminder-user"}


@pytest.fixture
def live_plan_calls(monkeypatch):
    calls: list[dict] = []
    original = ConversationService.create_live_plan

    async def spy(self, request, emit_delta, **kwargs):
        record = {"text": request.text, "finished": False}
        calls.append(record)
        result = await original(self, request, emit_delta, **kwargs)
        record["finished"] = True
        return result

    monkeypatch.setattr(ConversationService, "create_live_plan", spy)
    return calls


@pytest.fixture
def api(tmp_path, live_plan_calls):
    settings = Settings(
        HINAA_DATABASE_URL=f"sqlite:///{tmp_path / 'instant.db'}",
        HINAA_AUTH_MODE="dev",
        HINAA_PERSISTENCE_ENABLED=True,
        HINAA_PROVIDER_MODE="mock",
        HINAA_REMINDER_SCHEDULER_ENABLED=False,
        HINAA_LOCAL_WORKSPACE_DIR=tmp_path / "ws",
        HINAA_VMC_PORT=0,
        _env_file=None,
    )
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8000") as client:
        yield client


def _stream(client, text: str, convo: str):
    response = client.post(
        "/v1/conversations/turns:stream",
        json={"sessionId": convo, "conversationId": convo, "text": text, "providerMode": "mock"},
        headers=USER,
    )
    assert response.status_code == 200
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    assert not any(e.get("type") == "error" for e in events), events
    return events


def _plan(events):
    return next(e for e in events if e.get("type") == "plan")


def test_instant_reminder_starts_no_brain_task_and_still_creates_the_reminder(api, live_plan_calls) -> None:
    events = _stream(api, "remind me tomorrow at 9:00 am to stretch", "instant-reminder-1")
    plan = _plan(events)
    assert plan["provider"] == "deterministic-intent"
    assert live_plan_calls == [], "instant path must not start create_live_plan"

    request = next(t for t in plan["plan"]["toolRequests"] if t["toolName"] == "reminder.create")
    assert request["parameters"].get("id"), "the filed call carries the stored reminder id"

    reminders = api.get("/v1/reminders", headers=USER).json()
    assert [r["title"] for r in reminders] == ["Stretch"]
    assert reminders[0]["id"] == request["parameters"]["id"]
    assert reminders[0]["conversationId"] == "instant-reminder-1"


def test_instant_turn_is_persisted_without_the_orphan(api, live_plan_calls) -> None:
    _stream(api, "open netflix", "instant-open-1")
    assert live_plan_calls == []
    messages = api.get("/v1/conversations/instant-open-1/messages", headers=USER).json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[0]["content"] == "open netflix"


def test_full_path_task_is_awaited(api, live_plan_calls) -> None:
    events = _stream(api, "tell me something nice about rainy days", "full-path-1")
    assert _plan(events)["provider"] != "deterministic-intent"
    assert len(live_plan_calls) == 1
    assert live_plan_calls[0]["finished"] is True


def test_failed_instant_commit_falls_back_to_full_path(api, live_plan_calls, monkeypatch) -> None:
    def boom(self, request, requests, *, user_id):
        raise RuntimeError("reminder store unavailable")

    monkeypatch.setattr(ConversationService, "_commit_instant_actions", boom)
    events = _stream(api, "remind me tomorrow at 9:00 am to stretch", "instant-fallback-1")
    # No confirmation of an action that was not committed: the full path answers.
    assert len(live_plan_calls) == 1 and live_plan_calls[0]["finished"] is True
    assert _plan(events)["provider"] != "deterministic-intent"
