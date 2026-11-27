"""Sanitized SFT (ChatML messages), DPO pairs, and GRPO group dataset exporters."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .grade import grade_trajectory_detailed
from .sanitizer import dedupe_key, sanitize_training_text

DEFAULT_TRAINING_SYSTEM_PROMPT = (
    "You are HINA, a deterministic autonomous software, research, and local motion-studio assistant. "
    "Cite only verified file paths, schema outputs, test counts, and measured media receipts."
)


class DatasetExportManifest(BaseModel):
    """Factual manifest returned for any exported offline JSONL dataset."""

    model_config = ConfigDict(extra="forbid")

    format: Literal["sft_chatml", "dpo_pairs", "grpo_groups"]
    out_path: str
    exported_count: int = Field(ge=0)
    redacted_count: int = Field(ge=0)
    deduped_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)
    mean_reward: float = Field(0.0, ge=0.0, le=1.0)
    dataset_sha256: str
    created_at: str


def _write_jsonl_hashed(path: Path, rows: list[dict[str, Any]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r, ensure_ascii=False) for r in rows]
    body = ("\n".join(lines) + "\n") if lines else ""
    encoded = body.encode("utf-8")
    path.write_bytes(encoded)
    return hashlib.sha256(encoded).hexdigest()


def export_sft_jsonl(
    traces: list[dict[str, Any]],
    out_path: str | Path,
    *,
    system_prompt: str = DEFAULT_TRAINING_SYSTEM_PROMPT,
    min_reward: float = 0.75,
    scrub_emails: bool = False,
    scrub_phones: bool = False,
) -> DatasetExportManifest:
    """Export sanitized, deduplicated, high-reward ChatML SFT JSONL examples."""
    rows: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()
    redactions = 0
    deduped = 0
    skipped = 0
    rewards: list[float] = []

    for raw in traces:
        reward = grade_trajectory_detailed(raw)
        resp_raw = str(raw.get("summary") or raw.get("response") or "").strip()
        if not reward.goal or not resp_raw or reward.final_reward < min_reward:
            skipped += 1
            continue

        clean_prompt, r_p = sanitize_training_text(
            reward.goal, scrub_emails=scrub_emails, scrub_phones=scrub_phones
        )
        clean_resp, r_r = sanitize_training_text(
            resp_raw, scrub_emails=scrub_emails, scrub_phones=scrub_phones
        )
        redactions += r_p + r_r

        dk = dedupe_key(clean_prompt, clean_resp)
        if dk in seen_hashes:
            deduped += 1
            continue
        seen_hashes.add(dk)

        rows.append(
            {
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": clean_prompt},
                    {"role": "assistant", "content": clean_resp},
                ],
                "metadata": {
                    "reward": reward.final_reward,
                    "domain": reward.domain,
                    "verified": reward.verified,
                    "steps_count": reward.steps_count,
                    "dedupe_sha256": dk,
                },
            }
        )
        rewards.append(reward.final_reward)

    dest = Path(out_path)
    digest = _write_jsonl_hashed(dest, rows)
    return DatasetExportManifest(
        format="sft_chatml",
        out_path=str(dest),
        exported_count=len(rows),
        redacted_count=redactions,
        deduped_count=deduped,
        skipped_count=skipped,
        mean_reward=round(sum(rewards) / len(rewards), 4) if rewards else 0.0,
        dataset_sha256=digest,
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def export_sanitized_dpo_jsonl(
    traces: list[dict[str, Any]],
    out_path: str | Path,
    *,
    min_score_gap: float = 0.2,
    scrub_emails: bool = False,
    scrub_phones: bool = False,
) -> DatasetExportManifest:
    """Export sanitized, deduplicated DPO chosen/rejected preference pairs using DetailedReward."""
    by_goal: dict[str, list[tuple[float, str, dict[str, Any]]]] = {}
    redactions = 0
    deduped = 0
    skipped = 0

    for raw in traces:
        reward = grade_trajectory_detailed(raw)
        resp_raw = str(raw.get("summary") or raw.get("response") or "").strip()
        if not reward.goal or not resp_raw:
            skipped += 1
            continue
        clean_p, rp = sanitize_training_text(reward.goal, scrub_emails=scrub_emails, scrub_phones=scrub_phones)
        clean_r, rr = sanitize_training_text(resp_raw, scrub_emails=scrub_emails, scrub_phones=scrub_phones)
        redactions += rp + rr
        by_goal.setdefault(clean_p, []).append((reward.final_reward, clean_r, reward.model_dump()))

    rows: list[dict[str, Any]] = []
    seen_pairs: set[str] = set()
    rewards: list[float] = []
    for prompt, candidates in by_goal.items():
        if len(candidates) < 2:
            skipped += 1
            continue
        candidates.sort(key=lambda c: c[0], reverse=True)
        best_score, chosen, best_meta = candidates[0]
        worst_score, rejected, worst_meta = candidates[-1]
        if best_score - worst_score < min_score_gap or chosen == rejected:
            skipped += 1
            continue
        dk = dedupe_key(prompt, f"{chosen}\n---\n{rejected}")
        if dk in seen_pairs:
            deduped += 1
            continue
        seen_pairs.add(dk)
        rows.append(
            {
                "prompt": prompt,
                "chosen": chosen,
                "rejected": rejected,
                "score_delta": round(best_score - worst_score, 4),
                "metadata": {
                    "chosen_reward": best_score,
                    "rejected_reward": worst_score,
                    "domain": best_meta["domain"],
                    "dedupe_sha256": dk,
                },
            }
        )
        rewards.append(best_score)

    dest = Path(out_path)
    digest = _write_jsonl_hashed(dest, rows)
    return DatasetExportManifest(
        format="dpo_pairs",
        out_path=str(dest),
        exported_count=len(rows),
        redacted_count=redactions,
        deduped_count=deduped,
        skipped_count=skipped,
        mean_reward=round(sum(rewards) / len(rewards), 4) if rewards else 0.0,
        dataset_sha256=digest,
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def export_grpo_groups_jsonl(
    traces: list[dict[str, Any]],
    out_path: str | Path,
    *,
    min_group_size: int = 2,
    min_spread: float = 0.1,
    scrub_emails: bool = False,
    scrub_phones: bool = False,
) -> DatasetExportManifest:
    """Group multiple completions per prompt with normalized reward arrays for GRPO."""
    groups: dict[str, list[tuple[float, str, str]]] = {}
    redactions = 0
    deduped = 0
    skipped = 0

    for raw in traces:
        reward = grade_trajectory_detailed(raw)
        resp_raw = str(raw.get("summary") or raw.get("response") or "").strip()
        if not reward.goal or not resp_raw:
            skipped += 1
            continue
        clean_p, rp = sanitize_training_text(reward.goal, scrub_emails=scrub_emails, scrub_phones=scrub_phones)
        clean_r, rr = sanitize_training_text(resp_raw, scrub_emails=scrub_emails, scrub_phones=scrub_phones)
        redactions += rp + rr
        groups.setdefault(clean_p, []).append((reward.final_reward, clean_r, reward.domain))

    rows: list[dict[str, Any]] = []
    all_top_rewards: list[float] = []
    for prompt, items in groups.items():
        # Deduplicate exact identical completions within the same group
        seen_resp: set[str] = set()
        uniq: list[tuple[float, str, str]] = []
        for score, resp, dom in items:
            key = dedupe_key(prompt, resp)
            if key in seen_resp:
                deduped += 1
                continue
            seen_resp.add(key)
            uniq.append((score, resp, dom))
        if len(uniq) < min_group_size:
            skipped += 1
            continue
        uniq.sort(key=lambda x: x[0], reverse=True)
        spread = uniq[0][0] - uniq[-1][0]
        if spread < min_spread:
            skipped += 1
            continue
        rows.append(
            {
                "prompt": prompt,
                "completions": [u[1] for u in uniq],
                "rewards": [u[0] for u in uniq],
                "domain": uniq[0][2],
                "spread": round(spread, 4),
            }
        )
        all_top_rewards.append(uniq[0][0])

    dest = Path(out_path)
    digest = _write_jsonl_hashed(dest, rows)
    return DatasetExportManifest(
        format="grpo_groups",
        out_path=str(dest),
        exported_count=len(rows),
        redacted_count=redactions,
        deduped_count=deduped,
        skipped_count=skipped,
        mean_reward=round(sum(all_top_rewards) / len(all_top_rewards), 4) if all_top_rewards else 0.0,
        dataset_sha256=digest,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
