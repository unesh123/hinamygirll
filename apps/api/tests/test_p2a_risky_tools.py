"""Default-off inventory and pinned instance-owner execution policy."""

from types import SimpleNamespace

import pytest

from hinaa_api.config import Settings
from hinaa_api.tools.access import RISKY_TOOLS, enabled
from hinaa_api.tools.policy import decide, reset_run_owner, set_run_owner
from hinaa_api.tools.registry import ToolDefinition, ToolRegistry


@pytest.mark.parametrize("name", sorted(RISKY_TOOLS))
def test_risky_tools_are_disabled_even_with_confirmation_like_owner_context(name):
    settings = Settings(_env_file=None)
    token = set_run_owner("owner")
    try:
        result = decide(name, settings, "127.0.0.1")
        assert not result.permitted and result.code == "TOOL_DISABLED"
    finally:
        reset_run_owner(token)


def test_opt_in_requires_flag_and_nonempty_pinned_owner():
    assert not enabled(
        "crypto_wallet", SimpleNamespace(risky_tools_enabled=True, risky_tool_owner_id="")
    )
    settings = Settings(
        _env_file=None, HINAA_ENABLE_RISKY_TOOLS=True, HINAA_RISKY_TOOL_OWNER_ID="owner"
    )
    assert not decide("uncensored_mode", settings, "127.0.0.1", owner_id="stranger").permitted
    assert decide("uncensored_mode", settings, "127.0.0.1", owner_id="owner").permitted


def test_default_tool_catalog_excludes_disabled_definitions():
    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="crypto_wallet",
            display_name="Audit fixture",
            description="Never executed",
            parameters={},
            required_parameters=[],
        ),
        lambda _: pytest.fail("handler must not execute"),
    )
    settings = Settings(_env_file=None)
    assert registry.get_all_tools(settings=settings) == []
    assert registry.get_tool("crypto_wallet", settings=settings) is None
    assert registry.get_tool("crypto_wallet", settings=settings, include_disabled=True) is not None
    assert len(registry.get_all_tools(settings=settings, include_disabled=True)) == 1


def test_http_confirmed_flag_cannot_bypass_default_disable(client, monkeypatch):
    from hinaa_api.tools.registry import registry

    definition = ToolDefinition(
        name="full_pc_control",
        display_name="Guarded fixture",
        description="Not executed",
        parameters={},
        required_parameters=[],
    )
    prior = registry._tools.get(definition.name), registry._handlers.get(definition.name)
    registry.register(definition, lambda _: pytest.fail("disabled handler ran"))
    try:
        response = client.post(
            "/v1/tools/execute",
            json={
                "toolName": definition.name,
                "parameters": {},
                "confirmed": True,
                "approvalSource": "user",
            },
        )
        assert response.status_code == 403
        assert response.json()["code"] == "TOOL_DISABLED"
    finally:
        registry.unregister(definition.name)
        if prior[0] is not None:
            registry.register(prior[0], prior[1])
