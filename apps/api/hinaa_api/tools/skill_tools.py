"""Agentic skill discovery tools (`list_workspace_skills`, `read_workspace_skill`).

Lets HINA discover and read `SKILL.md` instruction packages inside `.agents/skills/`
and `skills/` dynamically so she can use installed skills like Claude Code.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .registry import RiskTier, ToolDefinition, ToolEffect, registry


def _skill_roots() -> list[Path]:
    repo_root = Path(__file__).resolve().parents[4]
    return [repo_root / ".agents" / "skills", repo_root / "skills"]


def _parse_frontmatter(text: str) -> tuple[str, str]:
    name = ""
    desc = ""
    if not text.startswith("---"):
        return name, desc
    parts = text.split("---", 2)
    if len(parts) < 3:
        return name, desc
    for line in parts[1].splitlines():
        s = line.strip()
        if s.startswith("name:"):
            name = s.split(":", 1)[1].strip().strip('"').strip("'")
        elif s.startswith("description:"):
            desc = s.split(":", 1)[1].strip().strip('"').strip("'")
    return name, desc


def discover_workspace_skills() -> list[dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for root in _skill_roots():
        if not root.exists():
            continue
        for md in sorted(root.glob("**/SKILL.md")):
            try:
                head = md.read_text(encoding="utf-8", errors="ignore")[:2500]
            except OSError:
                continue
            name, desc = _parse_frontmatter(head)
            skill_id = name or md.parent.name
            if skill_id not in found:
                found[skill_id] = {
                    "name": skill_id,
                    "description": desc,
                    "path": str(md),
                }
    return list(found.values())


class ListSkillsParams(BaseModel):
    query: str | None = Field(None, max_length=120, description="Optional substring filter.")


class ReadSkillParams(BaseModel):
    name: str = Field(..., min_length=1, max_length=120, description="Skill name from list_workspace_skills.")


async def list_workspace_skills_handler(params: ListSkillsParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = ListSkillsParams.model_validate(params)
    skills = discover_workspace_skills()
    if params.query:
        q = params.query.lower()
        skills = [s for s in skills if q in s["name"].lower() or q in s["description"].lower()]
    return {"ok": True, "count": len(skills), "skills": skills}


async def read_workspace_skill_handler(params: ReadSkillParams) -> dict[str, Any]:
    if isinstance(params, dict):
        params = ReadSkillParams.model_validate(params)
    target = params.name.strip().lower()
    for s in discover_workspace_skills():
        if s["name"].lower() == target or Path(s["path"]).parent.name.lower() == target:
            content = Path(s["path"]).read_text(encoding="utf-8", errors="ignore")
            return {"ok": True, "name": s["name"], "path": s["path"], "content": content[:24000]}
    return {"ok": False, "error": f"Skill '{params.name}' not found in workspace skills directories."}


registry.register(
    ToolDefinition(
        name="list_workspace_skills",
        display_name="Skills: List Workspace Skills",
        description="Discover installed SKILL.md modules in .agents/skills/ and skills/ with name, description, and path.",
        parameters={"query": {"type": "string", "description": "Optional filter keyword."}},
        required_parameters=[],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="skills",
    ),
    list_workspace_skills_handler,
)

registry.register(
    ToolDefinition(
        name="read_workspace_skill",
        display_name="Skills: Read SKILL.md Instructions",
        description="Load the full SKILL.md instructions for a named workspace skill before executing a specialized workflow.",
        parameters={"name": {"type": "string", "description": "Skill name to read."}},
        required_parameters=["name"],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
        audit_category="skills",
    ),
    read_workspace_skill_handler,
)
