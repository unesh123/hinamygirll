from __future__ import annotations

import json
from pathlib import Path

from hinaa_api.memory.lessons import LessonsStore
from hinaa_api.skills.synthesize import synthesize_skill_from_trajectory
from hinaa_api.society.metrics import SocietyMetricsStore
from hinaa_api.tools.self_improver import DEFAULT_STRATEGY_WEIGHTS, SelfImprover, resolve_learnings_path
from hinaa_api.training import (
    crystallize_lessons_from_traces,
    distill_episodes_to_preferences,
    replay_repair_and_critique,
)


def test_self_improver_defaults_bounds_env_override_and_persistence(tmp_path: Path, monkeypatch) -> None:
    env_path = tmp_path / "env_learnings.json"
    monkeypatch.setenv("HINAA_LEARNINGS_PATH", str(env_path))
    assert resolve_learnings_path() == env_path
    assert "exploit_bypass" not in DEFAULT_STRATEGY_WEIGHTS
    assert {"motion_v2", "code_repair", "foundry_build", "audio_beat_sync"} <= set(DEFAULT_STRATEGY_WEIGHTS)

    improver = SelfImprover()
    for _ in range(30):
        res_hi = improver.record_outcome("motion_v2", True, "Verified 1080x1920 render")
    assert res_hi["new_weight"] <= 5.0
    for _ in range(40):
        res_lo = improver.record_outcome("code_repair", False, "Mock timeout failure")
    assert res_lo["new_weight"] >= 0.1

    assert env_path.is_file()
    lessons = improver.list_lessons(limit=10)
    assert len(lessons) == 10
    reloaded = SelfImprover(learnings_path=env_path)
    summary = reloaded.summary()
    assert summary["total_tasks"] == 70
    assert summary["strategy_weights"]["motion_v2"] == res_hi["new_weight"]
    assert summary["strategy_weights"]["code_repair"] == res_lo["new_weight"]


def test_crystallize_lessons_deduplicates_and_reinforces_hits(tmp_path: Path) -> None:
    metrics = SocietyMetricsStore(tmp_path / "metrics.json")
    store = LessonsStore(db_path=tmp_path / "lessons.db", metrics=metrics)

    trace = {
        "goal": "Fix MotionComposition keyframe duration and render clean MP4",
        "status": "completed",
        "verified": True,
        "summary": "Clamped layer end <= scene duration and re-validated MotionComposition.",
        "steps": [
            {
                "tool": "motion_studio_validate",
                "status": "failed",
                "error": "Layer end exceeds scene duration with token sk-secret999999999999999999",
            },
            {
                "tool": "motion_studio_render",
                "status": "completed",
                "verified": True,
                "observation": "Rendered 1080x1920 MP4 cleanly",
            },
        ],
    }

    first = crystallize_lessons_from_traces([trace], store=store)
    assert first["lessons_created"] == 1
    assert first["lessons_reinforced"] == 0
    assert len(first["topics"]) == 1

    second = crystallize_lessons_from_traces([trace], store=store)
    assert second["lessons_created"] == 0
    assert second["lessons_reinforced"] == 1

    recent = store.list_recent(limit=5)
    assert len(recent) == 1
    assert recent[0].hits == 2
    assert "sk-secret" not in recent[0].failure_pattern
    assert "REDACTED" in recent[0].failure_pattern


def test_synthesize_skill_from_trajectory_requires_verified_and_respects_overwrite(tmp_path: Path) -> None:
    metrics = SocietyMetricsStore(tmp_path / "metrics.json")
    out_root = tmp_path / "skills"

    unverified_trace = {
        "goal": "Render unverified clip",
        "status": "completed",
        "verified": False,
        "steps": [
            {"tool": "step_one", "status": "completed"},
            {"tool": "step_two", "status": "completed"},
        ],
    }
    assert synthesize_skill_from_trajectory(unverified_trace, output_root=out_root, metrics=metrics) is None

    verified_trace = {
        "goal": "Build verified FastAPI endpoint and run pytest",
        "status": "completed",
        "verified": True,
        "steps": [
            {"tool": "workspace_edit_file", "status": "completed"},
            {
                "tool": "workspace_run_command",
                "status": "failed",
                "error": "Missing pydantic Field import",
            },
            {
                "tool": "workspace_run_command",
                "status": "completed",
                "arguments": {"command": "pytest -q apps/api/tests"},
            },
        ],
    }
    created = synthesize_skill_from_trajectory(verified_trace, output_root=out_root, metrics=metrics)
    assert created is not None
    assert created.path.name == "SKILL.md"
    assert created.path.is_file()
    md_text = created.path.read_text(encoding="utf-8")
    assert "Missing pydantic Field import" in md_text

    # Duplicate without overwrite returns None
    assert synthesize_skill_from_trajectory(verified_trace, output_root=out_root, metrics=metrics) is None
    # With overwrite=True succeeds
    overwritten = synthesize_skill_from_trajectory(
        verified_trace,
        output_root=out_root,
        overwrite=True,
        metrics=metrics,
    )
    assert overwritten is not None


def test_distill_episodes_to_preferences_sanitizes_and_dedupes(tmp_path: Path) -> None:
    out_file = tmp_path / "prefs.jsonl"
    episodes = [
        {
            "topic": "user_timezone",
            "superseded_claim": "Timezone is UTC (token ghp_abcdefghijklmnopqrstuvwxyz123456)",
            "updated_claim": "Timezone is Asia/Kathmandu",
        },
        {
            "topic": "user_timezone",
            "superseded_claim": "Timezone is UTC (token ghp_abcdefghijklmnopqrstuvwxyz123456)",
            "updated_claim": "Timezone is Asia/Kathmandu",
        },
        {
            "topic": "unchanged",
            "superseded_claim": "Same",
            "updated_claim": "Same",
        },
    ]

    pairs = distill_episodes_to_preferences(episodes, out_path=out_file)
    assert len(pairs) == 1
    assert pairs[0]["chosen"] == "Timezone is Asia/Kathmandu"
    assert "ghp_" not in pairs[0]["rejected"]
    assert "REDACTED" in pairs[0]["rejected"]
    lines = out_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    parsed = json.loads(lines[0])
    assert parsed["metadata"]["source"] == "episode_contradiction_distiller"


def test_replay_repair_and_critique_full_convergence_and_grounding() -> None:
    report = replay_repair_and_critique()
    assert report["repair_total"] >= 2
    assert report["convergence_rate_pct"] == 100.0
    assert report["critique_total"] >= 2
    assert report["critique_accuracy_pct"] == 100.0
