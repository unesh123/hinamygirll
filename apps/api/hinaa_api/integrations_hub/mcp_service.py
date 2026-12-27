"""Connects stored MCP server configs to the client and enforces tool gating."""
from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx

from ..errors import HinaaError
from .mcp_client import McpError, McpHttpClient, McpStdioClient
from .mcp_store import McpServerConfig, McpStore, get_store

# Tests inject an httpx transport here instead of touching the network.
http_transport: httpx.AsyncBaseTransport | None = None

MAX_RESULT_CHARS = 60_000


def qualified_name(server: str, tool: str) -> str:
    return f"mcp__{server}__{tool}"


def build_client(cfg: McpServerConfig) -> McpHttpClient | McpStdioClient:
    if cfg.transport == "http":
        headers = {h: os.environ[e] for h, e in cfg.header_env.items() if os.environ.get(e)}
        if cfg.bearer_env and os.environ.get(cfg.bearer_env):
            headers["Authorization"] = f"Bearer {os.environ[cfg.bearer_env]}"
        return McpHttpClient(cfg.url, headers, transport=http_transport)
    env = {n: os.environ[n] for n in cfg.env_names if n in os.environ}
    return McpStdioClient(cfg.command, cfg.args, env)


def requires_confirmation(cfg: McpServerConfig) -> bool:
    return not cfg.trusted


def describe_tools(store: McpStore | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for cfg in (store or get_store()).list_servers():
        for tool in cfg.tools:
            out.append(
                {
                    "name": qualified_name(cfg.name, tool["name"]),
                    "server": cfg.name,
                    "tool": tool["name"],
                    "description": tool.get("description", ""),
                    "inputSchema": tool.get("inputSchema", {}),
                    "riskLevel": "medium" if cfg.trusted else "high",
                    "requiresConfirmation": requires_confirmation(cfg),
                    "enabled": cfg.enabled,
                    "transport": cfg.transport,
                }
            )
    return out


async def refresh(name: str, store: McpStore | None = None) -> McpServerConfig:
    store = store or get_store()
    cfg = store.get(name)
    if cfg is None:
        raise HinaaError("MCP_SERVER_NOT_FOUND", f"No MCP server named {name}.", 404, False)
    try:
        async with build_client(cfg) as client:
            tools = await client.list_tools()
    except (McpError, httpx.HTTPError, OSError) as exc:
        store.record_discovery(name, None, str(exc)[:300])
        raise HinaaError("MCP_REFRESH_FAILED", f"Could not discover tools: {exc}", 502, True) from exc
    store.record_discovery(name, tools, None)
    return store.get(name) or cfg


def describe_connections(store: McpStore | None = None) -> dict[str, Any]:
    """Return clear per-connection health and control metadata for all stored MCP servers."""
    servers = (store or get_store()).list_servers()
    items: list[dict[str, Any]] = []
    counts = {"connected": 0, "error": 0, "disabled": 0, "pending": 0}
    for cfg in servers:
        if not cfg.enabled:
            state = "disabled"
        elif cfg.last_error:
            state = "error"
        elif cfg.last_refreshed is not None:
            state = "connected"
        else:
            state = "pending"
        counts[state] += 1
        items.append(
            {
                **cfg.public(),
                "state": state,
                "requiresConfirmation": requires_confirmation(cfg),
            }
        )
    return {"total": len(items), "counts": counts, "servers": items}


async def refresh_all(
    store: McpStore | None = None,
    *,
    only_enabled: bool = True,
    allow_stdio: bool = True,
) -> dict[str, Any]:
    """Discover tools across multiple MCP connections concurrently, isolating per-server failures."""
    store = store or get_store()
    servers = store.list_servers()
    results: list[dict[str, Any]] = []
    to_refresh: list[McpServerConfig] = []

    for cfg in servers:
        if only_enabled and not cfg.enabled:
            results.append({"name": cfg.name, "status": "skipped", "reason": "disabled", "toolCount": len(cfg.tools)})
            continue
        if cfg.transport == "stdio" and not allow_stdio:
            results.append({"name": cfg.name, "status": "skipped", "reason": "stdio_local_only", "toolCount": len(cfg.tools)})
            continue
        to_refresh.append(cfg)

    async def _one(cfg: McpServerConfig) -> dict[str, Any]:
        try:
            updated = await refresh(cfg.name, store=store)
            return {
                "name": cfg.name,
                "status": "connected",
                "toolCount": len(updated.tools),
                "lastRefreshed": updated.last_refreshed,
                "error": None,
            }
        except HinaaError as exc:
            return {
                "name": cfg.name,
                "status": "error",
                "toolCount": len(cfg.tools),
                "lastRefreshed": (store.get(cfg.name) or cfg).last_refreshed,
                "error": exc.message,
            }

    if to_refresh:
        results.extend(await asyncio.gather(*(_one(cfg) for cfg in to_refresh)))

    from .mcp_agent_tools import sync_mcp_tools

    synced = sync_mcp_tools(store)
    succeeded = sum(1 for r in results if r["status"] == "connected")
    failed = sum(1 for r in results if r["status"] == "error")
    skipped = sum(1 for r in results if r["status"] == "skipped")
    return {
        "total": len(servers),
        "succeeded": succeeded,
        "failed": failed,
        "skipped": skipped,
        "syncedToolCount": len(synced),
        "servers": sorted(results, key=lambda r: r["name"]),
    }


def resolve_tool_route(
    tool_or_qualified: str,
    server: str | None = None,
    *,
    store: McpStore | None = None,
) -> tuple[str, str]:
    """Resolve a qualified (`mcp__<server>__<tool>`), explicit, or unqualified tool name across enabled servers."""
    store = store or get_store()
    raw = (tool_or_qualified or "").strip()
    if not raw:
        raise HinaaError("MCP_TOOL_NAME_INVALID", "Provide a tool name or mcp__<server>__<tool>.", 400, False)

    if server:
        srv = server.strip().lower()
        cfg = store.get(srv)
        if cfg is None:
            raise HinaaError("MCP_SERVER_NOT_FOUND", f"No MCP server named {srv}.", 404, False)
        if not cfg.enabled:
            raise HinaaError("MCP_SERVER_DISABLED", f"MCP server {srv} is disabled.", 409, False)
        if raw not in {t.get("name") for t in cfg.tools}:
            raise HinaaError("MCP_TOOL_NOT_FOUND", f"{srv} has no discovered tool {raw}. Refresh first.", 404, False)
        return srv, raw

    if raw.startswith("mcp__"):
        parts = raw.split("__", 2)
        if len(parts) != 3 or not parts[1] or not parts[2]:
            raise HinaaError("MCP_TOOL_NAME_INVALID", "Expected mcp__<server>__<tool>.", 400, False)
        return resolve_tool_route(parts[2], parts[1], store=store)

    matches: list[str] = []
    for cfg in store.list_servers():
        if not cfg.enabled:
            continue
        if raw in {t.get("name") for t in cfg.tools}:
            matches.append(cfg.name)

    if not matches:
        raise HinaaError("MCP_TOOL_NOT_FOUND", f"No enabled MCP server exposes tool '{raw}'. Refresh connections first.", 404, False)
    if len(matches) > 1:
        candidates = ", ".join(sorted(matches))
        raise HinaaError(
            "MCP_TOOL_AMBIGUOUS",
            f"Tool '{raw}' exists on multiple enabled MCP servers ({candidates}). Specify mcp__<server>__{raw}.",
            409,
            False,
        )
    return matches[0], raw


async def call_tool(
    server: str,
    tool: str,
    arguments: dict[str, Any],
    *,
    confirmed: bool,
    approval_source: str,
    store: McpStore | None = None,
) -> dict[str, Any]:
    store = store or get_store()
    cfg = store.get(server)
    if cfg is None:
        raise HinaaError("MCP_SERVER_NOT_FOUND", f"No MCP server named {server}.", 404, False)
    if not cfg.enabled:
        raise HinaaError("MCP_SERVER_DISABLED", f"MCP server {server} is disabled.", 409, False)
    if tool not in {t["name"] for t in cfg.tools}:
        raise HinaaError("MCP_TOOL_NOT_FOUND", f"{server} has no discovered tool {tool}. Refresh first.", 404, False)
    if requires_confirmation(cfg) and not (confirmed and approval_source == "user"):
        raise HinaaError(
            "TOOL_CONFIRMATION_REQUIRED",
            f"Confirm the {qualified_name(server, tool)} action before HINAA runs it.",
            409,
            False,
            True,
        )
    try:
        async with build_client(cfg) as client:
            result = await client.call_tool(tool, arguments)
    except McpError as exc:
        raise HinaaError("MCP_CALL_FAILED", str(exc), 502, True) from exc
    except (httpx.HTTPError, OSError) as exc:
        raise HinaaError("MCP_CALL_FAILED", f"MCP transport error: {exc}", 502, True) from exc
    for block in result.get("content", []) if isinstance(result, dict) else []:
        text = block.get("text") if isinstance(block, dict) else None
        if isinstance(text, str) and len(text) > MAX_RESULT_CHARS:
            block["text"] = text[:MAX_RESULT_CHARS] + "\n[truncated]"
    return {"server": server, "tool": tool, "isError": bool(result.get("isError")), "result": result}
