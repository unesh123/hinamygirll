"""Real provider serialization must carry actual agent observations."""

import asyncio
from types import SimpleNamespace

from hinaa_api.agent.chat_planner import ChatPlanner
from hinaa_api.config import Settings
from hinaa_api.models import TurnRequest
from hinaa_api.prompts import build_plan_from_text
from hinaa_api.providers.base import ProviderResult
from hinaa_api.providers.openai_llm import _messages


def test_agent_observation_reaches_raw_user_native_message_path():
    captured = []
    measured = []

    class Provider:
        async def create_plan(self, text, companion, language, history, prompt):
            captured.extend(_messages(prompt))
            return ProviderResult(
                value=build_plan_from_text(
                    text="Done", companion_id=companion, language=language, depth="minimal"
                ),
                provider="controlled-transport",
                latency_ms=0,
            )

    service = SimpleNamespace(
        settings=Settings(_env_file=None, HINAA_PROVIDER_MODE="mock"),
        assert_conversation_access=lambda *args: None,
        validate_model_selection=lambda *args: None,
        _turn_history=lambda *args, **kwargs: (),
        router=SimpleNamespace(llm=lambda *args: Provider()),
        _record_brain_call=lambda brain, **verdict: measured.append((brain, verdict)),
    )
    request = TurnRequest(
        sessionId="feedback",
        text="/agent Read source.txt and write a summary to report.txt",
        providerMode="mock",
    )
    observation = {"tool": "file_read", "result": {"content": "TOOL_RESULT_947: release is Friday"}}
    asyncio.run(ChatPlanner(service).propose(request, "test-owner", [observation]))
    serialized = "\n".join(str(item["content"]) for item in captured)
    assert "TOOL_RESULT_947: release is Friday" in serialized
    assert not any(
        "TOOL_RESULT_947" in str(item["content"]) for item in captured if item["role"] == "system"
    )

    assert measured == [("mock", {"ok": True, "model": ""})]
