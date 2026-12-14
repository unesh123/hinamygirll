"""Tool execution for brain orchestration runs (/api/v1/brain/run).

A brain run has no approval handshake, so it may only run tools that need no
user approval. Anything ``requires_server_approval`` flags (shell access,
account changes, offensive tools, tier-3 actions) is refused with a structured
error the coordinator can report honestly, instead of being executed.
"""

from __future__ import annotations

import inspect
from typing import Any

from ..security.tool_approvals import requires_server_approval


async def execute_brain_tool(tool_name: str, params: dict[str, Any], *, registry: Any) -> dict[str, Any] | Any:
    tool_def = registry.get_tool(tool_name)
    handler = registry._handlers.get(tool_name)
    if tool_def is None or handler is None:
        return {"status": "error", "code": "TOOL_NOT_FOUND", "error": f"Tool {tool_name} not found"}
    if requires_server_approval(tool_def):
        return {
            "status": "error",
            "code": "TOOL_APPROVAL_REQUIRED",
            "error": (
                f"{tool_name} needs the user's approval, which a brain run can't collect. "
                "Propose it to the user instead of running it."
            ),
        }
    try:
        result = handler(params)
        if inspect.isawaitable(result):
            result = await result
        return result
    except Exception as exc:  # reported, never swallowed into a fake success
        return {"status": "error", "code": "TOOL_FAILED", "error": str(exc)}
