"""Hina's agent finds tools by meaning-ish keywords, can use what it finds, and starts on engineering asks."""

from __future__ import annotations

import asyncio
import json

from hinaa_api.models import ToolRequest
from hinaa_api.prompts import build_plan_from_text
from hinaa_api.providers.base import ProviderResult
from hinaa_api.providers.mock import MockLLMProvider
from hinaa_api.tools.agent_files import ToolSearchParams, agent_tool_search
from hinaa_api.tools.registry import registry


def _search(query):
    from hinaa_api.tools import load_all_tools

    load_all_tools()
    return [t["name"] for t in asyncio.run(agent_tool_search(ToolSearchParams(query=query)))["tools"]]


def test_tool_search_ranks_by_name_first_and_ignores_filler_words():
    video = _search("render a video")
    assert video and any(name in video[:3] for name in ("make_video", "render_html_video"))
    assert _search("the and of please") == []
    music = _search("compose music")
    assert music[0] == "compose_music"


class SearchThenUse(MockLLMProvider):
    """Step 1 searches for a tool, step 2 uses the gated tool it found, step 3 finishes."""

    def __init__(self):
        self.calls = 0

    async def create_plan(self, text, companion_id, language, history, prompt=None):
        self.calls += 1
        plan = build_plan_from_text(text="Done.", companion_id=companion_id, language=language, depth="conversational")
        if 'tool="agent_tool_search"' not in prompt.user_contents:
            plan.toolRequests = [ToolRequest(toolName="agent_tool_search", parameters={"query": "image search"})]
        elif 'tool="image_search"' not in prompt.user_contents:
            plan.toolRequests = [ToolRequest(toolName="image_search", parameters={"query": "momo stall"})]
        return ProviderResult(plan, self.id, 1)


def _stream(client, text, **extra):
    body = {"sessionId": "p2g-" + str(abs(hash(text))), "text": text, "providerMode": "mock", **extra}
    response = client.post("/v1/conversations/turns:stream", json=body)
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def test_a_gated_tool_found_by_search_is_usable_in_the_same_task(client, monkeypatch):
    model = SearchThenUse()
    monkeypatch.setattr(client.app.state.service.router, "mock_llm", model)
    seen = []

    async def fake_image_search(params):
        seen.append(getattr(params, "query", None) or (params or {}).get("query"))
        return {"images": [], "ok": True}

    monkeypatch.setitem(registry._handlers, "image_search", fake_image_search)
    events = _stream(client, "/agent prepare mood board material for my momo stall", responseMode="automation")
    run_id = next(e["runId"] for e in events if e["type"] == "run.started")
    status = client.get("/v1/runs/" + run_id).json()["status"]
    # Without the fix the found tool was dropped by the gate and the run failed; now it
    # reaches policy, which still holds it for the owner's approval.
    assert status == "waiting_approval", status
    assert model.calls >= 2 and "image_search" in json.dumps(events)


class Finish(MockLLMProvider):
    async def create_plan(self, text, companion_id, language, history, prompt=None):
        return ProviderResult(build_plan_from_text(text="Done.", companion_id=companion_id, language=language,
                                                   depth="conversational"), self.id, 1)


def test_engineering_asks_start_agent_work_and_small_talk_does_not(client, monkeypatch):
    monkeypatch.setattr(client.app.state.service.router, "mock_llm", Finish())
    def agent(ask):
        return any(e["type"] == "run.started" and e.get("mode") == "agent" for e in _stream(client, ask))

    for ask in ("fix the bug in my login function", "run the tests and tell me what fails",
                "open a pull request for the new feature"):
        assert agent(ask), ask
    assert not agent("hi hina, how was your day?")
    assert not agent("what is the capital of france")
