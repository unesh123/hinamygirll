from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

logger = logging.getLogger("hinaa.cognitive.reasoning")

ReasoningEffort = Literal["low", "medium", "high"]


@dataclass
class ThoughtBlock:
    correlation_id: str
    budget: int
    content: str = ""
    is_complete: bool = False
    duration_ms: float = 0.0
    tokens_used: int = 0
    sections: List[Dict[str, str]] = field(default_factory=list)


class ThinkingBudgetManager:
    """Manages reasoning depth, token budgets, and thought streaming for deep reasoning models."""

    EFFORT_BUDGETS: Dict[ReasoningEffort, int] = {
        "low": 1024,
        "medium": 4096,
        "high": 16384,
    }

    TIER_BUDGETS: Dict[str, int] = {
        "fast": 512,
        "balanced": 2048,
        "deep": 16384,
    }

    def __init__(self, default_budget: int = 2048, max_budget: int = 64000) -> None:
        self.default_budget = default_budget
        self.max_budget = max_budget

    def resolve_budget(
        self,
        requested_budget: Optional[int] = None,
        effort: Optional[ReasoningEffort] = None,
        tier: Optional[str] = None,
    ) -> int:
        """Deterministically resolve thinking token budget with boundary enforcement."""
        if requested_budget is not None:
            return max(0, min(requested_budget, self.max_budget))

        if effort and effort in self.EFFORT_BUDGETS:
            resolved = self.EFFORT_BUDGETS[effort]
            return min(resolved, self.max_budget)

        if tier and tier in self.TIER_BUDGETS:
            resolved = self.TIER_BUDGETS[tier]
            return min(resolved, self.max_budget)

        return min(self.default_budget, self.max_budget)

    @staticmethod
    def create_thought_start_payload(budget: int, correlation_id: str) -> Dict[str, Any]:
        return {
            "type": "thought.start",
            "budget": budget,
            "correlationId": correlation_id,
        }

    @staticmethod
    def create_thought_delta_payload(
        delta: str,
        correlation_id: str,
        section: str = "general",
    ) -> Dict[str, Any]:
        return {
            "type": "thought.delta",
            "delta": delta,
            "section": section,
            "correlationId": correlation_id,
        }

    @staticmethod
    def create_thought_end_payload(
        total_tokens: int,
        duration_ms: float,
        correlation_id: str,
    ) -> Dict[str, Any]:
        return {
            "type": "thought.end",
            "totalTokens": total_tokens,
            "durationMs": duration_ms,
            "correlationId": correlation_id,
        }


# Singleton manager
_GLOBAL_THINKING_MANAGER: Optional[ThinkingBudgetManager] = None


def get_thinking_manager() -> ThinkingBudgetManager:
    global _GLOBAL_THINKING_MANAGER
    if _GLOBAL_THINKING_MANAGER is None:
        _GLOBAL_THINKING_MANAGER = ThinkingBudgetManager()
    return _GLOBAL_THINKING_MANAGER
