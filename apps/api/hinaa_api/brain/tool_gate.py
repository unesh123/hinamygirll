"""Tool execution for brain orchestration runs (/api/v1/brain/run).

A brain run has no approval handshake, so it may only run tools that need no
user approval. Anything ``requires_server_approval`` flags (shell access,
account changes, offensive tools, tier-3 actions) is refused with a structured
error the coordinator can report honestly, instead of being executed.
"""

from __future__ import annotations

import inspect
from typing import Any, get_type_hints

from pydantic import BaseModel, ValidationError

from ..security.tool_approvals import requires_server_approval


def _coerce_params(handler: Any, params: dict[str, Any]) -> Any:
    """Same conversion /v1/tools/execute does: a handler typed with a Pydantic
    model gets that model, not a raw dict (which failed on ``params.url``)."""
    try:
        sig = inspect.signature(handler)
    except (TypeError, ValueError):
        return params
    if not sig.parameters:
        return params
    first = next(iter(sig.parameters.values()))
    try:
        hint = get_type_hints(handler).get(first.name, first.annotation)
    except Exception:  # unresolved forward refs: fall back to the raw annotation
        hint = first.annotation
    if inspect.isclass(hint) and issubclass(hint, BaseModel):
        return hint(**params)
    return params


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
        call_params = _coerce_params(handler, dict(params or {}))
    except (ValidationError, TypeError) as exc:
        return {"status": "error", "code": "TOOL_INVALID_ARGUMENTS", "error": str(exc)}
    except Exception as exc:  # structured, never an unhandled escape
        return {"status": "error", "code": "TOOL_FAILED", "error": str(exc)}
    try:
        result = handler(call_params)
        if inspect.isawaitable(result):
            result = await result
        return result
    except Exception as exc:  # reported, never swallowed into a fake success
        return {"status": "error", "code": "TOOL_FAILED", "error": str(exc)}
