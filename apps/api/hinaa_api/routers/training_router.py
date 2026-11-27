"""HINAA Self-Improvement, Dataset Curation, Replay & Offline Training Registry Router."""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..evaluation.verify_matrix import load_matrix, record_check
from ..memory.lessons import LessonsStore
from ..runtime_paths import project_root
from ..tools.self_improver import SelfImprover
from ..training import (
    TrainingRunRegistry,
    audit_training_dataset,
    build_curriculum_plan,
    build_trl_training_recipe,
    collect_distillation_pairs,
    crystallize_lessons_from_traces,
    export_grpo_groups_jsonl,
    export_sanitized_dpo_jsonl,
    export_sft_jsonl,
    grade_trajectory_detailed,
    mine_hard_negative_dpo_pairs,
    replay_repair_and_critique,
)

router = APIRouter(tags=["Training & Alignment Observatory"])


def _resolve_export_root() -> Path:
    override = (os.environ.get("HINAA_TRAINING_EXPORT_DIR") or "").strip()
    if override:
        return Path(override)
    return project_root() / ".hina" / "training_exports"


def _candidate_user_id(request: Request, explicit: str | None = None) -> str:
    if explicit and explicit.strip():
        return explicit.strip()
    hdr = (request.headers.get("X-User-Id") or "").strip()
    return hdr or "default_user"


class CandidateReviewBody(BaseModel):
    status: Literal["pending_review", "approved", "rejected"]
    quality_score: int | None = Field(default=None, ge=0, le=100)
    user_id: str = "default_user"


class GradeExportBody(BaseModel):
    traces: list[dict[str, Any]] = Field(default_factory=list)
    mode: Literal["sft", "dpo", "grpo", "both"] = "both"
    min_reward: float = Field(0.60, ge=0.0, le=1.0)
    min_margin: float = Field(0.15, ge=0.0, le=1.0)
    max_domain_share: float = Field(0.85, ge=0.1, le=1.0)
    min_examples: int = Field(1, ge=1, le=10000)
    base_model: str = Field("Qwen/Qwen2.5-7B-Instruct", min_length=2, max_length=160)
    record_run: bool = True


class CrystallizeBody(BaseModel):
    traces: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/api/v1/training/summary")
@router.get("/v1/training/summary")
async def get_training_summary(request: Request, user_id: str | None = None) -> dict[str, Any]:
    mem = getattr(request.app.state, "memory_service", None)
    candidate_counts = (
        mem.get_training_candidate_counts(user_id=user_id)
        if mem is not None
        else {"pending_review": 0, "approved": 0, "rejected": 0, "total": 0}
    )
    lessons = [
        {
            "id": r.id,
            "topic": r.topic,
            "failure_pattern": r.failure_pattern,
            "fix_pattern": r.fix_pattern,
            "hits": r.hits,
            "last_used_at": r.last_used_at,
        }
        for r in LessonsStore().list_recent(limit=20)
    ]
    improver = SelfImprover().summary()
    runs = TrainingRunRegistry().list_runs(limit=20)
    matrix = load_matrix()
    training_checks: dict[str, Any] = {
        target: {k: v.model_dump(mode="json") for k, v in cols.items()}
        for target, cols in matrix.checks.items()
        if target.startswith("training:")
    }
    return {
        "onlineTraining": False,
        "online_weight_update": False,
        "requires_manual_gpu_launch": True,
        "candidate_counts": candidate_counts,
        "lessons_count": len(lessons),
        "recent_lessons": lessons,
        "improver": improver,
        "runs": runs,
        "verification_checks": training_checks,
    }


@router.get("/api/v1/training/candidates")
async def list_training_candidates_api(
    request: Request,
    status: str = "pending_review",
    limit: int = 50,
    user_id: str | None = None,
) -> dict[str, Any]:
    mem = getattr(request.app.state, "memory_service", None)
    if mem is None:
        return {"onlineTraining": False, "candidates": []}
    uid = _candidate_user_id(request, user_id)
    rows = mem.list_training_candidates(uid, status=status, limit=max(1, min(200, limit)))
    return {"onlineTraining": False, "candidates": rows}


@router.post("/api/v1/training/candidates/{candidate_id}/review")
@router.post("/v1/training/candidates/{candidate_id}/review")
async def review_training_candidate_api(
    candidate_id: str,
    body: CandidateReviewBody,
    request: Request,
) -> dict[str, Any]:
    mem = getattr(request.app.state, "memory_service", None)
    if mem is None:
        raise HTTPException(status_code=503, detail="Memory service unavailable")
    uid = _candidate_user_id(request, body.user_id)
    updated = mem.review_training_candidate(
        candidate_id,
        uid,
        status=body.status,
        quality_score=body.quality_score,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Training candidate not found")
    return {"onlineTraining": False, "candidate": updated}


@router.post("/api/v1/training/grade-and-export")
@router.post("/v1/training/grade-and-export")
async def grade_and_export_training_data(body: GradeExportBody) -> dict[str, Any]:
    if not body.traces:
        raise HTTPException(status_code=422, detail="At least one execution trace is required")

    breakdowns = [grade_trajectory_detailed(t).model_dump(mode="json") for t in body.traces]
    curriculum = build_curriculum_plan(body.traces)

    batch_dir = _resolve_export_root() / f"batch-{int(time.time() * 1000)}"
    batch_dir.mkdir(parents=True, exist_ok=True)
    reg = TrainingRunRegistry()

    result: dict[str, Any] = {
        "onlineTraining": False,
        "online_weight_update": False,
        "requires_manual_gpu_launch": True,
        "traces_graded": len(breakdowns),
        "breakdowns": breakdowns,
        "curriculum": curriculum,
        "manifests": {},
        "audits": {},
        "recipes": {},
        "recorded_runs": [],
    }

    if body.mode in {"sft", "both"}:
        sft_path = batch_dir / "sft.jsonl"
        sft_manifest = export_sft_jsonl(body.traces, sft_path, min_reward=body.min_reward)
        sft_audit = audit_training_dataset(
            sft_path,
            max_domain_share=body.max_domain_share,
            min_examples=body.min_examples,
            min_reward=0.0,
        )
        sft_recipe = build_trl_training_recipe(
            mode="sft",
            dataset_path=sft_path,
            base_model=body.base_model,
        )
        result["manifests"]["sft"] = sft_manifest.model_dump(mode="json")
        result["audits"]["sft"] = sft_audit
        result["recipes"]["sft"] = sft_recipe
        if body.record_run:
            result["recorded_runs"].append(
                reg.record_run(
                    mode="sft",
                    dataset_path=sft_path,
                    example_count=sft_manifest.exported_count,
                    policy_passed=bool(sft_audit["passed"]),
                    recipe=sft_recipe,
                    notes=str(sft_audit.get("detail") or ""),
                )
            )

    if body.mode in {"dpo", "both"}:
        dpo_path = batch_dir / "dpo.jsonl"
        dpo_manifest = export_sanitized_dpo_jsonl(
            body.traces,
            dpo_path,
            min_score_gap=body.min_margin,
        )
        dpo_count = dpo_manifest.exported_count
        dpo_manifest_dict = dpo_manifest.model_dump(mode="json")
        if dpo_count == 0:
            distilled = collect_distillation_pairs(
                body.traces,
                min_margin=body.min_margin,
                out_path=dpo_path,
            )
            if not distilled:
                distilled = mine_hard_negative_dpo_pairs(body.traces, out_path=dpo_path)
            if distilled:
                dpo_count = len(distilled)
                dpo_manifest_dict["exported_count"] = dpo_count
        dpo_audit = audit_training_dataset(
            dpo_path,
            max_domain_share=body.max_domain_share,
            min_examples=body.min_examples,
            min_reward=0.0,
        )
        dpo_recipe = build_trl_training_recipe(
            mode="dpo",
            dataset_path=dpo_path,
            base_model=body.base_model,
        )
        dpo_manifest_dict["dataset_sha256"] = dpo_recipe["dataset_sha256"]
        result["manifests"]["dpo"] = dpo_manifest_dict
        result["audits"]["dpo"] = dpo_audit
        result["recipes"]["dpo"] = dpo_recipe
        if body.record_run:
            result["recorded_runs"].append(
                reg.record_run(
                    mode="dpo",
                    dataset_path=dpo_path,
                    example_count=dpo_count,
                    policy_passed=bool(dpo_audit["passed"]),
                    recipe=dpo_recipe,
                    notes=str(dpo_audit.get("detail") or ""),
                )
            )

    if body.mode == "grpo":
        grpo_path = batch_dir / "grpo.jsonl"
        grpo_manifest = export_grpo_groups_jsonl(body.traces, grpo_path)
        grpo_audit = audit_training_dataset(
            grpo_path,
            max_domain_share=body.max_domain_share,
            min_examples=body.min_examples,
        )
        grpo_recipe = build_trl_training_recipe(
            mode="grpo",
            dataset_path=grpo_path,
            base_model=body.base_model,
        )
        result["manifests"]["grpo"] = grpo_manifest.model_dump(mode="json")
        result["audits"]["grpo"] = grpo_audit
        result["recipes"]["grpo"] = grpo_recipe
        if body.record_run:
            result["recorded_runs"].append(
                reg.record_run(
                    mode="grpo",
                    dataset_path=grpo_path,
                    example_count=grpo_manifest.exported_count,
                    policy_passed=bool(grpo_audit["passed"]),
                    recipe=grpo_recipe,
                    notes=str(grpo_audit.get("detail") or ""),
                )
            )

    return result


@router.get("/api/v1/training/lessons")
@router.get("/v1/training/lessons")
async def list_training_lessons(limit: int = 30) -> dict[str, Any]:
    rows = [
        {
            "id": r.id,
            "topic": r.topic,
            "failure_pattern": r.failure_pattern,
            "fix_pattern": r.fix_pattern,
            "hits": r.hits,
            "last_used_at": r.last_used_at,
        }
        for r in LessonsStore().list_recent(limit=max(1, min(200, limit)))
    ]
    return {"lessons": rows, "improver": SelfImprover().summary()}


@router.post("/api/v1/training/lessons/crystallize")
@router.post("/v1/training/lessons/crystallize")
async def crystallize_training_lessons(body: CrystallizeBody) -> dict[str, Any]:
    summary = crystallize_lessons_from_traces(body.traces, store=LessonsStore())
    return {"onlineTraining": False, **summary}


@router.get("/api/v1/training/replay")
@router.get("/v1/training/replay")
@router.post("/api/v1/training/replay")
@router.post("/v1/training/replay")
async def run_deterministic_replay() -> dict[str, Any]:
    report = replay_repair_and_critique()
    record_check(
        "training:replay",
        "repair_convergence",
        report["convergence_rate_pct"] == 100.0,
        f"repair {report['repair_passed']}/{report['repair_total']} ({report['convergence_rate_pct']}%)",
    )
    record_check(
        "training:replay",
        "critique_grounding",
        report["critique_accuracy_pct"] == 100.0,
        f"critique {report['critique_passed']}/{report['critique_total']} ({report['critique_accuracy_pct']}%)",
    )
    return report


@router.get("/api/v1/training/runs")
@router.get("/v1/training/runs")
async def list_training_runs_api(limit: int = 30) -> dict[str, Any]:
    return {
        "onlineTraining": False,
        "online_weight_update": False,
        "runs": TrainingRunRegistry().list_runs(limit=limit),
    }
