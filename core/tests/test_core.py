"""End-to-end tests against a fake xKiro that speaks the real streaming protocol."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from hina.agent import Agent
from hina.config import Settings
from hina.llm import XKiroClient
from hina.memory import Store
from hina.server import create_app
from hina.tools import Toolbox


def sse(chunks: list[dict]) -> bytes:
    return ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()


def text_reply(text: str) -> bytes:
    parts = [text[i:i + 5] for i in range(0, len(text), 5)]
    return sse([{"choices": [{"delta": {"content": p}}]} for p in parts] + [{"choices": [{"delta": {}, "finish_reason": "stop"}]}, {"choices": [], "usage": {"total_tokens": 42}}])


def tool_reply(name: str, args: dict, call_id: str = "call_1") -> bytes:
    raw = json.dumps(args)
    half = len(raw) // 2  # arguments arrive split across chunks, like the real API
    return sse([
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": call_id, "type": "function", "function": {"name": name, "arguments": raw[:half]}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": raw[half:]}}]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ])


class FakeXKiro:
    """Plays back scripted replies and records every request body."""

    def __init__(self, replies: list[tuple[int, bytes]]):
        self.replies = list(replies)
        self.requests: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        status, body = self.replies.pop(0)
        return httpx.Response(status, content=body, headers={"content-type": "text/event-stream"})


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    s = Settings(xkiro_api_key="test-key", xkiro_base_url="https://fake.xkiro/v1", model_fast="fast-model", model_deep="deep-model", data_dir=tmp_path)
    s.ensure_dirs()
    return s


def make_agent(settings: Settings, fake: FakeXKiro) -> tuple[Agent, Store]:
    store = Store(settings.db_path)
    llm = XKiroClient(settings.xkiro_api_key, settings.xkiro_base_url, transport=httpx.MockTransport(fake))
    return Agent(settings, store, llm, Toolbox(settings, store)), store


async def collect(agent: Agent, cid: str, text: str, mode: str = "fast") -> list[dict]:
    return [e async for e in agent.run(cid, text, mode)]


async def test_casual_chat_streams_text_and_uses_no_tools(settings):
    fake = FakeXKiro([(200, text_reply("Hey bro! What's up?"))])
    agent, store = make_agent(settings, fake)
    cid = store.new_conversation()
    events = await collect(agent, cid, "bro")
    assert "".join(e["delta"] for e in events if e["type"] == "text") == "Hey bro! What's up?"
    assert events[-1]["type"] == "done"
    assert not [e for e in events if e["type"] == "tool_start"]
    assert fake.requests[0]["model"] == "fast-model"
    assert fake.requests[0]["tools"], "tools must be offered to the model"


async def test_remember_tool_persists_and_shows_in_next_prompt(settings):
    fake = FakeXKiro([
        (200, tool_reply("remember", {"fact": "Okieee is an IQC engineer at V.S. Industry"})),
        (200, text_reply("Got it, saved.")),
        (200, text_reply("You're an IQC engineer.")),
    ])
    agent, store = make_agent(settings, fake)
    cid = store.new_conversation()
    events = await collect(agent, cid, "remember I'm an IQC engineer at V.S. Industry")
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["receipt"]["ok"] is True
    assert store.memories()[0]["fact"] == "Okieee is an IQC engineer at V.S. Industry"
    # the tool result went back to the model in the 2nd request
    second = fake.requests[1]["messages"]
    assert second[-1]["role"] == "tool" and json.loads(second[-1]["content"])["ok"] is True
    # a brand-new chat sees the memory in its system prompt
    cid2 = store.new_conversation()
    await collect(agent, cid2, "what's my job?")
    assert "IQC engineer" in fake.requests[2]["messages"][0]["content"]


async def test_failed_tool_gives_honest_receipt(settings):
    fake = FakeXKiro([(200, tool_reply("read_file", {"path": "missing.txt"})), (200, text_reply("That file doesn't exist."))])
    agent, store = make_agent(settings, fake)
    events = await collect(agent, store.new_conversation(), "read missing.txt")
    receipt = next(e for e in events if e["type"] == "tool_result")["receipt"]
    assert receipt["ok"] is False and "not found" in receipt["error"]


async def test_python_tool_runs_real_code(settings):
    fake = FakeXKiro([(200, tool_reply("run_python", {"code": "print(sum(range(101)))"})), (200, text_reply("5050"))])
    agent, store = make_agent(settings, fake)
    events = await collect(agent, store.new_conversation(), "sum 1..100")
    receipt = next(e for e in events if e["type"] == "tool_result")["receipt"]
    assert receipt["ok"] is True and receipt["stdout"].strip() == "5050"


async def test_files_round_trip_and_block_escape(settings):
    store = Store(settings.db_path)
    tb = Toolbox(settings, store)
    w = await tb.run("write_file", {"path": "notes/a.txt", "content": "hello"})
    assert w["ok"] is True
    r = await tb.run("read_file", {"path": "notes/a.txt"})
    assert r["content"] == "hello"
    bad = await tb.run("read_file", {"path": "../../etc/passwd"})
    assert bad["ok"] is False and "outside" in bad["error"]


async def test_bad_key_is_reported_not_hidden(settings):
    fake = FakeXKiro([(401, b'{"error":"invalid key"}')])
    agent, store = make_agent(settings, fake)
    events = await collect(agent, store.new_conversation(), "hi")
    assert events[-1]["type"] == "error" and "rejected the API key" in events[-1]["message"]


async def test_deep_mode_uses_deep_model_with_no_silent_switch(settings):
    fake = FakeXKiro([(403, b'{"error":"plan"}')])
    agent, store = make_agent(settings, fake)
    events = await collect(agent, store.new_conversation(), "think hard", mode="deep")
    assert fake.requests[0]["model"] == "deep-model"
    assert len(fake.requests) == 1, "must not retry on another model behind the user's back"
    assert events[-1]["type"] == "error"


async def test_step_limit_stops_runaway_loops(settings):
    settings.max_steps = 3
    fake = FakeXKiro([(200, tool_reply("list_files", {}, f"c{i}")) for i in range(3)])
    agent, store = make_agent(settings, fake)
    events = await collect(agent, store.new_conversation(), "loop forever")
    assert events[-1]["type"] == "error" and "Stopped after 3 steps" in events[-1]["message"]


def test_http_api_streams_and_saves_history(settings):
    fake = FakeXKiro([(200, tool_reply("run_python", {"code": "print(6*7)"})), (200, text_reply("It's 42."))])
    store = Store(settings.db_path)
    llm = XKiroClient(settings.xkiro_api_key, settings.xkiro_base_url, transport=httpx.MockTransport(fake))
    app = create_app(settings, llm=llm, toolbox=Toolbox(settings, store))
    client = TestClient(app)
    res = client.post("/api/chat", json={"message": "6 times 7?"})
    events = [json.loads(l[5:]) for l in res.text.split("\n\n") if l.startswith("data:")]
    cid = events[0]["id"]
    types = [e["type"] for e in events]
    assert types[:2] == ["conversation", "start"] and "tool_result" in types and types[-1] == "done"
    history = client.get(f"/api/conversations/{cid}").json()["messages"]
    assert [m["role"] for m in history] == ["user", "assistant", "tool", "assistant"]
    assert client.get("/").status_code == 200
    assert client.get("/api/health").json()["key_set"] is True


async def test_web_search_uses_exa_then_falls_back_honestly(settings):
    settings.exa_api_key = "exa-test"
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host == "api.exa.ai":
            assert request.headers["x-api-key"] == "exa-test"
            return httpx.Response(200, json={"results": [{"title": "V.S. Industry", "url": "https://vs-i.com/", "highlights": ["EMS in Senai"]}]})
        return httpx.Response(202, text="challenge")

    tb = Toolbox(settings, Store(settings.db_path), transport=httpx.MockTransport(handler))
    ok = await tb.run("web_search", {"query": "VS Industry"})
    assert ok["ok"] and ok["engine"] == "exa" and ok["results"][0]["url"] == "https://vs-i.com/"

    settings.exa_api_key = ""
    blocked = await tb.run("web_search", {"query": "VS Industry"})
    assert blocked["ok"] is False and "EXA_API_KEY" in blocked["error"]
