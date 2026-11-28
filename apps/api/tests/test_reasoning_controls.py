import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from hinaa_api.cognitive.reasoning import (
    ThinkingBudgetManager,
    get_thinking_manager,
)
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app
from hinaa_api.models import TurnRequest


def test_thinking_budget_manager_resolution():
    """Verify thinking token budget resolution across requested, effort, and tier inputs."""
    mgr = ThinkingBudgetManager(default_budget=2048, max_budget=32000)

    # 1. Explicit requested budget clamped to max_budget
    assert mgr.resolve_budget(requested_budget=5000) == 5000
    assert mgr.resolve_budget(requested_budget=50000) == 32000
    assert mgr.resolve_budget(requested_budget=-10) == 0

    # 2. Effort presets
    assert mgr.resolve_budget(effort="low") == 1024
    assert mgr.resolve_budget(effort="medium") == 4096
    assert mgr.resolve_budget(effort="high") == 16384

    # 3. Tier presets
    assert mgr.resolve_budget(tier="fast") == 512
    assert mgr.resolve_budget(tier="balanced") == 2048
    assert mgr.resolve_budget(tier="deep") == 16384

    # 4. Default fallback
    assert mgr.resolve_budget() == 2048


def test_thought_event_payloads():
    """Verify thought SSE payload shapes adhere to streaming wire contract."""
    start = ThinkingBudgetManager.create_thought_start_payload(budget=4096, correlation_id="turn-123")
    assert start["type"] == "thought.start"
    assert start["budget"] == 4096
    assert start["correlationId"] == "turn-123"

    delta = ThinkingBudgetManager.create_thought_delta_payload(
        delta="Analyzing file...", correlation_id="turn-123", section="analysis"
    )
    assert delta["type"] == "thought.delta"
    assert delta["delta"] == "Analyzing file..."
    assert delta["section"] == "analysis"

    end = ThinkingBudgetManager.create_thought_end_payload(
        total_tokens=256, duration_ms=145.2, correlation_id="turn-123"
    )
    assert end["type"] == "thought.end"
    assert end["totalTokens"] == 256
    assert end["durationMs"] == 145.2


def test_turn_request_thinking_fields():
    """Verify TurnRequest model accepts thinkingBudget and reasoningEffort with boundary validation."""
    # Valid turn request with camelCase and snake_case aliases
    req1 = TurnRequest(
        sessionId="sess_1",
        text="Hello world",
        thinkingBudget=8000,
        reasoningEffort="high",
    )
    assert req1.thinkingBudget == 8000
    assert req1.reasoningEffort == "high"

    req2 = TurnRequest.model_validate({
        "sessionId": "sess_2",
        "text": "Audit code",
        "thinking_budget": 16000,
        "reasoning_effort": "medium",
    })
    assert req2.thinkingBudget == 16000
    assert req2.reasoningEffort == "medium"

    # Out of bounds thinking budget
    with pytest.raises(ValidationError):
        TurnRequest(
            sessionId="sess_3",
            text="Invalid budget",
            thinkingBudget=200000,  # exceeds max 128000
        )


def test_reasoning_config_endpoints():
    """Verify REST API endpoints for reasoning configuration."""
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

    # 1. GET /v1/reasoning/config
    r_get = client.get("/v1/reasoning/config", headers=headers)
    assert r_get.status_code == 200
    data_get = r_get.json()
    assert "default_thinking_budget" in data_get
    assert "max_thinking_budget" in data_get
    assert "effort_budgets" in data_get

    # 2. POST /v1/reasoning/config
    r_post = client.post(
        "/v1/reasoning/config",
        json={"default_thinking_budget": 4096, "max_thinking_budget": 32000},
        headers=headers,
    )
    assert r_post.status_code == 200
    data_post = r_post.json()
    assert data_post["ok"] is True
    assert data_post["default_thinking_budget"] == 4096
    assert data_post["max_thinking_budget"] == 32000

    # 3. Unauthorized request blocked
    r_unauth = client.get("/v1/reasoning/config")
    assert r_unauth.status_code == 401
