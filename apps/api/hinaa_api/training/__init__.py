"""Trajectory grading, sanitization, curriculum mining, and offline dataset exporters."""

from .crystallizer import crystallize_lessons_from_traces
from .curriculum import build_curriculum_plan, classify_difficulty, mine_hard_negative_dpo_pairs
from .episode_distiller import distill_episodes_to_preferences
from .exporters import (
    DatasetExportManifest,
    export_grpo_groups_jsonl,
    export_sanitized_dpo_jsonl,
    export_sft_jsonl,
)
from .grade import (
    DetailedRewardBreakdown,
    GradedTrajectory,
    evaluate_tool_call_sequence,
    export_dpo_pairs,
    grade_trajectory,
    grade_trajectory_detailed,
)
from .replay import replay_repair_and_critique
from .sanitizer import contains_secret_or_injection, dedupe_key, sanitize_training_text

__all__ = [
    "DatasetExportManifest",
    "DetailedRewardBreakdown",
    "GradedTrajectory",
    "build_curriculum_plan",
    "classify_difficulty",
    "contains_secret_or_injection",
    "crystallize_lessons_from_traces",
    "dedupe_key",
    "distill_episodes_to_preferences",
    "evaluate_tool_call_sequence",
    "export_dpo_pairs",
    "export_grpo_groups_jsonl",
    "export_sanitized_dpo_jsonl",
    "export_sft_jsonl",
    "grade_trajectory",
    "grade_trajectory_detailed",
    "mine_hard_negative_dpo_pairs",
    "replay_repair_and_critique",
    "sanitize_training_text",
]
