"""Single source of truth for HINA execution & reasoning depth profiles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

DepthTier = Literal["fast", "balanced", "deep", "ultra", "max", "persistent"]


@dataclass(frozen=True)
class DepthProfile:
    id: DepthTier
    effort: Literal["low", "medium", "high"]
    max_steps: int
    max_reviews: int
    max_repairs: int
    max_rebuilds: int
    best_of_n: int
    director_max_tokens: int
    motion_max_tokens: int
    skill_budget_chars: int
    lessons_k: int
    examples_k: int
    qa_target: float
    persistent: bool


DEPTH_PROFILES: dict[DepthTier, DepthProfile] = {
    "fast": DepthProfile(
        id="fast",
        effort="low",
        max_steps=6,
        max_reviews=1,
        max_repairs=1,
        max_rebuilds=0,
        best_of_n=1,
        director_max_tokens=4000,
        motion_max_tokens=10000,
        skill_budget_chars=2500,
        lessons_k=2,
        examples_k=1,
        qa_target=7.5,
        persistent=False,
    ),
    "balanced": DepthProfile(
        id="balanced",
        effort="medium",
        max_steps=12,
        max_reviews=2,
        max_repairs=2,
        max_rebuilds=1,
        best_of_n=1,
        director_max_tokens=8000,
        motion_max_tokens=16000,
        skill_budget_chars=5000,
        lessons_k=4,
        examples_k=2,
        qa_target=8.5,
        persistent=False,
    ),
    "deep": DepthProfile(
        id="deep",
        effort="high",
        max_steps=24,
        max_reviews=3,
        max_repairs=3,
        max_rebuilds=2,
        best_of_n=1,
        director_max_tokens=12000,
        motion_max_tokens=24000,
        skill_budget_chars=8000,
        lessons_k=5,
        examples_k=2,
        qa_target=8.5,
        persistent=False,
    ),
    "ultra": DepthProfile(
        id="ultra",
        effort="high",
        max_steps=48,
        max_reviews=5,
        max_repairs=4,
        max_rebuilds=4,
        best_of_n=3,
        director_max_tokens=20000,
        motion_max_tokens=32000,
        skill_budget_chars=12000,
        lessons_k=8,
        examples_k=3,
        qa_target=9.0,
        persistent=False,
    ),
    "max": DepthProfile(
        id="max",
        effort="high",
        max_steps=96,
        max_reviews=8,
        max_repairs=6,
        max_rebuilds=6,
        best_of_n=5,
        director_max_tokens=32000,
        motion_max_tokens=48000,
        skill_budget_chars=16000,
        lessons_k=12,
        examples_k=4,
        qa_target=9.3,
        persistent=False,
    ),
    "persistent": DepthProfile(
        id="persistent",
        effort="high",
        max_steps=240,
        max_reviews=10,
        max_repairs=8,
        max_rebuilds=10,
        best_of_n=5,
        director_max_tokens=32000,
        motion_max_tokens=48000,
        skill_budget_chars=20000,
        lessons_k=15,
        examples_k=5,
        qa_target=9.5,
        persistent=True,
    ),
}


def get_depth_profile(depth: str | None) -> DepthProfile:
    key = (depth or "balanced").strip().lower()
    if key in DEPTH_PROFILES:
        return DEPTH_PROFILES[key]  # type: ignore[return-value]
    return DEPTH_PROFILES["balanced"]
