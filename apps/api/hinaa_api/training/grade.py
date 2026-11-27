"""Outcome-based trajectory grading, tool conformance scoring, and DPO preference pair exporter."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


@dataclass(frozen=True)
class GradedTrajectory:
    goal: str
    status: str
    score: float
    response: str
    steps_count: int
    verified: bool


class DetailedRewardBreakdown(BaseModel):
    """Multi-signal reward decomposition for SFT filtering and RL preference ranking."""

    model_config = ConfigDict(extra="forbid")

    goal: str
    status: str
    verified: bool
    verification_score: float = Field(ge=0.0, le=1.0)
    tool_schema_score: float = Field(ge=0.0, le=1.0)
    step_efficiency_score: float = Field(ge=0.0, le=1.0)
    critique_score: float = Field(ge=0.0, le=1.0)
    final_reward: float = Field(ge=0.0, le=1.0)
    steps_count: int = Field(ge=0)
    failed_steps: int = Field(ge=0)
    domain: str = "general"
    flags: list[str] = Field(default_factory=list)


def evaluate_tool_call_sequence(steps: list[dict[str, Any]]) -> tuple[float, list[str]]:
    """Score step execution cleanliness, tool arguments presence, and recovery ratio."""
    if not steps:
        return 1.0, []
    flags: list[str] = []
    valid_calls = 0
    total_tool_calls = 0
    failed = 0
    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        status = str(step.get("status") or "").lower()
        if status == "failed":
            failed += 1
        tool = step.get("tool") or step.get("tool_name")
        if tool:
            total_tool_calls += 1
            args = step.get("arguments") if "arguments" in step else step.get("tool_parameters")
            if isinstance(args, dict):
                valid_calls += 1
            else:
                flags.append(f"step[{idx}]:non_dict_tool_arguments")
    schema_ratio = (valid_calls / total_tool_calls) if total_tool_calls > 0 else 1.0
    fail_penalty = min(0.6, failed * 0.15)
    score = round(max(0.0, min(1.0, schema_ratio - fail_penalty)), 4)
    if failed > 0:
        flags.append(f"failed_steps:{failed}")
    return score, flags


def _infer_trace_domain(goal: str, steps: list[dict[str, Any]]) -> str:
    tools = " ".join(str(s.get("tool") or s.get("skill_id") or "") for s in steps if isinstance(s, dict)).lower()
    low = f"{goal} {tools}".lower()
    if any(k in low for k in ("render_code_animation", "create_motion_video", "motion", "kinetic", "reel", "lyric")):
        return "motion_studio"
    if any(k in low for k in ("design_website", "foundry", "storefront", "website", "landing")):
        return "foundry_design"
    if any(k in low for k in ("pytest", "workspace_", "python", "syntax", "repair", "code")):
        return "coding_repair"
    if any(k in low for k in ("web_search", "arxiv", "research")):
        return "web_research"
    return "general"


def grade_trajectory_detailed(trace: dict[str, Any]) -> DetailedRewardBreakdown:
    """Compute a decomposable [0.0, 1.0] training reward across verification, tools, efficiency, and critique."""
    goal = str(trace.get("goal") or "").strip()
    status = str(trace.get("status") or "unknown").lower()
    verified = bool(trace.get("verified", status == "completed"))
    steps = [s for s in (trace.get("steps") or []) if isinstance(s, dict)]
    failed_steps = sum(1 for s in steps if str(s.get("status") or "").lower() == "failed")

    if verified and status == "completed":
        ver_score = 1.0
    elif status == "completed":
        ver_score = 0.65
    elif status in {"partial", "budget_exhausted"}:
        ver_score = 0.25
    else:
        ver_score = 0.0

    tool_score, flags = evaluate_tool_call_sequence(steps)

    # Reward compact convergence without redundant failed churn
    if not steps:
        eff_score = 0.9 if ver_score >= 0.65 else 0.4
    else:
        waste = failed_steps + max(0, len(steps) - 8) * 0.5
        eff_score = round(max(0.0, min(1.0, 1.0 - waste * 0.12)), 4)

    critique_raw = trace.get("critique_score")
    if isinstance(critique_raw, (int, float)):
        crit_score = max(0.0, min(1.0, float(critique_raw)))
    else:
        from ..agent.self_critique import default_self_critique

        resp_txt = str(trace.get("summary") or trace.get("response") or "").strip()
        facts = trace.get("context_facts")
        if resp_txt:
            crit = default_self_critique.evaluate(goal or "Evaluate", resp_txt, context_facts=facts)
            crit_score = crit.score if crit.passed else min(0.45, crit.score)
            if not crit.passed:
                flags.append("critique_failed")
        else:
            crit_score = 0.0
            flags.append("empty_response")

    final_reward = round(
        ver_score * 0.45 + tool_score * 0.25 + eff_score * 0.15 + crit_score * 0.15,
        4,
    )
    if not verified:
        final_reward = min(final_reward, 0.72)

    return DetailedRewardBreakdown(
        goal=goal,
        status=status,
        verified=verified,
        verification_score=round(ver_score, 4),
        tool_schema_score=round(tool_score, 4),
        step_efficiency_score=round(eff_score, 4),
        critique_score=round(crit_score, 4),
        final_reward=round(final_reward, 4),
        steps_count=len(steps),
        failed_steps=failed_steps,
        domain=_infer_trace_domain(goal, steps),
        flags=flags,
    )


def grade_trajectory(trace: dict[str, Any]) -> GradedTrajectory:
    """Compute a normalized [0.0, 1.0] reward score from objective verification signals."""
    status = str(trace.get("status") or "unknown").lower()
    verified = bool(trace.get("verified", status == "completed"))
    steps = list(trace.get("steps") or [])
    failed_steps = sum(1 for s in steps if str(s.get("status") or "") == "failed")
    score = 0.0
    if verified and status == "completed":
        score = 1.0 - min(0.35, failed_steps * 0.08)
    elif status == "completed":
        score = 0.65 - min(0.25, failed_steps * 0.08)
    elif status in {"partial", "budget_exhausted"}:
        score = 0.25
    return GradedTrajectory(
        goal=str(trace.get("goal") or "").strip(),
        status=status,
        score=round(max(0.0, score), 4),
        response=str(trace.get("summary") or trace.get("response") or "").strip(),
        steps_count=len(steps),
        verified=verified,
    )


def export_dpo_pairs(
    traces: list[dict[str, Any]],
    out_path: str | Path,
    *,
    min_score_gap: float = 0.25,
) -> list[dict[str, Any]]:
    """Pair verified high-scoring runs with failed/inferior runs on the same goal."""
    by_goal: dict[str, list[GradedTrajectory]] = {}
    for raw in traces:
        g = grade_trajectory(raw)
        if not g.goal or not g.response:
            continue
        by_goal.setdefault(g.goal, []).append(g)

    pairs: list[dict[str, Any]] = []
    for goal, items in by_goal.items():
        items.sort(key=lambda x: x.score, reverse=True)
        best = items[0]
        worst = items[-1]
        if best.score - worst.score >= min_score_gap:
            pairs.append(
                {
                    "prompt": goal,
                    "chosen": best.response,
                    "rejected": worst.response,
                    "score_delta": round(best.score - worst.score, 4),
                    "metadata": {
                        "chosen_score": best.score,
                        "rejected_score": worst.score,
                    },
                }
            )

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as fh:
        for row in pairs:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return pairs
