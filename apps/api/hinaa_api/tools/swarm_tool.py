"""
Multi-Agent Tree & Consciousness Swarm Tool for HINAA.

Exposes autonomous 5-role consensus swarm orchestration to the LLM agent runtime:
- Hierarchical delegation: Architect, Coder, Tester, DevSecOps, Critic.
- Zero-workspace clobbering: Isolated Git worktrees (.hina/worktrees/swarm_<id>).
- Multi-role adversarial consensus: AST validation, secret leak gating, path traversal checks.
- Atomic promotion: Auto-merges on consensus pass when configured.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field

from ..harness.swarm_orchestrator import (
    ConsensusVerdict,
    SwarmGoal,
    SwarmOrchestrator,
    get_swarm_orchestrator,
)
from .registry import ToolDefinition, registry

logger = logging.getLogger("hinaa.tools.swarm_tool")


class SwarmOrchestrationInput(BaseModel):
    title: str = Field(..., description="High-level title for the autonomous swarm objective")
    description: str = Field(..., description="Comprehensive specifications, constraints, and acceptance criteria")
    acceptance_criteria: list[str] = Field(default_factory=list, description="Verifiable acceptance criteria")
    target_files: list[str] = Field(default_factory=list, description="Relative file paths in scope")
    auto_merge: bool = Field(default=False, description="Whether to atomically commit/promote worktree on consensus pass")
    timeout_seconds: float = Field(default=120.0, gt=0, le=600)
    workspace_root: Optional[str] = Field(default=None, description="Optional workspace root override")


async def swarm_orchestrate_handler(
    params: SwarmOrchestrationInput | str | None = None,
    *,
    title: str = "",
    description: str = "",
    acceptance_criteria: Optional[list[str]] = None,
    target_files: Optional[list[str]] = None,
    auto_merge: bool = False,
    timeout_seconds: float = 120.0,
    workspace_root: Optional[str] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Execute a 5-role adversarial multi-agent consensus cycle in an isolated worktree."""
    if isinstance(params, SwarmOrchestrationInput):
        title = params.title
        description = params.description
        acceptance_criteria = params.acceptance_criteria
        target_files = params.target_files
        auto_merge = params.auto_merge
        timeout_seconds = params.timeout_seconds
        workspace_root = params.workspace_root
    elif isinstance(params, dict):
        title = str(params.get("title") or title)
        description = str(params.get("description") or description)
        acceptance_criteria = list(params.get("acceptance_criteria") or acceptance_criteria or [])
        target_files = list(params.get("target_files") or target_files or [])
        auto_merge = bool(params.get("auto_merge", auto_merge))
        timeout_seconds = float(params.get("timeout_seconds", timeout_seconds))
        workspace_root = params.get("workspace_root", workspace_root)
    elif isinstance(params, str) and not title:
        title = params

    orchestrator = get_swarm_orchestrator(workspace_root=workspace_root)
    goal = SwarmGoal(
        title=title or "Swarm Task",
        description=description or title or "Autonomous multi-role task",
        acceptance_criteria=list(acceptance_criteria or []),
        target_files=list(target_files or []),
        auto_merge=auto_merge,
        timeout_seconds=timeout_seconds,
    )

    try:
        report = await orchestrator.execute_swarm(goal)
        return {
            "status": "success" if report.verdict in (ConsensusVerdict.UNANIMOUS_PASS, ConsensusVerdict.QUALIFIED_PASS) else "error",
            "success": report.verdict in (ConsensusVerdict.UNANIMOUS_PASS, ConsensusVerdict.QUALIFIED_PASS),
            "swarm_id": report.swarm_id,
            "verdict": report.verdict.value,
            "consensus_score": report.consensus_score,
            "promoted": report.promoted_to_main,
            "worktree_path": report.worktree_path,
            "worktree_branch": report.worktree_branch,
            "role_votes": [
                {
                    "role": vote.role,
                    "verdict": vote.verdict,
                    "score": vote.score,
                    "reason": vote.reason,
                    "findings": vote.findings,
                }
                for vote in report.votes
            ],
            "diff_summary": report.diff_stat,
            "test_results": report.test_results,
            "audit_findings": report.audit_findings,
        }
    except Exception as exc:
        logger.exception("Swarm orchestration cycle failed: %s", exc)
        return {
            "status": "error",
            "success": False,
            "verdict": ConsensusVerdict.BLOCKED.value,
            "error": str(exc),
            "role_votes": [],
        }


swarm_tool_def = ToolDefinition(
    name="swarm_orchestrate",
    display_name="Multi-Agent Consciousness Swarm",
    description=(
        "Executes a multi-agent tree consensus cycle across Architect, Coder, Tester, "
        "DevSecOps, and Critic in an isolated Git worktree. Prevents workspace corruption, "
        "enforces secret scanning and AST test validation, and gates atomic promotion."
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
        "auto_merge": {
            "type": "boolean",
            "description": "If true, automatically commit worktree on consensus pass",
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
