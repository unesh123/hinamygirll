"""Self-Improver — persistent, strategy-weighted lesson tracker for coding, motion, and research workflows."""
from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from ..runtime_paths import project_root

logger = logging.getLogger("hinaa.tools.self_improver")

DEFAULT_STRATEGY_WEIGHTS: dict[str, float] = {
    "motion_v2": 1.0,
    "code_repair": 1.0,
    "foundry_build": 1.0,
    "audio_beat_sync": 1.0,
    "test_verification": 1.0,
    "research_synthesis": 1.0,
}


def resolve_learnings_path(explicit: str | Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    override = (os.environ.get("HINAA_LEARNINGS_PATH") or "").strip()
    if override:
        return Path(override)
    return project_root() / ".hina" / "workspace" / "learnings.json"


class SelfImprover:
    """Tracks strategy success weights across verified tasks without mutating model weights."""

    def __init__(self, learnings_path: str | Path | None = None) -> None:
        self._path = resolve_learnings_path(learnings_path)
        self.data = self._load()

    def _empty(self) -> dict[str, Any]:
        return {
            "strategy_weights": dict(DEFAULT_STRATEGY_WEIGHTS),
            "lessons": [],
            "total_tasks": 0,
            "success_rate": 0.0,
        }

    def _load(self) -> dict[str, Any]:
        if self._path.is_file():
            try:
                loaded = json.loads(self._path.read_text(encoding="utf-8"))
                base = self._empty()
                if isinstance(loaded, dict):
                    base.update(loaded)
                return base
            except Exception:
                return self._empty()
        return self._empty()

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.data, indent=2, default=str)
        fd, tmp = tempfile.mkstemp(prefix=".learnings_", suffix=".tmp", dir=str(self._path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            for attempt in range(6):
                try:
                    os.replace(tmp, self._path)
                    break
                except PermissionError:
                    if attempt == 5:
                        raise
                    time.sleep(0.02 * (attempt + 1))
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def record_outcome(self, strategy: str, success: bool, note: str = "") -> dict[str, Any]:
        """Adjust strategy weight based on verified pass/fail outcome (bounded [0.1, 5.0])."""
        strat = (strategy or "general").strip()[:80] or "general"
        self.data["total_tasks"] = int(self.data.get("total_tasks", 0)) + 1
        weights = dict(self.data.get("strategy_weights") or {})
        cur = float(weights.get(strat, 1.0))
        if success:
            weights[strat] = round(min(5.0, cur * 1.12), 3)
        else:
            weights[strat] = round(max(0.1, cur * 0.88), 3)
        self.data["strategy_weights"] = weights

        lessons = list(self.data.get("lessons") or [])
        lessons.append({"strategy": strat, "success": bool(success), "note": str(note or "")[:300], "time": time.time()})
        self.data["lessons"] = lessons[-100:]

        successes = sum(1 for item in self.data["lessons"] if item.get("success"))
        self.data["success_rate"] = round(successes / len(self.data["lessons"]), 3) if self.data["lessons"] else 0.0
        self._save()
        logger.info(
            "[self_improve] %s -> %s. Weight: %.2f. Success rate: %.1f%%",
            strat,
            "worked" if success else "failed",
            weights[strat],
            self.data["success_rate"] * 100.0,
        )
        return {
            "strategy": strat,
            "success": bool(success),
            "new_weight": weights[strat],
            "success_rate": self.data["success_rate"],
        }

    def best_strategies(self, top_n: int = 3) -> list[dict[str, Any]]:
        sorted_w = sorted((self.data.get("strategy_weights") or {}).items(), key=lambda x: x[1], reverse=True)
        return [{"strategy": k, "weight": v} for k, v in sorted_w[:top_n]]

    def list_lessons(self, limit: int = 20) -> list[dict[str, Any]]:
        return list((self.data.get("lessons") or [])[-max(1, limit) :])

    def summary(self) -> dict[str, Any]:
        return {
            "total_tasks": int(self.data.get("total_tasks", 0)),
            "success_rate": float(self.data.get("success_rate", 0.0)),
            "strategy_weights": dict(self.data.get("strategy_weights") or {}),
            "best_strategies": self.best_strategies(3),
            "recent_lessons": self.list_lessons(5),
        }
