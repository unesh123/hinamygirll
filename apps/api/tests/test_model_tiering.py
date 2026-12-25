import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient

from hinaa_api.cognitive.model_tiering import (
    TIER_REGISTRY,
    ModelCostTracker,
    clamp_tokens_for_tier,
    get_cost_tracker,
    resolve_tier_model,
)
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app
from hinaa_api.prompts import neutral_fallback_plan
from hinaa_api.providers.auto_router import AutoRouterLLMProvider
from hinaa_api.providers.base import ProviderResult


def test_tier_registry_completeness():
    """Verify all three canonical tiers exist with realistic budget and pricing specifications."""
    assert "fast" in TIER_REGISTRY
    assert "balanced" in TIER_REGISTRY
    assert "deep" in TIER_REGISTRY

    fast = TIER_REGISTRY["fast"]
    assert fast.max_output_tokens <= 4096
    assert fast.target_latency_ms < 1500
    assert fast.input_cost_per_million > 0

    balanced = TIER_REGISTRY["balanced"]
    assert balanced.max_output_tokens == 8192
    assert "sonnet" in balanced.claude_model.lower()

    deep = TIER_REGISTRY["deep"]
    assert deep.max_output_tokens >= 16384
    assert "opus" in deep.claude_model.lower()
    assert deep.supports_extended_reasoning is True


def test_tier_model_resolution():
    """Verify tier resolves to appropriate models for Claude and Gemini."""
    assert "haiku" in resolve_tier_model("fast", "claude").lower()
    assert "flash" in resolve_tier_model("fast", "gemini").lower()

    assert "sonnet" in resolve_tier_model("balanced", "claude").lower()
    assert "flash" in resolve_tier_model("balanced", "gemini").lower()

    assert "opus" in resolve_tier_model("deep", "claude").lower()
    assert "pro" in resolve_tier_model("deep", "gemini").lower()


def test_token_budget_clamping():
    """Verify token budget clamping enforces strict upper bounds per tier."""
    # Fast tier clamps to 2,048
    assert clamp_tokens_for_tier("fast", 10_000) == 2048
    assert clamp_tokens_for_tier("fast", 500) == 500
    assert clamp_tokens_for_tier("fast", None) == 2048

    # Balanced tier clamps to 8,192
    assert clamp_tokens_for_tier("balanced", 50_000) == 8192
    assert clamp_tokens_for_tier("balanced", 4000) == 4000

    # Deep tier clamps to 32,768
    assert clamp_tokens_for_tier("deep", 100_000) == 32768


def test_tier_cost_calculation():
    """Verify math for dollar pricing per million tokens."""
    fast = TIER_REGISTRY["fast"]
    # 100,000 input tokens at $0.80/M = $0.08
    # 5,000 output tokens at $4.00/M = $0.02
    cost = fast.calculate_cost(input_tokens=100_000, output_tokens=5_000)
    assert round(cost, 4) == 0.1000

    deep = TIER_REGISTRY["deep"]
    # 100,000 input at $15/M = $1.50
    # 10,000 output at $75/M = $0.75
    deep_cost = deep.calculate_cost(input_tokens=100_000, output_tokens=10_000)
    assert round(deep_cost, 4) == 2.2500


def test_cost_tracker_lifecycle_and_budget():
    """Verify cost tracker records usage, updates aggregates, and signals budget overruns."""
    tracker = ModelCostTracker(session_budget_usd=1.00)
    assert tracker.is_budget_exceeded() is False
    assert tracker.check_budget_allowance(0.50) is True

    # Record first call
    r1 = tracker.record_usage(
        tier="fast",
        provider="claude",
        model="claude-haiku-4-5-20251001",
        input_tokens=100_000,
        output_tokens=5_000,
    )
    assert r1.cost_usd == 0.10
    summary = tracker.get_summary()
    assert summary["total_input_tokens"] == 100_000
    assert summary["total_output_tokens"] == 5_000
    assert summary["total_cost_usd"] == 0.10
    assert summary["remaining_budget_usd"] == 0.90
    assert summary["is_budget_exceeded"] is False

    # Record large call that exceeds budget
    r2 = tracker.record_usage(
        tier="deep",
        provider="claude",
        model="claude-opus-4-6",
        input_tokens=50_000,
        output_tokens=10_000,
        explicit_cost_usd=1.20,
    )
    assert tracker.is_budget_exceeded() is True
    summary2 = tracker.get_summary()
    assert summary2["total_cost_usd"] == 1.30
    assert summary2["remaining_budget_usd"] == 0.0

    # Increase budget
    tracker.set_budget(5.00)
    assert tracker.is_budget_exceeded() is False
    assert tracker.get_summary()["remaining_budget_usd"] == 3.70

    # Reset
    tracker.reset()
    assert tracker.get_summary()["total_cost_usd"] == 0.0
    assert tracker.get_summary()["total_tokens"] == 0


@pytest.mark.asyncio
async def test_router_integration_with_effort_tier():
    """Verify AutoRouter adapts model selection and records usage based on effort_tier."""
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=".",
    )
    # Deep effort tier stays strictly on the primary Claude model (no silent Flash fallback)
    router_deep = AutoRouterLLMProvider(settings=settings, effort_tier="deep")
    assert len(router_deep.tiers) == 1
    assert router_deep.tiers[0].model == "claude-opus-4-6"

    # Fast effort tier also stays strictly single-tier without silently adding Flash/Lite
    router_fast = AutoRouterLLMProvider(settings=settings, effort_tier="fast")
    assert len(router_fast.tiers) == 1
    assert "flash" not in router_fast.tiers[0].model.lower()


def test_tier_and_cost_endpoints():
    """Verify REST API endpoints for tier listings and cost management."""
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=".",
    )
    app = create_app(settings)
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    # 1. GET /v1/tiers
    r_tiers = client.get("/v1/tiers", headers=headers)
    assert r_tiers.status_code == 200
    tiers_data = r_tiers.json()["tiers"]
    tier_names = [t["tier"] for t in tiers_data]
    assert "fast" in tier_names
    assert "balanced" in tier_names
    assert "deep" in tier_names

    # 2. GET /v1/tiers/cost/summary
    r_sum = client.get("/v1/tiers/cost/summary", headers=headers)
    assert r_sum.status_code == 200
    sum_data = r_sum.json()
    assert "total_cost_usd" in sum_data
    assert "by_tier" in sum_data

    # 3. POST /v1/tiers/cost/budget
    r_budget = client.post("/v1/tiers/cost/budget", json={"budget_usd": 12.50}, headers=headers)
    assert r_budget.status_code == 200
    assert r_budget.json()["session_budget_usd"] == 12.50

    # 4. POST /v1/tiers/cost/reset
    r_reset = client.post("/v1/tiers/cost/reset", headers=headers)
    assert r_reset.status_code == 200
    assert r_reset.json()["ok"] is True
