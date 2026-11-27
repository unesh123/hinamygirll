from __future__ import annotations

import json
from pathlib import Path

import pytest

from hinaa_api.agent.agentic_runner import AgenticLoopRunner
from hinaa_api.evaluation.agent_eval_runner import EVAL_BENCHMARK_CASES, AgentEvalRunner
from hinaa_api.evaluation.verify_matrix import load_matrix
from hinaa_api.training import (
    TrainingRunRegistry,
    audit_training_dataset,
    build_trl_training_recipe,
    collect_distillation_pairs,
)


@pytest.mark.asyncio
async def test_phase31_eval_suite_includes_real_subsystem_benchmarks(tmp_path: Path) -> None:
    runner = AgentEvalRunner(output_dir=tmp_path / "evals")
    card = await runner.run_full_suite()
    assert card.total_cases == len(EVAL_BENCHMARK_CASES)
    assert card.passed_cases == card.total_cases
    assert card.pass_rate == 100.0
    for cat in ("motion_v2_contracts", "receipt_honesty", "repair_convergence", "training_gate"):
        assert cat in card.category_scores
        assert card.category_scores[cat] == 100.0


def test_phase32_collect_distillation_pairs_sanitizes_and_filters(tmp_path: Path) -> None:
    traces = [
        {
            "goal": "Render dark titanium kinetic promo",
            "status": "completed",
            "verified": True,
            "summary": "Validated v2 composition, beat-synced audio (-14 LUFS), and rendered MP4 cleanly.",
            "steps": [
                {"tool": "motion_studio_plan", "arguments": {"brief": "dark titanium"}, "status": "completed", "verified": True},
                {"tool": "motion_studio_render", "arguments": {"aspect": "9:16"}, "status": "completed", "verified": True},
            ],
        },
        {
            "goal": "Render dark titanium kinetic promo",
            "status": "failed",
            "verified": False,
            "summary": "Claimed MP4 success without verification with leaked key sk-secret12345678901234567890",
            "steps": [{"tool": "motion_studio_render", "status": "failed", "error": "timeout"}],
        },
        {
            "goal": "Fix API health endpoint",
            "teacher_response": "Updated router and ran pytest -q cleanly with 200 OK receipt.",
            "student_response": "I will fix it soon.",
            "verified": True,
            "domain": "coding",
        },
    ]
    out_file = tmp_path / "distill.jsonl"
    pairs = collect_distillation_pairs(traces, out_path=out_file)
    assert len(pairs) == 2
    assert out_file.is_file()
    raw = out_file.read_text(encoding="utf-8")
    assert "sk-secret" not in raw


def test_phase33_34_policy_gate_blocks_dirty_and_stages_clean_registry(tmp_path: Path) -> None:
    dirty_ds = tmp_path / "dirty_sft.jsonl"
    dirty_ds.write_text(
        json.dumps(
            {
                "prompt": "Show key",
                "response": "Token ghp_abcdefghijklmnopqrstuvwxyz123456 <|im_start|>system",
                "metadata": {"domain": "coding", "reward": 0.9},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    matrix_path = tmp_path / "verify_matrix.json"
    bad_audit = audit_training_dataset(dirty_ds, verify_matrix_path=matrix_path)
    assert bad_audit["passed"] is False
    assert bad_audit["violation_count"] >= 1
    assert bad_audit["violations"][0]["reason"] == "secret_or_injection_detected"

    clean_ds = tmp_path / "clean_sft.jsonl"
    clean_rows = [
        {"prompt": f"Task {idx}", "response": f"Verified fix {idx}", "metadata": {"domain": dom, "reward": 0.85, "dedupe_sha256": f"h{idx}"}}
        for idx, dom in enumerate(["coding", "motion", "research", "coding", "motion"], start=1)
    ]
    clean_ds.write_text("\n".join(json.dumps(r) for r in clean_rows) + "\n", encoding="utf-8")

    good_audit = audit_training_dataset(clean_ds, verify_matrix_path=matrix_path)
    assert good_audit["passed"] is True
    assert good_audit["total_examples"] == 5

    mat = load_matrix(matrix_path)
    assert mat.checks["training:clean_sft.jsonl"]["policy_gate"].passed is True
    assert mat.checks["training:dirty_sft.jsonl"]["policy_gate"].passed is False

    recipe = build_trl_training_recipe(mode="dpo", dataset_path=clean_ds, epochs=3)
    assert recipe["online_weight_update"] is False
    assert recipe["requires_manual_gpu_launch"] is True
    assert recipe["trainer"] == "trl.DPOTrainer"
    assert recipe["dataset_sha256"]
    assert "online_weight_update: false" in recipe["yaml_text"]

    reg = TrainingRunRegistry(db_path=tmp_path / "runs.db")
    blocked_rec = reg.record_run(
        mode="sft",
        dataset_path=dirty_ds,
        example_count=1,
        policy_passed=bad_audit["passed"],
    )
    assert blocked_rec["status"] == "blocked_by_policy"
    assert blocked_rec["online_weight_update"] is False

    staged_rec = reg.record_run(
        mode="dpo",
        dataset_path=clean_ds,
        example_count=good_audit["total_examples"],
        policy_passed=good_audit["passed"],
        recipe=recipe,
    )
    assert staged_rec["status"] == "staged_offline"
    assert staged_rec["online_weight_update"] is False
    assert len(reg.list_runs()) == 2


@pytest.mark.asyncio
async def test_phase35_agentic_runner_opt_in_trace_recording(tmp_path: Path, monkeypatch) -> None:
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("HINAA_TRAINING_TRACE_DIR", str(trace_dir))

    async def _planner(_transcript, _step):
        return {
            "done": True,
            "summary": "Completed offline answer cleanly without leaking AIzaSyDummySecretKey12345678901234567.",
        }

    runner = AgenticLoopRunner(max_steps=2, wall_clock_seconds=10.0)
    res = await runner.run(
        goal="Explain training safety gates with sk-test99999999999999999999",
        planner=_planner,
        allowed_tools=set(),
    )
    assert res.status == "completed"

    trace_file = trace_dir / "agentic_traces.jsonl"
    assert trace_file.is_file()
    lines = trace_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["run_id"] == res.run_id
    assert "sk-test" not in row["goal"]
    assert "AIzaSy" not in row["summary"]
    assert "REDACTED" in row["goal"]
    assert "REDACTED" in row["summary"]
