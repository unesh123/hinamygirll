"""Tests for OpenAI Responses agentic loop, XKiro disabled-by-default policy,
prompt hygiene, skill stopwords/exclusion, and token bloat gating.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from hinaa_api.agent.contracts import MOTION_CONTRACT
from hinaa_api.agent.live_agentic_service import (
    build_agentic_messages,
    build_agentic_system_prompt,
    build_compact_tool_prompt,
)
from hinaa_api.cognitive.dev_server_supervisor import WebsiteBuilderToolkit
from hinaa_api.config import Settings
from hinaa_api.errors import HinaaError
from hinaa_api.prompts.safety import REALTIME_TOOL_POLICY_LAYER, TOOL_POLICY_LAYER
from hinaa_api.providers.openai_responses import OpenAIResponsesLLMProvider
from hinaa_api.skills.loader import SkillLoader, skill_block_for_turn


def _sse_stream(events: list[dict]) -> httpx.MockTransport:
    lines: list[str] = []
    for ev in events:
        lines.append(f"data: {json.dumps(ev)}\n\n")
    lines.append("data: [DONE]\n\n")
    body = "".join(lines).encode("utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["store"] is False
        assert payload["stream"] is True
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=body,
        )

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_openai_responses_complete_raw_agentic_text_and_tool_call() -> None:
    captured_payloads: list[dict] = []

    def handler_text(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        events = [
            {"type": "response.output_text.delta", "delta": "Photosynthesis converts "},
            {"type": "response.output_text.delta", "delta": "light into chemical energy."},
            {
                "type": "response.completed",
                "response": {"output_text": "Photosynthesis converts light into chemical energy."},
            },
        ]
        raw = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=raw.encode("utf-8"))

    provider = OpenAIResponsesLLMProvider(
        "sk-test-1234",
        "gpt-6.2-sol",
        reasoning_effort="medium",
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler_text)),
    )
    out = await provider.complete_raw_agentic(
        system_prompt="Be concise.",
        user_prompt="explain photosynthesis",
        tool_schemas=[
            {
                "type": "function",
                "function": {
                    "name": "workspace_write_file",
                    "description": "Write file",
                    "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
                },
            }
        ],
        messages=[{"role": "user", "content": "explain how photosynthesis works"}],
    )
    assert out == "Photosynthesis converts light into chemical energy."
    assert captured_payloads[0]["reasoning"] == {"effort": "medium"}
    assert captured_payloads[0]["tools"][0]["name"] == "workspace_write_file"

    def handler_tool(_request: httpx.Request) -> httpx.Response:
        events = [
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "function_call",
                    "call_id": "call_abc1",
                    "name": "workspace_write_file",
                    "arguments": '{"path": "lbef.html", "content": "<h1>LBEF</h1>"}',
                },
            },
            {"type": "response.completed", "response": {"output": []}},
        ]
        raw = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=raw.encode("utf-8"))

    provider_tool = OpenAIResponsesLLMProvider(
        "sk-test-1234",
        "gpt-6.2-sol",
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler_tool)),
    )
    tool_out = await provider_tool.complete_raw_agentic(
        system_prompt="Build website.",
        user_prompt="build lbef.html",
        tool_schemas=[{"type": "function", "function": {"name": "workspace_write_file", "parameters": {"type": "object"}}}],
        messages=[{"role": "user", "content": "build lbef.html"}],
    )
    parsed = json.loads(tool_out)
    assert parsed["action"] == "call_tool"
    assert parsed["tool"] == "workspace_write_file"
    assert parsed["arguments"]["path"] == "lbef.html"


@pytest.mark.asyncio
async def test_openai_responses_complete_raw_agentic_maps_429_quota_exhausted() -> None:
    def handler_429(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={
                "error": {
                    "code": "credit_balance_exhausted",
                    "message": "You have no credits remaining.",
                    "type": "insufficient_quota",
                }
            },
        )

    provider = OpenAIResponsesLLMProvider(
        "sk-test-1234",
        "gpt-6.2-sol",
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler_429)),
    )
    with pytest.raises(HinaaError) as exc_info:
        await provider.complete_raw_agentic(system_prompt="sys", user_prompt="hi")
    assert exc_info.value.code == "PROVIDER_QUOTA_OR_TIER"
    assert exc_info.value.status_code == 402


def test_xkiro_disabled_by_default_and_openai_default_model() -> None:
    s = Settings(_env_file=None, XKIRO_API_KEY="sk-xkiro-test", OPENAI_API_KEY="sk-openai-test")
    assert s.active_openai_model == "gpt-6.2-sol"
    assert s.xkiro_enabled is False
    assert s.xkiro_has_credentials is True
    assert s.xkiro_configured is False

    s_opt_in = Settings(
        _env_file=None,
        XKIRO_API_KEY="sk-xkiro-test",
        HINAA_XKIRO_ENABLED=True,
    )
    assert s_opt_in.xkiro_configured is True


def test_motion_contract_and_repo_memory_gated_off_for_plain_questions(tmp_path: Path) -> None:
    hina_dir = tmp_path / ".hina"
    hina_dir.mkdir(parents=True)
    (hina_dir / "architecture.md").write_text("Repository architecture dump " * 40, encoding="utf-8")

    allowed = {"workspace_write_file", "render_code_animation", "create_motion_video"}
    plain_q = "explain how photosynthesis works"
    msgs = build_agentic_messages(allowed, [{"role": "user", "content": plain_q}], 1, 8, workspace_root=str(tmp_path))
    sys_plain = build_agentic_system_prompt(plain_q, native_tools=True)
    compact_plain = build_compact_tool_prompt(allowed, [{"role": "user", "content": plain_q}], 1, 8, workspace_root=str(tmp_path))

    assert "MOTION COMPOSITION CONTRACT" not in msgs[0]["content"]
    assert "MOTION COMPOSITION CONTRACT" not in compact_plain
    assert "UNIFIED REPOSITORY MEMORY" not in msgs[0]["content"]
    assert "StudioFX" not in sys_plain

    motion_msgs = build_agentic_messages(allowed, [{"role": "user", "content": "Create a reel"}], 1, 8, workspace_root=str(tmp_path))
    assert MOTION_CONTRACT.splitlines()[0] in motion_msgs[0]["content"]


def test_skills_loader_unlocks_code_explain_and_excludes_persona_on_work_turns() -> None:
    loader = SkillLoader()
    names = [s.name for s in loader.select("explain how to write clean python code with devsecops architecture")]
    assert "hina-devsecops-auditor" in names

    assert "hina-core-persona" in [s.name for s in loader.select("explain how to use Hina core persona")]
    work_block = skill_block_for_turn("explain how to use Hina core persona", loader=loader, exclude=("hina-core-persona",))
    assert "hina_voice" not in work_block
    assert "hina-core-persona" not in work_block


def test_safety_prompts_and_scaffold_have_no_website_foundry_template(tmp_path: Path) -> None:
    assert "Website Foundry" not in TOOL_POLICY_LAYER
    assert "Website Foundry" not in REALTIME_TOOL_POLICY_LAYER
    assert "warm, energetic" not in REALTIME_TOOL_POLICY_LAYER
    assert "warm, energetic" not in TOOL_POLICY_LAYER

    toolkit = WebsiteBuilderToolkit(workspace_root=str(tmp_path))
    toolkit.scaffold_project("static-landing", "site", "LBEF Demo")
    html = (tmp_path / "site" / "index.html").read_text(encoding="utf-8")
    assert "Website Foundry" not in html
    assert "cdn.tailwindcss.com" not in html
