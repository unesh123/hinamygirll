"""Built-in Craft Skills Loader & Registry for HINA.

Scans `skills/` (copied into production Docker images at `/app/skills`) and
injects relevant domain craft instructions directly into:
- `motion_code_step` (MOTION_RULES, cinema-video-director-craft, hina-sakuga-director, remotion-official, 3d-webgl-game-craft)
- `build_agent_step` (frontier-ui-design-craft, 3d-webgl-game-craft, perfection-level)
- `director_step` (compact catalog of all available built-in craft skills)
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from .runtime_paths import project_root

_TASK_SKILLS: dict[str, tuple[str, ...]] = {
    "motion": (
        "MOTION_RULES.md",
        "pop-art-kinetic-60fps/SKILL.md",
        "curated-studio-resources/SKILL.md",
        "cinema-video-director-craft/SKILL.md",
        "hina-sakuga-director/SKILL.md",
        "remotion-official/SKILL.md",
        "3d-webgl-game-craft/SKILL.md",
        "perfection-level/SKILL.md",
    ),
    "build": (
        "frontier-ui-design-craft/SKILL.md",
        "deslop-ui/SKILL.md",
        "curated-studio-resources/SKILL.md",
        "3d-webgl-game-craft/SKILL.md",
        "perfection-level/SKILL.md",
        "hina-devsecops-auditor/SKILL.md",
    ),
    "game": (
        "3d-webgl-game-craft/SKILL.md",
        "perfection-level/SKILL.md",
        "frontier-ui-design-craft/SKILL.md",
        "deslop-ui/SKILL.md",
    ),
    "director": (
        "perfection-level/SKILL.md",
        "pop-art-kinetic-60fps/SKILL.md",
        "curated-studio-resources/SKILL.md",
        "deslop-ui/SKILL.md",
        "hina-zero-hallucination-rag/SKILL.md",
        "cinema-video-director-craft/SKILL.md",
        "frontier-ui-design-craft/SKILL.md",
    ),
}


def _skills_root() -> Path:
    return project_root() / "skills"


@lru_cache(maxsize=1)
def _load_all_skills_cached() -> dict[str, str]:
    root = _skills_root()
    out: dict[str, str] = {}
    if not root.is_dir():
        return out
    for md in sorted(root.rglob("*.md")):
        try:
            rel = md.relative_to(root).as_posix()
            text = md.read_text(encoding="utf-8", errors="ignore").strip()
            if text:
                out[rel] = text
        except OSError:
            continue
    return out


def clear_skills_cache() -> None:
    _load_all_skills_cached.cache_clear()


def list_builtin_skills() -> list[dict[str, Any]]:
    """Return metadata for every built-in craft skill loaded from `skills/`."""
    data = _load_all_skills_cached()
    items: list[dict[str, Any]] = []
    for rel, text in data.items():
        name = rel.split("/")[0] if "/" in rel else rel.replace(".md", "")
        first_line = next(
            (ln.strip().lstrip("# ").strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("---")),
            name,
        )
        items.append({
            "id": rel,
            "name": name,
            "chars": len(text),
            "summary": first_line[:160],
        })
    return items


def load_craft_skills_for_task(task: str, *, query: str = "", max_chars: int = 8500) -> str:
    """Return a budgeted Markdown prompt block containing the best craft skills for `task`."""
    all_skills = _load_all_skills_cached()
    if not all_skills:
        return ""
    key = (task or "director").strip().lower()
    ordered = list(_TASK_SKILLS.get(key, _TASK_SKILLS["director"]))
    q = (query or "").lower()
    if key == "motion" and not any(tok in q for tok in ("3d", "webgl", "three", "cube", "crystal", "orbit", "voxel", "grid")):
        # Prioritize 2D typography/cinema/sakuga rules when prompt is 2D/editorial
        ordered = [p for p in ordered if p != "3d-webgl-game-craft/SKILL.md"] + ["3d-webgl-game-craft/SKILL.md"]

    chunks: list[str] = []
    used = 0
    for rel in ordered:
        body = all_skills.get(rel)
        if not body:
            continue
        remaining = max_chars - used
        if remaining <= 200:
            break
        snippet = body[:remaining].strip()
        chunks.append(f"### SKILL: {rel}\n{snippet}")
        used += len(snippet) + 20
    if not chunks:
        return ""
    return "\n\nBUILT-IN CRAFT SKILLS (apply strictly):\n" + "\n\n".join(chunks)


def builtin_skills_catalog_line() -> str:
    """Compact one-line summary of available built-in craft skills for the Director."""
    items = list_builtin_skills()
    if not items:
        return ""
    names = ", ".join(x["name"] for x in items)
    return f"\n\nBuilt-in craft skills active on server ({len(items)}): {names}."
