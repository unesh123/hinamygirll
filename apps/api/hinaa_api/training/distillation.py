"""Distill high-reward verified traces vs weak/unverified attempts into clean preference pairs."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .grade import grade_trajectory_detailed
from .sanitizer import contains_secret_or_injection, dedupe_key, sanitize_training_text


def collect_distillation_pairs(
    traces: list[dict[str, Any]],
    *,
    min_chosen_reward: float = 0.65,
    max_rejected_reward: float = 0.55,
    min_margin: float = 0.1,
    out_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Pair verified strong teacher completions with weak/unverified student completions.

    Supports both:
    - Explicitly paired dicts (`teacher_response` / `chosen` + `student_response` / `rejected`), and
    - Multiple traces sharing the same normalized goal/prompt where one clears `min_chosen_reward`
      and another fails verification or falls below `max_rejected_reward`.
    """
    pairs: list[dict[str, Any]] = []
    seen: set[str] = set()
    grouped: dict[str, list[tuple[dict[str, Any], float, bool, str, str]]] = {}

    for item in traces:
        if not isinstance(item, dict):
            continue
        goal = str(item.get("goal") or item.get("prompt") or "").strip()
        if not goal:
            continue

        teacher_text = str(item.get("teacher_response") or item.get("chosen") or "").strip()
        student_text = str(item.get("student_response") or item.get("rejected") or "").strip()
        if teacher_text and student_text and teacher_text != student_text:
            clean_p, _ = sanitize_training_text(goal)
            clean_c, _ = sanitize_training_text(teacher_text)
            clean_r, _ = sanitize_training_text(student_text)
            if (
                not clean_p
                or not clean_c
                or not clean_r
                or contains_secret_or_injection(clean_p)
                or contains_secret_or_injection(clean_c)
            ):
                continue
            dk = dedupe_key(clean_p, f"{clean_c}\n---\n{clean_r}")
            if dk not in seen:
                seen.add(dk)
                pairs.append(
                    {
                        "prompt": clean_p,
                        "chosen": clean_c,
                        "rejected": clean_r,
                        "metadata": {
                            "source": "teacher_student_explicit",
                            "domain": str(item.get("domain") or "general"),
                            "teacher_verified": bool(item.get("verified", True)),
                            "dedupe_sha256": dk,
                        },
                    }
                )
            continue

        breakdown = grade_trajectory_detailed(item)
        summary_text = str(item.get("response") or item.get("summary") or "").strip()
        if not summary_text:
            continue
        key = " ".join(goal.lower().split())[:240]
        grouped.setdefault(key, []).append(
            (item, breakdown.final_reward, breakdown.verified, breakdown.domain, summary_text)
        )

    for _norm_goal, entries in grouped.items():
        teachers = [e for e in entries if e[2] and e[1] >= min_chosen_reward]
        students = [e for e in entries if (not e[2]) or e[1] <= max_rejected_reward]
        if not teachers or not students:
            continue
        best = max(teachers, key=lambda e: e[1])
        weakest = min(students, key=lambda e: e[1])
        if best[1] - weakest[1] < min_margin:
            continue
        raw_goal = str(best[0].get("goal") or best[0].get("prompt") or "").strip()
        clean_p, _ = sanitize_training_text(raw_goal)
        clean_c, _ = sanitize_training_text(best[4])
        clean_r, _ = sanitize_training_text(weakest[4])
        if (
            not clean_p
            or not clean_c
            or not clean_r
            or clean_c == clean_r
            or contains_secret_or_injection(clean_p)
            or contains_secret_or_injection(clean_c)
        ):
            continue
        dk = dedupe_key(clean_p, f"{clean_c}\n---\n{clean_r}")
        if dk in seen:
            continue
        seen.add(dk)
        pairs.append(
            {
                "prompt": clean_p,
                "chosen": clean_c,
                "rejected": clean_r,
                "metadata": {
                    "source": "trajectory_reward_distillation",
                    "domain": best[3],
                    "chosen_reward": best[1],
                    "rejected_reward": weakest[1],
                    "margin": round(best[1] - weakest[1], 4),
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
