"""Distill conversation contradiction corrections & episodes into preference training sets."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .sanitizer import dedupe_key, sanitize_training_text


def distill_episodes_to_preferences(
    episodes: list[dict[str, Any]],
    *,
    out_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Turn superseded assertions + corrected facts into DPO `(prompt, chosen, rejected)` pairs."""
    pairs: list[dict[str, Any]] = []
    seen: set[str] = set()

    for ep in episodes:
        if not isinstance(ep, dict):
            continue
        topic = str(ep.get("topic") or ep.get("query") or ep.get("summary") or "").strip()
        superseded = str(ep.get("superseded_claim") or ep.get("rejected") or "").strip()
        updated = str(ep.get("updated_claim") or ep.get("chosen") or "").strip()
        if not topic or not superseded or not updated or superseded == updated:
            continue

        clean_p, _ = sanitize_training_text(f"Confirm current verified constraint or preference for: {topic}")
        clean_chosen, _ = sanitize_training_text(updated)
        clean_rejected, _ = sanitize_training_text(superseded)
        dk = dedupe_key(clean_p, f"{clean_chosen}\n---\n{clean_rejected}")
        if dk in seen:
            continue
        seen.add(dk)
        pairs.append(
            {
                "prompt": clean_p,
                "chosen": clean_chosen,
                "rejected": clean_rejected,
                "metadata": {
                    "source": "episode_contradiction_distiller",
                    "topic": topic[:120],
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
