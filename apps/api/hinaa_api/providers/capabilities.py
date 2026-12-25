"""Canonical provider capability matrix for HINA OS provider independence.

Reports honest protocol features, live router circuit/latency metrics, and ledger
verdicts without fabricating model identity or leaking credentials.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..brain_ledger import aliases_for, fingerprint_for, newest_verdict, row_for_brain
from ..cognitive.resilient_router import CircuitState, get_resilient_router
from ..config import Settings


@dataclass(frozen=True, slots=True)
class _ProtocolSpec:
    id: str
    protocol: str
    streaming: bool
    function_calling: bool
    structured_json: bool
    parallel_tool_calls: bool
    vision: bool
    audio: bool
    reasoning: bool
    context_limit_tokens: int
    cancellation: bool = True
    token_usage_reported: bool = True
    opt_in_only: bool = False
    cost_tier: str = "custom_gateway"


_PROTOCOL_SPECS: tuple[_ProtocolSpec, ...] = (
    _ProtocolSpec(
        id="real",
        protocol="google-genai",
        streaming=True,
        function_calling=True,
        structured_json=True,
        parallel_tool_calls=True,
        vision=True,
        audio=True,
        reasoning=True,
        context_limit_tokens=1_000_000,
        cost_tier="gemini_api",
    ),
    _ProtocolSpec(
        id="coarena",
        protocol="openai-chat-completions",
        streaming=True,
        function_calling=True,
        structured_json=True,
        parallel_tool_calls=True,
        vision=False,
        audio=False,
        reasoning=True,
        context_limit_tokens=128_000,
    ),
    _ProtocolSpec(
        id="xkiro",
        protocol="openai-chat-completions",
        streaming=True,
        function_calling=True,
        structured_json=True,
        parallel_tool_calls=True,
        vision=True,
        audio=False,
        reasoning=True,
        context_limit_tokens=128_000,
        opt_in_only=True,
    ),
    _ProtocolSpec(
        id="toptools",
        protocol="openai-chat-completions",
        streaming=True,
        function_calling=True,
        structured_json=True,
        parallel_tool_calls=True,
        vision=True,
        audio=False,
        reasoning=True,
        context_limit_tokens=128_000,
    ),
    _ProtocolSpec(
        id="cantrust",
        protocol="openai-chat-completions",
        streaming=True,
        function_calling=False,
        structured_json=True,
        parallel_tool_calls=False,
        vision=False,
        audio=False,
        reasoning=True,
        context_limit_tokens=128_000,
    ),
    _ProtocolSpec(
        id="claude",
        protocol="anthropic-messages",
        streaming=True,
        function_calling=True,
        structured_json=True,
        parallel_tool_calls=True,
        vision=True,
        audio=False,
        reasoning=True,
        context_limit_tokens=200_000,
    ),
    _ProtocolSpec(
        id="custom",
        protocol="openai-chat-completions",
        streaming=True,
        function_calling=True,
        structured_json=True,
        parallel_tool_calls=True,
        vision=False,
        audio=False,
        reasoning=True,
        context_limit_tokens=128_000,
    ),
    _ProtocolSpec(
        id="agent-router",
        protocol="openai-chat-completions",
        streaming=True,
        function_calling=True,
        structured_json=True,
        parallel_tool_calls=True,
        vision=True,
        audio=False,
        reasoning=True,
        context_limit_tokens=128_000,
    ),
    _ProtocolSpec(
        id="openai-responses",
        protocol="openai-responses-v1",
        streaming=True,
        function_calling=False,
        structured_json=False,
        parallel_tool_calls=False,
        vision=False,
        audio=False,
        reasoning=False,
        context_limit_tokens=128_000,
        opt_in_only=True,
        cost_tier="openai_optional",
    ),
    _ProtocolSpec(
        id="local",
        protocol="ollama-openai-or-rule",
        streaming=True,
        function_calling=False,
        structured_json=False,
        parallel_tool_calls=False,
        vision=False,
        audio=False,
        reasoning=False,
        context_limit_tokens=32_000,
        token_usage_reported=False,
        cost_tier="local_free",
    ),
)


def _provider_config_snapshot(settings: Settings, provider_id: str) -> tuple[bool, str | None]:
    mapping: dict[str, tuple[bool, str | None]] = {
        "real": (bool(settings.gemini_configured), settings.gemini_model),
        "coarena": (bool(settings.coarena_configured), settings.active_coarena_model),
        "xkiro": (bool(settings.xkiro_configured), settings.active_xkiro_model),
        "toptools": (bool(settings.toptools_configured), settings.active_toptools_model),
        "cantrust": (bool(settings.cantrust_configured), settings.active_cantrust_model),
        "claude": (bool(settings.claude_configured), settings.active_claude_model),
        "custom": (bool(settings.custom_configured), settings.active_custom_model),
        "agent-router": (
            bool(settings.agent_router_configured),
            settings.active_agent_router_model,
        ),
        "openai-responses": (bool(settings.active_openai_key), settings.active_openai_model),
        "local": (bool(settings.ollama_configured), settings.active_ollama_model),
    }
    return mapping.get(provider_id, (False, None))


def build_provider_capability_matrix(settings: Settings) -> dict[str, Any]:
    """Return a non-secret capability & runtime-health matrix across providers."""
    router = get_resilient_router()
    items: list[dict[str, Any]] = []

    for spec in _PROTOCOL_SPECS:
        is_configured, configured_model = _provider_config_snapshot(settings, spec.id)
        ledger_name = "gemini" if spec.id == "real" else spec.id
        row = row_for_brain(spec.id)
        verdict = None
        if row is not None:
            fp = fingerprint_for(settings, row)
            verdict = newest_verdict(
                aliases_for(row),
                fingerprints={alias: fp for alias in aliases_for(row)},
            )

        status_obj = router.get_provider_status(ledger_name)
        avg_latency = status_obj.avg_latency_ms if status_obj.avg_latency_ms > 0 else None

        items.append(
            {
                "id": spec.id,
                "protocol": spec.protocol,
                "configured": is_configured,
                "configuredModel": configured_model,
                "optInOnly": spec.opt_in_only,
                "costTier": spec.cost_tier,
                "circuitState": status_obj.state.value,
                "ledgerState": (
                    verdict.state
                    if verdict is not None
                    else ("untested" if is_configured else "unavailable")
                ),
                "avgLatencyMs": avg_latency,
                "ledgerAgeSeconds": round(verdict.age_seconds, 1) if verdict is not None else None,
                "capabilities": {
                    "streaming": spec.streaming,
                    "functionCalling": spec.function_calling,
                    "structuredJson": spec.structured_json,
                    "parallelToolCalls": spec.parallel_tool_calls,
                    "vision": spec.vision,
                    "audio": spec.audio,
                    "reasoning": spec.reasoning,
                    "cancellation": spec.cancellation,
                    "tokenUsageReported": spec.token_usage_reported,
                    "errorHandling": "HinaaError",
                    "contextLimitTokens": spec.context_limit_tokens,
                },
            }
        )

    operational_count = sum(
        1
        for item in items
        if item["configured"]
        and item["circuitState"] != CircuitState.OPEN.value
        and item["ledgerState"] != "unavailable"
    )
    return {
        "officialOpenAiRequired": False,
        "operationalCandidateCount": operational_count,
        "providers": items,
    }
