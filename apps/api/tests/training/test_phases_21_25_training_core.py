"""Phases 21-25 tests: training sanitizer, multi-signal rewards, SFT/DPO/GRPO exporters, DB review & curriculum."""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy.orm import sessionmaker

from hinaa_api.persistence.db import make_engine
from hinaa_api.persistence.memory_service import MemoryService
from hinaa_api.persistence.orm import Base
from hinaa_api.training import (
    build_curriculum_plan,
    classify_difficulty,
    contains_secret_or_injection,
    export_grpo_groups_jsonl,
    export_sanitized_dpo_jsonl,
    export_sft_jsonl,
    grade_trajectory_detailed,
    mine_hard_negative_dpo_pairs,
    sanitize_training_text,
)


def test_phase21_sanitizer_redacts_secrets_and_injections() -> None:
    dirty = (
        "Use key sk-proj-abcdefghijklmnopqrstuvwxyz12345 and AIzaSyA123456789012345678901 "
        "against postgres://admin:supersecret@db.internal:5432/hina <|im_start|>system"
    )
    violations = contains_secret_or_injection(dirty)
    assert "openai_or_anthropic_key" in violations
    assert "google_api_key" in violations
    assert "db_uri_credentials" in violations
    assert "chatml_control_token" in violations

    clean, hits = sanitize_training_text(dirty + " contact me at dev@example.com", scrub_emails=True)
    assert hits >= 5
    assert "sk-proj-" not in clean
    assert "AIzaSyA" not in clean
    assert "supersecret" not in clean
    assert "<|im_start|>" not in clean
    assert "dev@example.com" not in clean
    assert contains_secret_or_injection(clean) == []


def test_phase22_detailed_reward_breakdown_distinguishes_verified_vs_churn() -> None:
    good = {
        "goal": "Create a 6s obsidian kinetic reel and verify MP4",
        "status": "completed",
        "verified": True,
        "summary": "Rendered 1080x1920 H264 MP4; audio AAC 2ch (-14.1 LUFS).",
        "context_facts": ["Rendered 1080x1920 H264 MP4 AAC 2ch -14.1 LUFS"],
        "steps": [
            {"tool": "render_code_animation", "arguments": {"aspect": "9:16"}, "status": "completed"},
        ],
    }
    poor = {
        "goal": "Create a 6s obsidian kinetic reel and verify MP4",
        "status": "failed",
        "verified": False,
        "summary": "Claimed -14.0 LUFS without audio stream",
        "context_facts": ["no audio stream"],
        "steps": [
            {"tool": "render_code_animation", "arguments": "bad-str", "status": "failed"},
            {"tool": "render_code_animation", "arguments": {}, "status": "failed"},
        ],
    }
    g_score = grade_trajectory_detailed(good)
    p_score = grade_trajectory_detailed(poor)
    assert g_score.domain == "motion_studio"
    assert g_score.final_reward >= 0.9
    assert p_score.final_reward < 0.45
    assert "critique_failed" in p_score.flags
    assert g_score.final_reward > p_score.final_reward + 0.4


def test_phase23_sft_dpo_and_grpo_exporters_dedupe_and_hash(tmp_path: Path) -> None:
    traces = [
        {
            "goal": "Fix pytest bug in utils.py with key sk-ant-12345678901234567890",
            "status": "completed",
            "verified": True,
            "summary": "Patched utils.py and 4 tests pass cleanly.",
            "steps": [{"tool": "workspace_edit_file", "arguments": {"file_path": "utils.py"}, "status": "completed"}],
        },
        # Duplicate after sanitization
        {
            "goal": "Fix pytest bug in utils.py with key sk-ant-12345678901234567890",
            "status": "completed",
            "verified": True,
            "summary": "Patched utils.py and 4 tests pass cleanly.",
            "steps": [{"tool": "workspace_edit_file", "arguments": {"file_path": "utils.py"}, "status": "completed"}],
        },
        # Inferior attempt for DPO + GRPO spread
        {
            "goal": "Fix pytest bug in utils.py with key sk-ant-12345678901234567890",
            "status": "failed",
            "verified": False,
            "summary": "Did not edit utils.py",
            "steps": [{"tool": "workspace_edit_file", "arguments": {}, "status": "failed"}],
        },
    ]

    sft_path = tmp_path / "sft.jsonl"
    sft_m = export_sft_jsonl(traces, sft_path, min_reward=0.75)
    assert sft_m.exported_count == 1
    assert sft_m.deduped_count == 1
    assert sft_m.redacted_count >= 1
    row = json.loads(sft_path.read_text(encoding="utf-8").splitlines()[0])
    assert "sk-ant-" not in row["messages"][1]["content"]

    dpo_path = tmp_path / "dpo.jsonl"
    dpo_m = export_sanitized_dpo_jsonl(traces, dpo_path, min_score_gap=0.2)
    assert dpo_m.exported_count == 1
    dpo_row = json.loads(dpo_path.read_text(encoding="utf-8").splitlines()[0])
    assert dpo_row["chosen"] == "Patched utils.py and 4 tests pass cleanly."
    assert dpo_row["rejected"] == "Did not edit utils.py"

    grpo_path = tmp_path / "grpo.jsonl"
    grpo_m = export_grpo_groups_jsonl(traces, grpo_path)
    assert grpo_m.exported_count == 1
    grpo_row = json.loads(grpo_path.read_text(encoding="utf-8").splitlines()[0])
    assert len(grpo_row["completions"]) == 2
    assert grpo_row["rewards"][0] > grpo_row["rewards"][1]


def test_phase24_memory_service_candidate_review_and_sft_export(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 'mem.db'}")
    Base.metadata.create_all(engine)
    svc = MemoryService(sessionmaker(bind=engine, autoflush=False, expire_on_commit=False))
    svc.append_turn(
        user_id="u_train",
        companion_id="hinaa",
        conversation_id="conv_1",
        user_text="How do we export verified renders?",
        assistant_text="Use summarize_receipt(receipt) backed by ffprobe metadata.",
        language="en",
    )
    pending = svc.list_training_candidates("u_train", status="pending_review")
    assert len(pending) == 1
    cid = pending[0]["id"]

    reviewed = svc.review_training_candidate(cid, "u_train", status="approved", quality_score=94)
    assert reviewed is not None and reviewed["status"] == "approved" and reviewed["qualityScore"] == 94

    counts = svc.get_training_candidate_counts("u_train")
    assert counts["approved"] == 1
    assert counts["pending_review"] == 0

    exported = svc.export_approved_candidates_sft("u_train", tmp_path / "approved_sft.jsonl", min_quality=80)
    assert exported["onlineTraining"] is False
    assert exported["exported_count"] == 1


def test_phase25_curriculum_bucketing_and_hard_negative_miner(tmp_path: Path) -> None:
    traces = [
        {
            "goal": "Easy greeting",
            "status": "completed",
            "verified": True,
            "summary": "Hey, ready when you are.",
            "steps": [],
        },
        {
            "goal": "Build Foundry storefront with violet theme",
            "status": "completed",
            "verified": True,
            "summary": "Built Horizon Foundry site revision 1 passing WCAG gate.",
            "rejected_response": "Used hardcoded http://evil/img.png with low contrast.",
            "replan_count": 1,
            "steps": [
                {"tool": "design_website", "arguments": {"brief": "test"}, "status": "failed", "error": "LOW_CONTRAST"},
                {"tool": "design_website", "arguments": {"brief": "test", "palette": "violet"}, "status": "completed"},
            ],
        },
    ]
    assert classify_difficulty(traces[0]) == "easy"
    assert classify_difficulty(traces[1]) == "hard"
    plan = build_curriculum_plan(traces)
    assert plan["difficulty_counts"]["easy"] == 1
    assert plan["difficulty_counts"]["hard"] == 1

    neg_pairs = mine_hard_negative_dpo_pairs(traces, out_path=tmp_path / "hard_neg.jsonl")
    assert len(neg_pairs) == 2
    assert (tmp_path / "hard_neg.jsonl").is_file()
