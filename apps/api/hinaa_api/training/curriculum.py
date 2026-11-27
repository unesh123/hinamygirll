"""Curriculum difficulty bucketing & hard-negative preference miner."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from .grade import grade_trajectory_detailed
from .sanitizer import dedupe_key, sanitize_training_text


def classify_difficulty(trace: dict[str, Any]) -> Literal["easy", "medium", "hard"]:
    """Assign curriculum difficulty from step count, repair attempts, and failure pressure."""
    steps = list(trace.get("steps") or [])
    failed = sum(1 for s in steps if isinstance(s, dict) and str(s.get("status") or "").lower() == "failed")
    replan_count = int(trace.get("replan_count") or 0)
    if failed >= 2 or replan_count >= 1 or len(steps) >= 6:
        return "hard"
    if len(steps) >= 3 or failed == 1:
        return "medium"
    return "easy"


def build_curriculum_plan(traces: list[dict[str, Any]]) -> dict[str, Any]:
    """Bucket scored trajectories into `easy -> medium -> hard` progressive training stages."""
    buckets: dict[str, list[dict[str, Any]]] = {"easy": [], "medium": [], "hard": []}
    domains: dict[str, int] = {}

    for raw in traces:
        reward = grade_trajectory_detailed(raw)
        diff = classify_difficulty(raw)
        domains[reward.domain] = domains.get(reward.domain, 0) + 1
        buckets[diff].append(
            {
                "goal": reward.goal,
                "domain": reward.domain,
                "difficulty": diff,
                "reward": reward.final_reward,
                "verified": reward.verified,
                "steps_count": reward.steps_count,
            }
        )

    for diff in buckets:
        buckets[diff].sort(key=lambda item: item["reward"], reverse=True)

    return {
        "total_traces": len(traces),
        "difficulty_counts": {k: len(v) for k, v in buckets.items()},
        "domain_counts": domains,
        "stages": [
            {"stage": "easy", "items": buckets["easy"]},
            {"stage": "medium", "items": buckets["medium"]},
            {"stage": "hard", "items": buckets["hard"]},
        ],
    }


def mine_hard_negative_dpo_pairs(
    traces: list[dict[str, Any]],
    out_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Mine high-signal DPO pairs from traces containing repaired/rejected intermediate attempts."""
    pairs: list[dict[str, Any]] = []
    seen: set[str] = set()

    for raw in traces:
        reward = grade_trajectory_detailed(raw)
        chosen_raw = str(raw.get("summary") or raw.get("response") or "").strip()
        if not reward.goal or not reward.verified or not chosen_raw:
            continue

        # Source 1: explicit rejected draft or prior failed attempt recorded on trace
        neg_candidates: list[str] = []
        if isinstance(raw.get("rejected_response"), str) and raw["rejected_response"].strip():
            neg_candidates.append(raw["rejected_response"].strip())
        for step in raw.get("steps") or []:
            if not isinstance(step, dict):
                continue
            if str(step.get("status") or "").lower() == "failed":
                err_txt = str(step.get("error") or step.get("observation") or "").strip()
                if err_txt:
                    neg_candidates.append(f"Attempted {step.get('tool', 'action')} incorrectly: {err_txt[:400]}")

        for neg in neg_candidates:
            clean_p, _ = sanitize_training_text(reward.goal)
            clean_chosen, _ = sanitize_training_text(chosen_raw)
            clean_neg, _ = sanitize_training_text(neg)
            if clean_chosen == clean_neg:
                continue
            dk = dedupe_key(clean_p, f"{clean_chosen}\n---\n{clean_neg}")
            if dk in seen:
                continue
            seen.add(dk)
            pairs.append(
                {
                    "prompt": clean_p,
                    "chosen": clean_chosen,
                    "rejected": clean_neg,
                    "domain": reward.domain,
                    "difficulty": classify_difficulty(raw),
                    "metadata": {
                        "source": "hard_negative_miner",
                        "chosen_reward": reward.final_reward,
                        "dedupe_sha256": dk,
                    },
                }
            )

    if out_path is not None:
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("w", encoding="utf-8") as fh:
            for row in pairs:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return pairs
