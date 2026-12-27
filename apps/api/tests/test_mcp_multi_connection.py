"""Local fixture tests for multi-connection MCP discovery, routing, gating, and user control."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hinaa_api.cognitive.tool_search import ToolSearchEngine
from hinaa_api.errors import HinaaError
from hinaa_api.integrations_hub import endpoints as hub_endpoints
from hinaa_api.integrations_hub import mcp_agent_tools, mcp_service
from hinaa_api.integrations_hub.mcp_store import McpServerConfig, McpStore
from hinaa_api.tools.registry import registry


def _make_fixture_transport(servers: dict[str, dict[str, Any]]) -> httpx.MockTransport:
    """In-memory JSON-RPC 2.0 HTTP transport simulating multiple local MCP servers."""

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            return httpx.Response(204)
        body = json.loads(request.content.decode("utf-8"))
        host = request.url.host
        cfg = servers.get(host)
        if cfg is None or cfg.get("fail"):
            return httpx.Response(503, json={"error": "fixture server unavailable"})

        method = body.get("method")
        rid = body.get("id")
        if method == "initialize":
            return httpx.Response(
                200,
                headers={"Mcp-Session-Id": f"sess-{host}"},
                json={"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2025-06-18", "capabilities": {}}},
            )
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            return httpx.Response(
                200,
                json={"jsonrpc": "2.0", "id": rid, "result": {"tools": cfg["tools"]}},
            )
        if method == "tools/call":
            params = body.get("params") or {}
            tname = params.get("name")
            args = params.get("arguments") or {}
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": rid,
                    "result": {
                        "content": [{"type": "text", "text": f"{host}:{tname}:{json.dumps(args, sort_keys=True)}"}],
                        "isError": False,
                    },
                },
            )
        return httpx.Response(404, json={"error": "unknown method"})

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_multi_connection_refresh_all_and_routing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = McpStore(tmp_path / "servers.json")
    fixtures = {
        "alpha.test": {
            "tools": [
                {"name": "render_note", "description": "Render note", "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
                {"name": "shared_ping", "description": "Ping alpha", "inputSchema": {"type": "object", "properties": {}}},
            ]
        },
        "beta.test": {
            "tools": [
                {"name": "search_docs", "description": "Search docs", "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}},
                {"name": "shared_ping", "description": "Ping beta", "inputSchema": {"type": "object", "properties": {}}},
            ]
        },
        "broken.test": {"fail": True, "tools": []},
    }
    monkeypatch.setattr(mcp_service, "http_transport", _make_fixture_transport(fixtures))

    store.upsert(McpServerConfig(name="alpha", transport="http", url="https://alpha.test/mcp", enabled=True, trusted=True))
    store.upsert(McpServerConfig(name="beta", transport="http", url="https://beta.test/mcp", enabled=True, trusted=False))
    store.upsert(McpServerConfig(name="broken", transport="http", url="https://broken.test/mcp", enabled=True, trusted=False))
    store.upsert(McpServerConfig(name="paused", transport="http", url="https://alpha.test/mcp", enabled=False, trusted=False))

    summary = await mcp_service.refresh_all(store=store)
    assert summary["total"] == 4
    assert summary["succeeded"] == 2
    assert summary["failed"] == 1
    assert summary["skipped"] == 1
    assert summary["syncedToolCount"] == 4

    status = mcp_service.describe_connections(store=store)
    assert status["counts"] == {"connected": 2, "error": 1, "disabled": 1, "pending": 0}
    by_name = {s["name"]: s for s in status["servers"]}
    assert by_name["broken"]["state"] == "error"
    assert by_name["broken"]["last_error"]
    assert by_name["beta"]["requiresConfirmation"] is True
    assert by_name["alpha"]["requiresConfirmation"] is False

    # Routing checks
    assert mcp_service.resolve_tool_route("mcp__alpha__render_note", store=store) == ("alpha", "render_note")
    assert mcp_service.resolve_tool_route("search_docs", store=store) == ("beta", "search_docs")
    with pytest.raises(HinaaError) as exc_amb:
        mcp_service.resolve_tool_route("shared_ping", store=store)
    assert exc_amb.value.code == "MCP_TOOL_AMBIGUOUS"
    assert "alpha" in exc_amb.value.message and "beta" in exc_amb.value.message

    # Confirmation gating on untrusted server
    with pytest.raises(HinaaError) as exc_conf:
        await mcp_service.call_tool("beta", "search_docs", {"q": "hina"}, confirmed=False, approval_source="none", store=store)
    assert exc_conf.value.code == "TOOL_CONFIRMATION_REQUIRED"

    ok = await mcp_service.call_tool("beta", "search_docs", {"q": "hina"}, confirmed=True, approval_source="user", store=store)
    assert ok["isError"] is False
    assert "beta.test:search_docs" in ok["result"]["content"][0]["text"]

    # Disable alpha -> shared_ping resolves uniquely to beta & alpha call fails honestly
    cfg_a = store.get("alpha")
    assert cfg_a is not None
    cfg_a.enabled = False
    store.upsert(cfg_a)
    synced = mcp_agent_tools.sync_mcp_tools(store=store)
    assert "mcp__alpha__render_note" not in synced
    assert mcp_service.resolve_tool_route("shared_ping", store=store) == ("beta", "shared_ping")
    with pytest.raises(HinaaError) as exc_dis:
        await mcp_service.call_tool("alpha", "render_note", {"text": "hi"}, confirmed=True, approval_source="user", store=store)
    assert exc_dis.value.code == "MCP_SERVER_DISABLED"

    # Cleanup registered fixture tools
    for name in [t.name for t in registry.get_all_tools() if t.name.startswith("mcp__")]:
        registry.unregister(name)


@pytest.mark.asyncio
async def test_tool_search_mcp_handler_uses_confirmation_and_wrap_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = McpStore(tmp_path / "servers.json")
    fixtures = {
        "gamma.test": {
            "tools": [{"name": "echo", "description": "Echo input", "inputSchema": {"type": "object", "properties": {"msg": {"type": "string"}}}}]
        }
    }
    monkeypatch.setattr(mcp_service, "http_transport", _make_fixture_transport(fixtures))
    monkeypatch.setattr("hinaa_api.integrations_hub.mcp_store.get_store", lambda: store)

    store.upsert(McpServerConfig(name="gamma", transport="http", url="https://gamma.test/mcp", enabled=True, trusted=False))
    await mcp_service.refresh("gamma", store=store)

    engine = ToolSearchEngine()
    assert engine.load_mcp_tool_on_demand("gamma", "echo") is True
    handler = registry._handlers["mcp__gamma__echo"]

    # Without user approval, untrusted server refuses cleanly (no TypeError!).
    with pytest.raises(HinaaError) as exc_info:
        await handler({"msg": "hello"})
    assert exc_info.value.code == "TOOL_CONFIRMATION_REQUIRED"

    # With user approval, returns untrusted-wrapped result.
    tok = mcp_agent_tools.set_user_approved(True)
    try:
        out = await handler({"msg": "hello"})
    finally:
        mcp_agent_tools.reset_user_approved(tok)
    assert out["untrusted"] is True
    assert "<untrusted_mcp_result" in out["content"]
    assert "gamma.test:echo" in out["content"]

    registry.unregister("mcp__gamma__echo")


def test_mcp_hub_status_refresh_all_and_state_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = McpStore(tmp_path / "servers.json")
    fixtures = {
        "local1.test": {"tools": [{"name": "ping", "description": "Ping", "inputSchema": {"type": "object"}}]}
    }
    monkeypatch.setattr(mcp_service, "http_transport", _make_fixture_transport(fixtures))
    monkeypatch.setattr(hub_endpoints, "get_store", lambda: store)
    monkeypatch.setattr(mcp_service, "get_store", lambda: store)
    monkeypatch.setattr("hinaa_api.integrations_hub.mcp_store.get_store", lambda: store)

    app = FastAPI()
    app.include_router(hub_endpoints.router)
    client = TestClient(app)

    r_add = client.post("/mcp/servers", json={"name": "local1", "transport": "http", "url": "https://local1.test/mcp", "enabled": True, "trusted": False})
    assert r_add.status_code == 200

    r_ref = client.post("/mcp/servers/refresh-all")
    assert r_ref.status_code == 200
    assert r_ref.json()["succeeded"] == 1
    assert r_ref.json()["failed"] == 0

    r_status = client.get("/mcp/servers/status")
    assert r_status.status_code == 200
    assert r_status.json()["counts"]["connected"] == 1

    r_patch = client.patch("/mcp/servers/local1/state", json={"enabled": False, "trusted": True})
    assert r_patch.status_code == 200
    assert r_patch.json()["server"]["enabled"] is False
    assert r_patch.json()["server"]["trusted"] is True

    r_status2 = client.get("/mcp/servers/status")
    assert r_status2.json()["counts"]["disabled"] == 1

    for name in [t.name for t in registry.get_all_tools() if t.name.startswith("mcp__")]:
        registry.unregister(name)


@pytest.mark.asyncio
async def test_stdio_mcp_subprocess_fixture_discovery_and_call(tmp_path: Path) -> None:
    """Real newline-delimited JSON-RPC 2.0 stdio MCP server subprocess (no installs, no keys)."""
    import sys

    fixture_py = tmp_path / "stdio_mcp_fixture.py"
    fixture_py.write_text(
        """
import json, sys

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    method = msg.get("method")
    rid = msg.get("id")
    if method == "initialize":
        resp = {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2025-06-18", "capabilities": {}}}
    elif method == "notifications/initialized":
        continue
    elif method == "tools/list":
        resp = {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {
                "tools": [
                    {
                        "name": "add_numbers",
                        "description": "Add two integers",
                        "inputSchema": {
                            "type": "object",
                            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                            "required": ["a", "b"],
                        },
                    }
                ]
            },
        }
    elif method == "tools/call":
        args = (msg.get("params") or {}).get("arguments") or {}
        total = args.get("a", 0) + args.get("b", 0)
        resp = {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {"content": [{"type": "text", "text": f"sum={total}"}], "isError": False},
        }
    else:
        resp = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "unknown method"}}
    sys.stdout.write(json.dumps(resp) + "\\n")
    sys.stdout.flush()
""",
        encoding="utf-8",
    )

    store = McpStore(tmp_path / "servers.json")
    store.upsert(
        McpServerConfig(
            name="calc_stdio",
            transport="stdio",
            command=sys.executable,
            args=["-u", str(fixture_py)],
            enabled=True,
            trusted=False,
        )
    )

    summary = await mcp_service.refresh_all(store=store, allow_stdio=True)
    assert summary["succeeded"] == 1
    assert summary["failed"] == 0
    assert summary["syncedToolCount"] == 1

    # Untrusted stdio server refuses unconfirmed call
    with pytest.raises(HinaaError) as exc_conf:
        await mcp_service.call_tool("calc_stdio", "add_numbers", {"a": 19, "b": 23}, confirmed=False, approval_source="none", store=store)
    assert exc_conf.value.code == "TOOL_CONFIRMATION_REQUIRED"

    # Confirmed call executes over real subprocess stdio JSON-RPC
    res = await mcp_service.call_tool("calc_stdio", "add_numbers", {"a": 19, "b": 23}, confirmed=True, approval_source="user", store=store)
    assert res["isError"] is False
    assert res["result"]["content"][0]["text"] == "sum=42"

    # allow_stdio=False cleanly skips stdio during refresh_all
    skipped = await mcp_service.refresh_all(store=store, allow_stdio=False)
    assert skipped["skipped"] == 1
    assert skipped["servers"][0]["reason"] == "stdio_local_only"

    for name in [t.name for t in registry.get_all_tools() if t.name.startswith("mcp__")]:
        registry.unregister(name)
