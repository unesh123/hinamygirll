"""Distill verified failure->repair transitions from execution traces into LessonsStore."""
from __future__ import annotations

from typing import Any

from ..memory.lessons import LessonsStore
from .grade import grade_trajectory_detailed
from .sanitizer import sanitize_training_text


def crystallize_lessons_from_traces(
    traces: list[dict[str, Any]],
    *,
    store: LessonsStore | None = None,
) -> dict[str, Any]:
    """Extract recurring failure -> verified fix pairs into `LessonsStore`."""
    target = store or LessonsStore()
    before_ids = {rec.id for rec in target.list_recent(limit=200)}
    created = 0
    reinforced = 0
    topics: list[str] = []

    for raw in traces:
        reward = grade_trajectory_detailed(raw)
        if not reward.verified or reward.failed_steps == 0:
            continue
        fix_summary = str(raw.get("summary") or raw.get("response") or "").strip()
        if not fix_summary:
            continue
        fix_clean, _ = sanitize_training_text(fix_summary)

        for step in raw.get("steps") or []:
            if not isinstance(step, dict) or str(step.get("status") or "").lower() != "failed":
                continue
            err = str(step.get("error") or step.get("observation") or "").strip()
            if not err:
                continue
            err_clean, _ = sanitize_training_text(err)
            tool = str(step.get("tool") or step.get("tool_name") or "workflow")
            topic = f"{reward.domain}:{tool}"
            lid = target.record_lesson(
                topic=topic,
                failure_pattern=err_clean[:300],
                fix_pattern=fix_clean[:400],
                deduplicate=True,
            )
            if lid in before_ids:
                reinforced += 1
            else:
                before_ids.add(lid)
                created += 1
                topics.append(topic)

    return {
        "lessons_created": created,
        "lessons_reinforced": reinforced,
        "topics": sorted(set(topics)),
    }
