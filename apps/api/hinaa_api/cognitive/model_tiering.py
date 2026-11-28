from __future__ import annotations

import logging
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

logger = logging.getLogger("hinaa.cognitive.model_tiering")

ModelTier = Literal["fast", "balanced", "deep"]


@dataclass(frozen=True)
class TierDefinition:
    name: ModelTier
    description: str
    claude_model: str
    gemini_model: str
    max_input_tokens: int
    max_output_tokens: int
    target_latency_ms: int
    input_cost_per_million: float  # in USD
    output_cost_per_million: float  # in USD
    supports_extended_reasoning: bool

    def calculate_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Calculate estimated cost in USD for given token usage."""
        input_cost = (input_tokens / 1_000_000.0) * self.input_cost_per_million
        output_cost = (output_tokens / 1_000_000.0) * self.output_cost_per_million
        return round(input_cost + output_cost, 6)


TIER_REGISTRY: Dict[ModelTier, TierDefinition] = {
    "fast": TierDefinition(
        name="fast",
        description="Sub-second reflex responses, quick tool lookups, lightweight summarization",
        claude_model="claude-haiku-4-5-20251001",
        gemini_model="gemini-2.5-flash",
        max_input_tokens=32_000,
        max_output_tokens=2_048,
        target_latency_ms=800,
        input_cost_per_million=0.80,
        output_cost_per_million=4.00,
        supports_extended_reasoning=False,
    ),
    "balanced": TierDefinition(
        name="balanced",
        description="Standard agentic planning, multi-step tool orchestration, code generation",
        claude_model="claude-sonnet-4-6",
        gemini_model="gemini-3.8-flash",
        max_input_tokens=128_000,
        max_output_tokens=8_192,
        target_latency_ms=2_200,
        input_cost_per_million=3.00,
        output_cost_per_million=15.00,
        supports_extended_reasoning=True,
    ),
    "deep": TierDefinition(
        name="deep",
        description="Complex architectural reasoning, deep debugging, massive context analysis",
        claude_model="claude-opus-4-6",
        gemini_model="gemini-2.5-pro",
        max_input_tokens=200_000,
        max_output_tokens=32_768,
        target_latency_ms=12_000,
        input_cost_per_million=15.00,
        output_cost_per_million=75.00,
        supports_extended_reasoning=True,
    ),
}


@dataclass
class CostRecord:
    timestamp: str
    tier: ModelTier
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float


class ModelCostTracker:
    """Thread-safe session token and cost tracker with budget clamp enforcement."""

    def __init__(self, session_budget_usd: float = 5.00) -> None:
        self._lock = threading.Lock()
        self.session_budget_usd = session_budget_usd
        self._records: List[CostRecord] = []
        self._total_input_tokens: int = 0
        self._total_output_tokens: int = 0
        self._total_cost_usd: float = 0.0

    def set_budget(self, limit_usd: float) -> None:
        with self._lock:
            self.session_budget_usd = max(0.01, float(limit_usd))
            logger.info("Updated session cost budget to $%.2f", self.session_budget_usd)

    def is_budget_exceeded(self) -> bool:
        with self._lock:
            return self._total_cost_usd >= self.session_budget_usd

    def check_budget_allowance(self, estimated_cost_usd: float = 0.0) -> bool:
        """Returns True if the estimated spend is within remaining budget."""
        with self._lock:
            return (self._total_cost_usd + estimated_cost_usd) <= self.session_budget_usd

    def record_usage(
        self,
        tier: ModelTier,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        explicit_cost_usd: Optional[float] = None,
    ) -> CostRecord:
        """Record usage and compute cost based on tier pricing."""
        with self._lock:
            tier_def = TIER_REGISTRY.get(tier, TIER_REGISTRY["balanced"])
            if explicit_cost_usd is not None:
                cost = explicit_cost_usd
            else:
                cost = tier_def.calculate_cost(input_tokens, output_tokens)

            record = CostRecord(
                timestamp=datetime.now(timezone.utc).isoformat(),
                tier=tier,
                provider=provider,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
            )

            self._records.append(record)
            self._total_input_tokens += input_tokens
            self._total_output_tokens += output_tokens
            self._total_cost_usd = round(self._total_cost_usd + cost, 6)

            if self._total_cost_usd >= self.session_budget_usd:
                logger.warning(
                    "Session budget limit reached: $%.4f / $%.2f",
                    self._total_cost_usd,
                    self.session_budget_usd,
                )

            return record

    def get_summary(self) -> Dict[str, Any]:
        """Return cumulative usage metrics and breakdown."""
        with self._lock:
            by_tier: Dict[str, Dict[str, Any]] = {
                t: {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "calls": 0}
                for t in TIER_REGISTRY
            }
            by_provider: Dict[str, Dict[str, Any]] = {}

            for r in self._records:
                if r.tier in by_tier:
                    by_tier[r.tier]["input_tokens"] += r.input_tokens
                    by_tier[r.tier]["output_tokens"] += r.output_tokens
                    by_tier[r.tier]["cost_usd"] = round(by_tier[r.tier]["cost_usd"] + r.cost_usd, 6)
                    by_tier[r.tier]["calls"] += 1

                p = r.provider
                if p not in by_provider:
                    by_provider[p] = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "calls": 0}
                by_provider[p]["input_tokens"] += r.input_tokens
                by_provider[p]["output_tokens"] += r.output_tokens
                by_provider[p]["cost_usd"] = round(by_provider[p]["cost_usd"] + r.cost_usd, 6)
                by_provider[p]["calls"] += 1

            remaining_budget = max(0.0, round(self.session_budget_usd - self._total_cost_usd, 4))
            budget_used_percent = min(100.0, round((self._total_cost_usd / max(0.001, self.session_budget_usd)) * 100.0, 2))

            return {
                "total_input_tokens": self._total_input_tokens,
                "total_output_tokens": self._total_output_tokens,
                "total_tokens": self._total_input_tokens + self._total_output_tokens,
                "total_cost_usd": self._total_cost_usd,
                "session_budget_usd": self.session_budget_usd,
                "remaining_budget_usd": remaining_budget,
                "budget_used_percent": budget_used_percent,
                "is_budget_exceeded": self._total_cost_usd >= self.session_budget_usd,
                "total_calls": len(self._records),
                "by_tier": by_tier,
                "by_provider": by_provider,
                "recent_records": [asdict(r) for r in self._records[-20:]],
            }

    def reset(self) -> None:
        """Reset cost metrics for a fresh session."""
        with self._lock:
            self._records.clear()
            self._total_input_tokens = 0
            self._total_output_tokens = 0
            self._total_cost_usd = 0.0
            logger.info("Reset session model cost tracker")


# Global singleton instance
_GLOBAL_COST_TRACKER: Optional[ModelCostTracker] = None
_GLOBAL_TRACKER_LOCK = threading.Lock()


def get_cost_tracker() -> ModelCostTracker:
    global _GLOBAL_COST_TRACKER
    if _GLOBAL_COST_TRACKER is None:
        with _GLOBAL_TRACKER_LOCK:
            if _GLOBAL_COST_TRACKER is None:
                _GLOBAL_COST_TRACKER = ModelCostTracker()
    return _GLOBAL_COST_TRACKER


def resolve_tier_model(tier: ModelTier, provider: str = "claude") -> str:
    """Resolve the specific model ID for a tier given a provider."""
    t_def = TIER_REGISTRY.get(tier, TIER_REGISTRY["balanced"])
    if provider.lower() in ("claude", "anthropic"):
        return t_def.claude_model
    if provider.lower() in ("gemini", "google"):
        return t_def.gemini_model
    return t_def.claude_model


def clamp_tokens_for_tier(tier: ModelTier, requested_tokens: Optional[int] = None) -> int:
    """Clamp output tokens to tier maximum budget."""
    t_def = TIER_REGISTRY.get(tier, TIER_REGISTRY["balanced"])
    if requested_tokens is None or requested_tokens <= 0:
        return t_def.max_output_tokens
    return min(requested_tokens, t_def.max_output_tokens)
