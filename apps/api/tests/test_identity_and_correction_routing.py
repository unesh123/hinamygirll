"""Regression tests reproducing HINA self-identity, capability-inquiry, and correction routing bugs."""
from __future__ import annotations

import json

import pytest

from hinaa_api.config import Settings
from hinaa_api.dialogue_state import ConversationTurnState, DialogueStateService
from hinaa_api.intent_router import ROUTE_CHAT, route_intent
from hinaa_api.models import TurnRequest
from hinaa_api.services import ConversationService
from hinaa_api.tools.intent_gate import sanction_tools
from hinaa_intent_gate import Intent, decide


def _test_settings() -> Settings:
    return Settings(
        _env_file=None,
        HINAA_PROVIDER_MODE="mock",
        HINAA_DATABASE_URL="sqlite+pysqlite:///:memory:",
        HINAA_AUTH_MODE="dev",
        HINAA_PERSISTENCE_ENABLED=False,
    )


@pytest.mark.parametrize(
    "utterance",
    [
        "What are their current capacities, Hina?",
        "No, I mean features",
        "No, no, no, no. Your actual features",
        "What kind can you create?",
        "What types of videos can you make?",
        "Can you create pdfs?",
        "CAN YOU CREATE TYPOGRAPHY BASED EDITS ?",
    ],
)
def test_self_capability_and_correction_turns_never_search_or_run_tools(utterance: str) -> None:
    svc = ConversationService(_test_settings())
    assert svc._should_pre_search(utterance) is False
    assert decide(utterance).intent is Intent.CHAT
    assert route_intent(utterance).route == ROUTE_CHAT
    sanction = sanction_tools(utterance)
    assert sanction.allowed == set()


def test_user_correction_clears_poisoned_teacher_search_state() -> None:
    state = ConversationTurnState(
        conversation_id="conv-repro-1",
        active_topic="Hina K. English Language Teacher",
        tool_result_sets=[
            {
                "tool": "web_search",
                "query": "Hina capacities teachers",
                "items": [{"title": "Hina Kafeel - Vice Principal", "snippet": "18 years experience"}],
            }
        ],
    )

    DialogueStateService.update_topic_from_request(state, "What are their current capacities, Hina?")
    assert state.tool_result_sets == []
    assert state.active_topic is None
    assert state.active_intent == "self_capability_inquiry"

    # Simulate polluted state again and check "No, I mean features" & "No, no, no, no. Your actual features"
    state.tool_result_sets = [{"tool": "web_search", "query": "Hina teachers", "items": [{"title": "X"}]}]
    state.active_topic = "Hina teachers"
    DialogueStateService.update_topic_from_request(state, "No, I mean features")
    assert state.tool_result_sets == []
    assert state.active_topic is None

    state.tool_result_sets = [{"tool": "web_search", "query": "features of teachers", "items": [{"title": "Y"}]}]
    DialogueStateService.update_topic_from_request(state, "No, no, no, no. Your actual features")
    assert state.tool_result_sets == []
    assert state.active_topic is None


@pytest.mark.asyncio
async def test_what_kind_can_you_create_never_triggers_agentic_video_render() -> None:
    svc = ConversationService(_test_settings())
    for cap_q in (
        "What kind can you create?",
        "Hey Hina, what features and EditKit video tools do you support?",
        "CAN YOU CREATE TYPOGRAPHY BASED EDITS ?",
        "Can you create typography based edits?",
    ):
        req = TurnRequest(sessionId="cap-repro-1", text=cap_q, providerMode="mock")
        events = [
            json.loads(line)
            async for chunk in svc.stream_turn(req, f"corr-{hash(cap_q) & 0xffff}", user_id="u-cap")
            for line in chunk.decode("utf-8").splitlines()
            if line.strip()
        ]
        event_types = [e.get("type") for e in events]
        assert "agent.step.started" not in event_types
        assert "search.started" not in event_types


@pytest.mark.asyncio
async def test_format_agentic_markdown_collapses_diagnostics_and_dual_brain_steering(tmp_path) -> None:
    import asyncio
    from hinaa_api.agent.agentic_runner import AgenticRunResult, AgenticStepRecord
    from hinaa_api.agent.live_agentic_service import (
        AgenticRunStore,
        describe_active_agentic_run,
        format_agentic_markdown,
        launch_background_agentic_job,
        steer_agentic_run,
    )

    res = AgenticRunResult(
        run_id="run-diag-1",
        status="completed",
        summary="Rendered 15s vertical reel cleanly.",
        steps=[AgenticStepRecord(step=1, action="call_tool", tool="editkit_render", status="completed", duration_ms=420)],
        artifacts=[
            {
                "kind": "video",
                "download_url": "/v1/creative/assets/asset-abc/download",
                "output": {"resolution": "1080x1920", "fps": 24, "duration_sec": 15.0, "qc": {"pass": True}},
            },
            {"kind": "diff", "diff": "--- a/x.py\n+++ b/x.py\n+ok"},
        ],
    )
    md = format_agentic_markdown(res)
    assert "### Agentic Runtime" not in md
    assert "**Completed** —" not in md
    assert md.startswith("Rendered 15s vertical reel cleanly.")
    assert "```hina-diagnostics" in md
    assert "QC passed" in md
    assert "/v1/creative/assets/asset-abc/download" in md

    # Dual-brain launch returns immediately and accepts live steering without blocking chat
    store = AgenticRunStore(tmp_path / "runs")
    svc = ConversationService(_test_settings())
    rec = launch_background_agentic_job(
        goal="Build interactive demo",
        router=svc.router,
        settings=svc.settings,
        provider_mode="mock",
        workspace_root=str(tmp_path),
        max_steps=2,
        run_id="run-steer-1",
        store=store,
    )
    assert rec.run_id == "run-steer-1"
    steered = steer_agentic_run("run-steer-1", "Make the CTA warm gold", store=store)
    assert steered is True
    snap = describe_active_agentic_run("run-steer-1", store=store)
    assert "run-steer-1" in snap
    await asyncio.sleep(0.05)


@pytest.mark.asyncio
async def test_edge_tts_retries_and_falls_back_cleanly(monkeypatch) -> None:
    import sys
    from hinaa_api.providers.edge_tts_provider import EdgeNeuralTTSProvider

    attempts = {"n": 0}

    class _FailingComm:
        def __init__(self, *_a, **_kw) -> None:
            attempts["n"] += 1

        async def stream(self):
            raise OSError("[WinError 64] socket dropped")
            yield {}

    monkeypatch.setattr("hinaa_api.providers.edge_tts_provider.edge_tts.Communicate", _FailingComm)
    monkeypatch.setattr("hinaa_api.providers.edge_tts_provider._synthesize_windows_sapi_wav", lambda _t, _c="hinaa": b"RIFF" + b"\x00" * 600)
    prov = EdgeNeuralTTSProvider()
    res = await prov.synthesize("Test narration line")
    assert attempts["n"] == 3
    if sys.platform == "win32":
        assert res.provider == "windows-sapi:fallback"
        assert res.value.startswith(b"RIFF")


@pytest.mark.asyncio
async def test_execution_followups_and_2d_animation_route_to_agentic_loop() -> None:
    """In Goal Mode (`agenticMode=True`) or live One-Brain routing, plain questions stay text while action requests reach the model with tools."""
    svc = ConversationService(_test_settings())
    history_2d = [
        {"role": "user", "content": "Create an even better one, kind of like 2D animated characters, like in music, not that tuk-tuk-tuk black beat."},
        {
            "role": "assistant",
            "content": (
                "What I'm aiming for instead is a 12-second cinematic 2D character sequence: "
                "Dawn city rooftop; two hand-drawn characters face opposite directions; melodic piano, warm strings. "
                "I can't render a new MP4 right now because the media-rendering tool isn't available right now."
            ),
        },
    ]
    # Pure "Why didn't you call..." question must not execute tools in One-Brain mock mode even under Goal Mode
    q_req = TurnRequest(
        sessionId="exec-followup-repro",
        text="Why didn't you call for a tool execution right now when you were giving a reply?",
        providerMode="mock",
        agenticMode=True,
        history=history_2d,
    )
    q_events = [
        json.loads(line)
        async for chunk in svc.stream_turn(q_req, "corr-q-2d", user_id="u-exec")
        for line in chunk.decode("utf-8").splitlines()
        if line.strip()
    ]
    assert "agentic.started" not in [e.get("type") for e in q_events]
    assert "agent.step.started" not in [e.get("type") for e in q_events]

    # Explicit Goal Mode action request executes cleanly via One-Brain runner
    for utterance, hist in (
        ("Create an even better one, kind of like 2D animated characters, like in music, not that tuk-tuk-tuk black beat.", None),
        ("You are still replying instead of executing. Start executing.", history_2d),
    ):
        req = TurnRequest(
            sessionId="exec-followup-repro",
            text=utterance,
            providerMode="mock",
            agenticMode=True,
            history=hist,
        )
        events = [
            json.loads(line)
            async for chunk in svc.stream_turn(req, f"corr-{abs(hash(utterance)) & 0xffff}", user_id="u-exec")
            for line in chunk.decode("utf-8").splitlines()
            if line.strip()
        ]
        event_types = [e.get("type") for e in events]
        assert "agentic.started" in event_types or "agent.step.started" in event_types, (
            f"Expected agentic execution for {utterance!r}, got {event_types}"
        )


def test_format_agentic_markdown_keeps_only_primary_final_video_card() -> None:
    from hinaa_api.agent.agentic_runner import AgenticRunResult, AgenticStepRecord
    from hinaa_api.agent.live_agentic_service import format_agentic_markdown

    res = AgenticRunResult(
        run_id="run-multi-vid-1",
        status="completed",
        summary="Rendered 12s 2D animated music cinematic cleanly.",
        steps=[
            AgenticStepRecord(step=1, action="call_tool", tool="render_code_animation", status="completed", duration_ms=1200),
            AgenticStepRecord(step=2, action="call_tool", tool="render_code_animation", status="completed", duration_ms=2400),
        ],
        artifacts=[
            {
                "kind": "video",
                "stage": "preview_render",
                "asset_id": "asset-preview",
                "download_url": "/v1/creative/assets/asset-preview/download",
                "output": {"resolution": "480x854", "fps": 30, "duration_sec": 12.0},
            },
            {
                "kind": "video",
                "stage": "final_render",
                "asset_id": "asset-final",
                "download_url": "/v1/creative/assets/asset-final/download",
                "output": {"resolution": "1080x1920", "fps": 30, "duration_sec": 12.0, "qc": {"pass": True}},
            },
        ],
    )
    md = format_agentic_markdown(res)
    assert md.count("[Download / Play MP4]") == 1
    assert "/v1/creative/assets/asset-final/download" in md
    assert "Intermediate preview_render: asset-preview" in md


def test_clarifying_question_drops_premature_llm_video_tool() -> None:
    from hinaa_api.models import ToolRequest
    from hinaa_api.prompts.performance import build_plan_from_text

    svc = ConversationService(_test_settings())
    req = TurnRequest(sessionId="clarify-repro", text="Tell me about NMA", providerMode="mock")
    plan = build_plan_from_text(
        text="NMA-based is the only part I need defined — should I use Eren Yeager as the main character?",
        companion_id="hinaa",
        language="en-US",
        depth="conversational",
    )
    plan.toolRequests = [
        ToolRequest(
            toolName="create_motion_video",
            reason="model-proposed",
            parameters={"title": "Test"},
        )
    ]
    svc._gate_tool_intents(req, plan, user_id="u-clarify")
    assert plan.toolRequests == []


@pytest.mark.asyncio
async def test_always_on_goal_mode_handles_typos_greetings_and_direct_builds() -> None:
    svc = ConversationService(_test_settings())

    # Even with agenticMode=True (Always-On Goal Mode), greetings and capability questions stay chat-only
    for chat_msg in (
        "HEY HINA",
        "ARE YOU ABLE TO CRETE WEBSITES ?",
        "SO CAN YOU DUILD HIGHLY ADVANCE SITES LIKE HOW ANTIGRAVITY AND CLAUDE CREATES ?",
        "CAN YOU CREATE TYPOGRAPHY BASED EDITS ?",
    ):
        req = TurnRequest(
            sessionId="goal-guard-test",
            text=chat_msg,
            providerMode="mock",
            agenticMode=True,
        )
        events = [
            json.loads(line)
            async for chunk in svc.stream_turn(req, f"corr-g-{abs(hash(chat_msg)) & 0xffff}", user_id="u-goal")
            for line in chunk.decode("utf-8").splitlines()
            if line.strip()
        ]
        event_types = [e.get("type") for e in events]
        assert "agentic.started" not in event_types, f"Unexpected tool run for {chat_msg!r}: {event_types}"
        assert "agent.step.started" not in event_types

    # Explicit Goal Mode concrete typo build/edit requests execute without keyword hijacks forcing chat turns
    web_hist = [{"role": "user", "content": "ARE YOU ABLE TO CRETE WEBSITES ?"}]
    for build_msg, hist in (
        ("OKY CRETE A ADVANE TYPE OF CLEN 3D BASED WORKING TYPE LBEF.ORG NEW WEBSITE FULL COMPLETED OKY", None),
        ("edit the whole site hero section and show me the preview", web_hist),
    ):
        req = TurnRequest(
            sessionId="goal-exec-test",
            text=build_msg,
            providerMode="mock",
            agenticMode=True,
            history=hist,
        )
        events = [
            json.loads(line)
            async for chunk in svc.stream_turn(req, f"corr-b-{abs(hash(build_msg)) & 0xffff}", user_id="u-goal")
            for line in chunk.decode("utf-8").splitlines()
            if line.strip()
        ]
        event_types = [e.get("type") for e in events]
        assert "agentic.started" in event_types or "agent.step.started" in event_types, (
            f"Expected agentic execution for {build_msg!r}, got {event_types}"
        )
