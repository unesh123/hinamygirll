"""The coding swarm runs inside AgenticLoopRunner with scoped specialist tools."""
from __future__ import annotations

from typing import Any, Optional
from pydantic import BaseModel, Field
from .registry import ToolDefinition, registry


class SwarmOrchestrationInput(BaseModel):
    title: str = Field(..., description="High-level title for the autonomous swarm objective")
    description: str = Field(..., description="Comprehensive specifications, constraints, and acceptance criteria")
    acceptance_criteria: list[str] = Field(default_factory=list, description="Verifiable acceptance criteria")
    target_files: list[str] = Field(default_factory=list, description="Relative file paths in scope")
    auto_merge: bool = Field(default=False, description="Legacy field. Read-only reviews cannot merge changes.")
    timeout_seconds: float = Field(default=120.0, gt=0, le=600)
    workspace_root: Optional[str] = Field(default=None, description="Optional workspace root override")


async def swarm_orchestrate_handler(*args: Any, **kwargs: Any) -> dict[str, Any]:
    # A standalone registry call has no parent planner or scoped child tools.
    return {"status": "error", "success": False, "verdict": "BLOCKED",
            "error": "Run swarm_orchestrate inside a workspace agent with workspace_spawn_subagent enabled.",
            "code": "PARENT_AGENT_REQUIRED", "role_votes": []}


swarm_tool_def = ToolDefinition(
    name="swarm_orchestrate",
    display_name="Parallel workspace review",
    description=(
        "Ask two read-only specialists to examine implementation and acceptance criteria in parallel. "
        "Returns tool evidence to the parent. The parent must apply and verify any requested changes."
    ),
    parameters={
        "title": {
            "type": "string",
            "description": "Short title or objective name for the multi-agent swarm task",
        },
        "description": {
            "type": "string",
            "description": "Detailed task instructions, acceptance criteria, and invariant specifications",
        },
        "acceptance_criteria": {
            "type": "array",
            "items": {"type": "string"},
            "description": "List of concrete acceptance criteria to verify",
        },
        "target_files": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Optional list of target relative paths",
        },
    },
    required_parameters=["title", "description"],
    permission_level="elevated",
    requires_confirmation=False,
    risk_level="high",
    cancellable=True,
    voice_aliases=["orchestrate swarm", "multi agent tree", "consensus swarm"],
)

registry.register(swarm_tool_def, swarm_orchestrate_handler)
