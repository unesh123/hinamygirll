"""M3 skill loader for Stage M Motion Code Mode."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..runtime_paths import project_root


def _read_skill_text(rel_path: str) -> str:
    p = (project_root() / rel_path).resolve()
    if p.is_file():
        return p.read_text(encoding="utf-8", errors="replace").strip()
    return ""


def load_motion_skills() -> dict[str, Any]:
    """Load MOTION_RULES.md and official Remotion Agent Skills for every motion job (M3)."""
    motion_rules_path = "skills/MOTION_RULES.md"
    remotion_skill_path = "skills/remotion-official/SKILL.md"
    motion_rules = _read_skill_text(motion_rules_path)
    remotion_skill = _read_skill_text(remotion_skill_path)
    loaded = []
    if motion_rules:
        loaded.append(motion_rules_path)
    if remotion_skill:
        loaded.append(remotion_skill_path)
    combined = "\n\n---\n\n".join(x for x in (motion_rules, remotion_skill) if x)
    return {
        "loaded_files": loaded,
        "motion_rules": motion_rules,
        "remotion_skill": remotion_skill,
        "combined_prompt": combined,
    }
