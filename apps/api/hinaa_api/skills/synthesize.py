"""Self-synthesizing Skill generator producing verified SKILL.md artifacts."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from ..society.metrics import SocietyMetricsStore, get_society_metrics


@dataclass(frozen=True)
class SynthesizedSkill:
    name: str
    path: Path
    validated_commands: list[str]
    warnings: list[str]


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", value.strip().lower()).strip("-")
    return slug or "custom-skill"


def validate_skill_commands(commands: list[str]) -> tuple[list[str], list[str]]:
    """Verify command executables mentioned in synthesized procedures exist on PATH or are builtins."""
    verified: list[str] = []
    warnings: list[str] = []
    builtins = {"pytest", "python", "pnpm", "npm", "git", "node", "uvicorn", "vitest"}
    for cmd in commands:
        head = (cmd or "").strip().split(" ", 1)[0]
        if not head:
            continue
        if head in builtins or shutil.which(head) is not None:
            verified.append(cmd.strip())
        else:
            warnings.append(f"Executable '{head}' not found on PATH; command left informational.")
    return verified, warnings


def synthesize_skill(
    *,
    name: str,
    description: str,
    steps: list[str],
    commands: list[str] | None = None,
    pitfalls: list[str] | None = None,
    output_root: str | Path,
    metrics: SocietyMetricsStore | None = None,
) -> SynthesizedSkill:
    """Create a validated SKILL.md bundle from a verified recurring solution."""
    slug = _slugify(name)
    skill_dir = Path(output_root) / slug
    skill_dir.mkdir(parents=True, exist_ok=True)
    verified_cmds, warnings = validate_skill_commands(list(commands or []))

    lines = [
        "---",
        f"name: {slug}",
        f"description: {description.strip()}",
        "---",
        "",
        f"# {name.strip()}",
        "",
        description.strip(),
        "",
        "## Procedure",
    ]
    for idx, step in enumerate(steps, 1):
        lines.append(f"{idx}. {step.strip()}")

    if verified_cmds:
        lines.extend(["", "## Verified Commands", "```bash", *verified_cmds, "```"])

    if pitfalls:
        lines.extend(["", "## Guardrails & Pitfalls"])
        for pit in pitfalls:
            lines.append(f"- {pit.strip()}")

    target = skill_dir / "SKILL.md"
    target.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    st = metrics or get_society_metrics()
    st.record_counter(
        "skills_synthesized",
        1,
        event={"kind": "skills.synthesized", "name": slug, "path": str(target)},
    )
    return SynthesizedSkill(
        name=slug,
        path=target,
        validated_commands=verified_cmds,
        warnings=warnings,
    )


def synthesize_skill_from_trajectory(
    trace: dict[str, object],
    *,
    output_root: str | Path,
    min_steps: int = 2,
    overwrite: bool = False,
    metrics: SocietyMetricsStore | None = None,
) -> SynthesizedSkill | None:
    """Convert a multi-step verified execution trace into a reusable SKILL.md bundle."""
    if not trace.get("verified") or str(trace.get("status") or "").lower() != "completed":
        return None
    raw_steps = [s for s in (trace.get("steps") or []) if isinstance(s, dict)]
    completed_steps = [s for s in raw_steps if str(s.get("status") or "completed").lower() != "failed"]
    if len(completed_steps) < min_steps:
        return None

    goal = str(trace.get("goal") or "").strip()
    if not goal:
        return None
    slug = _slugify(goal[:64])
    skill_dir = Path(output_root) / slug
    if (skill_dir / "SKILL.md").exists() and not overwrite:
        return None

    proc_steps: list[str] = []
    cmds: list[str] = []
    pitfalls: list[str] = []
    for st in raw_steps:
        tool = str(st.get("tool") or st.get("tool_name") or "step")
        status = str(st.get("status") or "completed").lower()
        if status == "failed":
            err = str(st.get("error") or "step failure").strip()[:120]
            pitfalls.append(f"Avoid {tool} failure: {err}")
            continue
        args = st.get("arguments") or st.get("tool_parameters") or {}
        if tool in {"workspace_run_command", "shell_run"} and isinstance(args, dict):
            cmd = str(args.get("command") or "").strip()
            if cmd:
                cmds.append(cmd)
        proc_steps.append(f"Execute `{tool}` cleanly and observe tool output receipt.")

    if not proc_steps:
        return None

    desc = f"Verified workflow distilled from goal: {goal[:180]}"
    return synthesize_skill(
        name=goal[:64],
        description=desc,
        steps=proc_steps,
        commands=cmds,
        pitfalls=pitfalls,
        output_root=output_root,
        metrics=metrics,
    )
