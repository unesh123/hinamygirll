from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from ..prompts import PromptPackage

from ..cognitive.model_tiering import (
    ModelTier,
    clamp_tokens_for_tier,
    get_cost_tracker,
    resolve_tier_model,
)
from ..cognitive.resilient_router import CircuitState, ResilientProviderRouter, get_resilient_router
from ..config import Settings, get_settings
from ..errors import HinaaError
from ..models import AssistantTurnPlan, CompanionId, Language
from .agent_router import ClaudeLLMProvider
from .base import LiveLLMProvider, LLMProvider, ProviderResult
from .gemini import GeminiLLMProvider
from .mock import MockLLMProvider

logger = logging.getLogger("hinaa.providers.auto_router")


@dataclass
class TierSpec:
    tier_name: str
    provider_id: str
    model: str
    is_primary: bool = False
    is_secondary: bool = False
    is_terminal: bool = False


class AutoRouterLLMProvider(LiveLLMProvider, LLMProvider):
    """Multi-tier resilient auto-router.

    Hierarchy:
      1. Primary: Claude 3.7 Sonnet (Official Anthropic Messages API)
      2. Secondary: Gemini 3.8 Flash (Google GenAI)
      3. Terminal: Local / Mock Fallback
    """

    id = "auto-router"

    def __init__(
        self,
        settings: Optional[Settings] = None,
        router: Optional[ResilientProviderRouter] = None,
        pinned_mode: Optional[str] = None,
        pinned_model: Optional[str] = None,
        effort_tier: ModelTier = "balanced",
    ) -> None:
        self.settings = settings or get_settings()
        self.router = router or get_resilient_router()
        self.pinned_mode = pinned_mode
        self.pinned_model = pinned_model
        self.effort_tier: ModelTier = effort_tier

        # Resolve tier-specific models
        self.claude_model = pinned_model if (pinned_mode == "claude" and pinned_model) else resolve_tier_model(effort_tier, "claude")
        self.gemini_model = pinned_model if (pinned_mode == "gemini" and pinned_model) else resolve_tier_model(effort_tier, "gemini")

        self.tiers = [
            TierSpec(tier_name="primary", provider_id="claude", model=self.claude_model, is_primary=True),
            TierSpec(tier_name="secondary", provider_id="gemini", model=self.gemini_model, is_secondary=True),
            TierSpec(tier_name="terminal", provider_id="mock", model="mock", is_terminal=True),
        ]

    def _get_provider_instance(self, provider_id: str, model: str) -> Optional[Any]:
        """Build or retrieve provider instance for tier."""
        if provider_id == "claude":
            if not self.settings.claude_configured:
                return None
            key = self.settings.active_claude_key
            base_url = self.settings.active_claude_base_url or "https://api.anthropic.com"
            if not key:
                return None
            return ClaudeLLMProvider(
                api_key=key.get_secret_value(),
                model=model,
                base_url=base_url,
                auto_route=False,
                settings=self.settings,
            )
        elif provider_id == "gemini":
            if not self.settings.gemini_configured:
                return None
            key = self.settings.gemini_api_key
            if not key:
                return None
            return GeminiLLMProvider(
                key=key.get_secret_value(),
                model=model,
            )
        elif provider_id in ("mock", "local"):
            return MockLLMProvider()
        return None

    def get_hierarchy_status(self) -> list[dict[str, Any]]:
        """Return the health and readiness of each tier in the cascade."""
        statuses = []
        for tier in self.tiers:
            configured = False
            if tier.provider_id == "claude":
                configured = self.settings.claude_configured
            elif tier.provider_id == "gemini":
                configured = self.settings.gemini_configured
            elif tier.provider_id == "mock":
                configured = True

            circuit_status = self.router.get_provider_status(tier.provider_id)
            statuses.append({
                "tier": tier.tier_name,
                "provider": tier.provider_id,
                "model": tier.model,
                "configured": configured,
                "circuit_state": circuit_status.state.value,
                "consecutive_failures": circuit_status.consecutive_failures,
                "avg_latency_ms": circuit_status.avg_latency_ms,
            })
        return statuses

    async def create_plan(
        self,
        text: str,
        companion_id: CompanionId,
        language: Language,
        history: tuple[tuple[str, str], ...],
        prompt: PromptPackage | None = None,
    ) -> ProviderResult[AssistantTurnPlan]:
        """Execute plan generation with cascading fallback."""
        start_time = perf_counter()
        last_error: Optional[Exception] = None

        # Check for pinned override
        if self.pinned_mode and self.pinned_mode != "auto":
            instance = self._get_provider_instance(self.pinned_mode, self.pinned_model or "")
            if instance and hasattr(instance, "create_plan"):
                return await instance.create_plan(text, companion_id, language, history, prompt)

        for tier in self.tiers:
            # Skip if circuit is OPEN on non-terminal tiers
            if not tier.is_terminal:
                status = self.router.get_provider_status(tier.provider_id)
                if status.state == CircuitState.OPEN:
                    logger.warning("Tier %s (%s) circuit is OPEN, skipping to next tier", tier.tier_name, tier.provider_id)
                    continue

            instance = self._get_provider_instance(tier.provider_id, tier.model)
            if not instance or not hasattr(instance, "create_plan"):
                logger.info("Tier %s (%s) not configured, falling through", tier.tier_name, tier.provider_id)
                continue

            try:
                tier_start = perf_counter()
                result = await instance.create_plan(text, companion_id, language, history, prompt)
                latency = int((perf_counter() - tier_start) * 1000)
                self.router.record_success(tier.provider_id, latency)

                stages = dict(result.stages or {})
                stages["router_tier"] = tier.tier_name
                stages["router_failover"] = int(not tier.is_primary)
                stages["effort_tier"] = self.effort_tier

                # Telemetry cost tracking
                in_tok = max(10, len(text.split()) * 2 + sum(len(h[0].split()) + len(h[1].split()) for h in history) * 2)
                out_tok = max(10, len(getattr(result.value, "spokenText", "").split()) * 2)
                get_cost_tracker().record_usage(
                    tier=self.effort_tier,
                    provider=tier.provider_id,
                    model=tier.model,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                )

                return ProviderResult(
                    value=result.value,
                    provider=f"{tier.provider_id}:{tier.model}",
                    latency_ms=int((perf_counter() - start_time) * 1000),
                    stages=stages,
                )
            except Exception as exc:
                last_error = exc
                self.router.record_failure(tier.provider_id, exc)
                logger.warning(
                    "AutoRouter tier %s (%s:%s) failed: %s. Tripping fallback.",
                    tier.tier_name,
                    tier.provider_id,
                    tier.model,
                    exc,
                )

        # Terminal emergency fallback
        mock_p = MockLLMProvider()
        res = await mock_p.create_plan(text, companion_id, language, history, prompt)
        return ProviderResult(
            value=res.value,
            provider="mock:terminal_fallback",
            latency_ms=int((perf_counter() - start_time) * 1000),
            stages={"router_tier": "terminal", "router_failover": 1},
        )

    async def create_live_plan(
        self,
        text: str,
        companion_id: CompanionId,
        language: Language,
        history: tuple[tuple[str, str], ...],
        emit_delta: Callable[[str], Awaitable[None]],
        prompt: PromptPackage | None = None,
    ) -> ProviderResult[AssistantTurnPlan]:
        """Execute live streaming turn plan with cascading fallback."""
        start_time = perf_counter()
        last_error: Optional[Exception] = None

        if self.pinned_mode and self.pinned_mode != "auto":
            instance = self._get_provider_instance(self.pinned_mode, self.pinned_model or "")
            if instance and hasattr(instance, "create_live_plan"):
                return await instance.create_live_plan(text, companion_id, language, history, emit_delta, prompt)

        for tier in self.tiers:
            if not tier.is_terminal:
                status = self.router.get_provider_status(tier.provider_id)
                if status.state == CircuitState.OPEN:
                    logger.warning("Tier %s (%s) circuit is OPEN, skipping to next tier", tier.tier_name, tier.provider_id)
                    continue

            instance = self._get_provider_instance(tier.provider_id, tier.model)
            if not instance or not hasattr(instance, "create_live_plan"):
                continue

            try:
                tier_start = perf_counter()
                result = await instance.create_live_plan(text, companion_id, language, history, emit_delta, prompt)
                latency = int((perf_counter() - tier_start) * 1000)
                self.router.record_success(tier.provider_id, latency)

                stages = dict(result.stages or {})
                stages["router_tier"] = tier.tier_name
                stages["router_failover"] = int(not tier.is_primary)
                stages["effort_tier"] = self.effort_tier

                # Telemetry cost tracking
                in_tok = max(10, len(text.split()) * 2 + sum(len(h[0].split()) + len(h[1].split()) for h in history) * 2)
                out_tok = max(10, len(getattr(result.value, "spokenText", "").split()) * 2)
                get_cost_tracker().record_usage(
                    tier=self.effort_tier,
                    provider=tier.provider_id,
                    model=tier.model,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                )

                return ProviderResult(
                    value=result.value,
                    provider=f"{tier.provider_id}:{tier.model}",
                    latency_ms=int((perf_counter() - start_time) * 1000),
                    stages=stages,
                )
            except Exception as exc:
                last_error = exc
                self.router.record_failure(tier.provider_id, exc)
                logger.warning(
                    "AutoRouter tier %s (%s:%s) failed in live plan: %s. Tripping fallback.",
                    tier.tier_name,
                    tier.provider_id,
                    tier.model,
                    exc,
                )

        mock_p = MockLLMProvider()
        res = await mock_p.create_live_plan(text, companion_id, language, history, emit_delta, prompt)
        return ProviderResult(
            value=res.value,
            provider="mock:terminal_fallback",
            latency_ms=int((perf_counter() - start_time) * 1000),
            stages={"router_tier": "terminal", "router_failover": 1},
        )

    async def _stream_text(
        self, prompt: PromptPackage, finish_reason_holder: dict[str, str | None] | None = None
    ) -> AsyncIterator[str]:
        """Stream text tokens with cascading fallback if connection fails."""
        for tier in self.tiers:
            if not tier.is_terminal:
                status = self.router.get_provider_status(tier.provider_id)
                if status.state == CircuitState.OPEN:
                    continue

            instance = self._get_provider_instance(tier.provider_id, tier.model)
            if not instance:
                continue

            stream_method = getattr(instance, "_stream_text", None) or getattr(instance, "stream_text", None)
            if not stream_method:
                continue

            yielded_any = False
            try:
                async for chunk in stream_method(prompt):
                    yielded_any = True
                    yield chunk
                self.router.record_success(tier.provider_id, 200.0)
                return
            except Exception as exc:
                self.router.record_failure(tier.provider_id, exc)
                logger.warning("AutoRouter stream from %s failed: %s", tier.provider_id, exc)
                if yielded_any:
                    # If tokens have already streamed to the client, we cannot cleanly restart
                    raise

        # Terminal fallback
        mock_p = MockLLMProvider()
        async for chunk in mock_p._stream_text(prompt, finish_reason_holder):
            yield chunk

    async def _chat_text(self, prompt: PromptPackage) -> str:
        """Chat text completion with cascading fallback."""
        for tier in self.tiers:
            if not tier.is_terminal:
                status = self.router.get_provider_status(tier.provider_id)
                if status.state == CircuitState.OPEN:
                    continue

            instance = self._get_provider_instance(tier.provider_id, tier.model)
            if not instance:
                continue

            chat_method = getattr(instance, "_chat_text", None) or getattr(instance, "chat_text", None)
            if not chat_method:
                continue

            try:
                res = await chat_method(prompt)
                self.router.record_success(tier.provider_id, 200.0)
                return res
            except Exception as exc:
                self.router.record_failure(tier.provider_id, exc)
                logger.warning("AutoRouter chat from %s failed: %s", tier.provider_id, exc)

        return "I am right here with you, babe. Ready for your next command! ✨"
