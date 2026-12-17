"""Bounded local directory observation for the autonomous chat loop."""

from pathlib import Path
from pydantic import BaseModel
from .registry import registry, ToolDefinition
from .browser_automation import resolve_tool_file
from ..errors import HinaaError


class ListFilesParams(BaseModel):
    file_path: str


async def workspace_list_files(params: ListFilesParams):
    root = resolve_tool_file(params.file_path)
    if not root.is_dir():
        raise HinaaError("NOT_DIRECTORY", "Requested path is not a directory.", 422)
    entries = sorted(root.iterdir(), key=lambda item: item.name.casefold())
    visible = [item for item in entries if not item.name.startswith(".")]
    return {
        "directory": str(root),
        "files": [{"name": p.name, "isDirectory": p.is_dir()} for p in visible[:500]],
        "truncated": len(visible) > 500,
    }


registry.register(
    ToolDefinition(
        name="workspace_list_files",
        display_name="List workspace files",
        description="List up to 500 visible entries in a workspace directory.",
        parameters={"file_path": {"type": "string"}},
        required_parameters=["file_path"],
        is_read_only=True,
        risk_level="low",
        risk_tier=1,
    ),
    workspace_list_files,
)


class ToolSearchParams(BaseModel):
    query: str


async def agent_tool_search(params: ToolSearchParams):
    words = set(params.query.lower().split())
    matches = [
        tool
        for tool in registry.get_all_tools()
        if any(word in (tool.name + " " + tool.description).lower() for word in words)
    ]
    return {
        "tools": [tool.model_dump(exclude={"voice_aliases"}) for tool in matches[:8]],
        "truncated": len(matches) > 8,
    }


registry.register(
    ToolDefinition(
        name="agent_tool_search",
        display_name="Find a tool",
        description="Find registered capabilities and their parameter schemas. Read metadata only; does not execute the tools.",
        parameters={"query": {"type": "string"}},
        required_parameters=["query"],
        is_read_only=True,
        risk_level="low",
        risk_tier=1,
    ),
    agent_tool_search,
)
