"""Unified Runtime A + Runtime B + MCP tool surface builder (P22 & P23)."""
from __future__ import annotations

from typing import List, Optional, Set

from .loop_tools import TOOL_REGISTRY, ToolSpec, registry_bridge


def build_surface(
    enabled: Optional[Set[str]] = None,
    *,
    prompt_text: str = "",
    include_mcp: bool = False,
    mcp_always: bool = False,
    mcp_store: object | None = None,
) -> List[ToolSpec]:
    """Union of built-ins and registry tools, de-duplicated by name.

    Built-in wins on name collision (its schema is narrower and risk-tested).
    A tool is executable only if RiskTier is declared and a handler is registered.
    When `include_mcp=True`, MCP tools are context-scoped via `names_for_turn`.
    """
    seen: Set[str] = set()
    surface: List[ToolSpec] = []

    for spec in TOOL_REGISTRY.values():
        if spec.name in seen:
            continue
        seen.add(spec.name)
        surface.append(spec)

    mcp_allowed: Optional[Set[str]] = None
    if include_mcp:
        try:
            from ..integrations_hub import mcp_agent_tools

            mcp_allowed = set(
                mcp_agent_tools.names_for_turn(
                    prompt_text,
                    always=mcp_always,
                    store=mcp_store,  # type: ignore[arg-type]
                )
            )
        except Exception:
            mcp_allowed = set()

    for spec in registry_bridge(include_mcp=include_mcp):
        if spec.name in seen:
            continue
        if spec.name.startswith("mcp__") and (mcp_allowed is None or spec.name not in mcp_allowed):
            continue
        seen.add(spec.name)
        surface.append(spec)

    if enabled is not None:
        return [spec for spec in surface if spec.name in enabled]
    return surface


def describe_surface(
    surface: List[ToolSpec],
    *,
    max_extended: int = 160,
) -> str:
    """Format compact surface summary grouping built-ins, bridged registry tools, and MCP tools."""
    extended = [s for s in surface if s.name not in TOOL_REGISTRY][:max_extended]
    if not extended:
        return ""
    lines = ["Additional Unified Registry & MCP Tools (`type` = tool name, pass required params; include `\"confirm\": true` when side-effecting):"]
    for s in extended:
        fields = [
            f"{k}{'*' if f.is_required() else ''}"
            for k, f in (getattr(s.args_model, "model_fields", {}) or {}).items()
        ][:8]
        sig = ", ".join(fields) if fields else ""
        lines.append(f"- {s.name}({sig}): {s.description[:180]}")
    return "\n".join(lines)
