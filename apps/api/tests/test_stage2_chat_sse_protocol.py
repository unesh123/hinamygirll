"""Contract tests for Stage 2 SSE event protocol (/api/v1/chat) & reasoning effort."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.errors import HinaaError
from hinaa_api.main import create_app
from hinaa_api.routers.chat_v2_router import Stage2AdapterState, _RunBuffer, format_sse_frame


def _test_settings(**overrides: Any) -> Settings:
    base = {
        "ENV": "test",
        "PROVIDER_MODE": "openai-responses",
        "PRIMARY_PROVIDER": "openai-responses",
        "PRIMARY_MODEL": "gpt-6.2-sol",
        "OPENAI_API_KEY": "sk-test-openai-key",
        "REASONING_EFFORT": "high",
        "HINAA_DATABASE_URL": "sqlite+pysqlite:///:memory:",
        "HINAA_PERSISTENCE_ENABLED": True,
        "HINAA_AUTH_MODE": "dev",
        "HINAA_ALLOW_TUNNEL_DEV_AUTH": True,
        "RATE_LIMIT_ENABLED": False,
    }
    base.update(overrides)
    return Settings(**base, _env_file=None)


def _parse_sse_frames(raw_text: str) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    for block in raw_text.split("\n\n"):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        frame: dict[str, Any] = {}
        for ln in lines:
            if ln.startswith("id: "):
                frame["id"] = ln[4:].strip()
            elif ln.startswith("event: "):
                frame["event"] = ln[7:].strip()
            elif ln.startswith("data: "):
                frame["data"] = json.loads(ln[6:])
        if frame:
            frames.append(frame)
    return frames


def test_stage2_adapter_covers_all_protocol_event_types() -> None:
    adapter = Stage2AdapterState(
        run_id="run-contract-1",
        requested_model="gpt-6.2-sol",
        requested_provider="openai-responses",
        reasoning_effort="high",
        title="Katana Typography Edit",
        approved_models={"gpt-6.2-sol"},
    )
    sequence = [
        ("thinking", {}),
        ("run.started", {"providerMode": "openai-responses", "brainModel": "gpt-6.2-sol"}),
        ("planning.started", {}),
        ("agentic.started", {"goal": "Render katana typography edit"}),
        ("agent.step.started", {"step": 1, "maxSteps": 8}),
        ("thought.delta", {"text": "Inspecting beat map before cutting shots.", "source": "provider"}),
        ("thought.done", {"durationMs": 420, "summary": "Beat map inspected"}),
        ("planning.completed", {"step": 1}),
        ("tool.started", {"toolName": "workspace_read_file", "label": "Reading", "target": "README.md"}),
        ("tool.started", {"toolName": "remotion_render_video", "label": "Render Remotion", "target": "1080x1920"}),
        ("tool.progress", {"toolName": "remotion_render_video", "message": "Encoding frame 45/180"}),
        ("render.progress", {"jobId": "job-9", "frame": 90, "totalFrames": 180, "fps": 60, "etaSec": 3.0, "stage": "encoding", "pct": 0.5}),
        ("artifact.ready", {"artifact": {"kind": "diff", "filePath": "src/Scene.tsx", "diff": "+const cut = 1;\n-const cut = 0;"}}),
        ("artifact.ready", {"artifact": {"kind": "video", "tool": "remotion_render_video", "asset_id": "art-mp4", "download_url": "/v1/creative/assets/art-mp4/download", "output": {"width": 1080, "height": 1920, "fps": 60}}}),
        ("artifact.ready", {"artifact": {"kind": "video", "tool": "remotion_render_video", "asset_id": "art-mp4", "download_url": "/v1/creative/assets/art-mp4/download", "output": {"width": 1080, "height": 1920, "fps": 60}}}),
        ("tool.completed", {"toolName": "workspace_read_file", "durationMs": 12, "label": "Reading"}),
        ("tool.completed", {"toolName": "remotion_render_video", "durationMs": 310, "label": "Render Remotion"}),
        ("tool.completed", {"toolName": "workspace_verify_html", "durationMs": 310, "label": "Verify UI", "hasVisualRender": True, "horizontalOverflow": False, "brokenImageCount": 0}),
        ("critique.result", {"round": 1, "score": 9.1, "issues": [{"severity": "minor", "timecode": "00:04", "element": "title", "fix": "tighten kerning"}]}),
        ("repair.round", {"round": 1, "maxRounds": 3, "action": "repair_defects"}),
        ("confirmation.required", {"approvalId": "apr-1", "tool": "workspace_delete_file", "risk": "high", "reason": "Confirm delete"}),
        ("approval.resolved", {"approvalId": "apr-1", "decision": "approved"}),
        ("agent.steered", {"message": "Keep obsidian tint"}),
        ("run.paused", {}),
        ("run.resumed", {}),
        ("text.delta", {"delta": "Rendered 1080x1920 60fps MP4."}),
        ("plan", {"plan": {"resolvedProvider": "openai-responses", "resolvedModel": "gpt-6.2-sol-backup", "fallback": True, "requestedProvider": "openai-responses", "requestedModel": "gpt-6.2-sol", "fallbackReason": "test"}}),
        ("usage", {"inputTokens": 120, "outputTokens": 45, "contextUsedPct": 1.2}),
        ("provider.waiting", {}),
        ("agent.step.completed", {"step": 1, "status": "completed", "durationMs": 950}),
        ("run.completed", {"status": "completed", "summary": "Finished"}),
    ]

    emitted_types: set[str] = set()
    for raw_type, raw_payload in sequence:
        for ev_type, _payload, _step in adapter.adapt(raw_type, raw_payload):
            emitted_types.add(ev_type)

    expected = {
        "run.started",
        "run.status",
        "thinking.delta",
        "thinking.done",
        "plan.set",
        "plan.update",
        "step.started",
        "step.finished",
        "tool.started",
        "tool.output.delta",
        "tool.finished",
        "file.changed",
        "artifact.created",
        "artifact.updated",
        "render.progress",
        "inspect.result",
        "critique.result",
        "repair.round",
        "ledger.claim",
        "approval.required",
        "approval.resolved",
        "run.steered",
        "run.paused",
        "run.resumed",
        "delta",
        "fallback.used",
        "usage",
        "heartbeat",
        "run.completed",
    }
    assert expected.issubset(emitted_types), f"Missing event types: {expected - emitted_types}"
    assert all(it["status"] == "done" for it in adapter.plan_items), f"Plan items left unfinished: {adapter.plan_items}"

    # Verify error / partial / failed / cancelled terminal branches too
    err_adapter = Stage2AdapterState(
        run_id="run-err",
        requested_model="gpt-6.2-sol",
        requested_provider="openai-responses",
        reasoning_effort="medium",
        title="err",
    )
    assert [t for t, _, _ in err_adapter.adapt("error", {"code": "PROVIDER_QUOTA_OR_TIER", "message": "402"})] == ["error"]
    partial_adapter = Stage2AdapterState(
        run_id="run-partial",
        requested_model="gpt-6.2-sol",
        requested_provider="openai-responses",
        reasoning_effort="medium",
        title="partial",
    )
    assert "run.partial" in [t for t, _, _ in partial_adapter.adapt("run.completed", {"status": "blocked", "summary": "max steps"})]
    fail_adapter = Stage2AdapterState(
        run_id="run-fail",
        requested_model="gpt-6.2-sol",
        requested_provider="openai-responses",
        reasoning_effort="medium",
        title="fail",
    )
    assert "run.failed" in [t for t, _, _ in fail_adapter.adapt("run.completed", {"status": "failed", "summary": "boom"})]
    cancel_adapter = Stage2AdapterState(
        run_id="run-cancel",
        requested_model="gpt-6.2-sol",
        requested_provider="openai-responses",
        reasoning_effort="medium",
        title="cancel",
    )
    assert [t for t, _, _ in cancel_adapter.adapt("agent.run.cancelled", {"summary": "stopped"})] == ["run.cancelled"]


def test_chat_v2_sse_endpoint_depth_attachments_and_error_no_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(_test_settings())
    captured_requests: list[Any] = []

    async def fake_stream_turn(self: Any, request: Any, correlation_id: str, *, user_id: str | None = None):
        captured_requests.append(request)
        if "trigger-402" in request.text:
            raise HinaaError(
                "PROVIDER_QUOTA_OR_TIER",
                "OpenAI Responses declined request: quota/billing limit. (no fallback)",
                402,
                False,
            )
        yield self._event("run.started", {"providerMode": request.providerMode, "brainModel": request.brainModel})
        yield self._event("thought.delta", {"text": "Reasoning trace chunk.", "source": "provider"})
        yield self._event("thought.done", {"durationMs": 55, "summary": "Done thinking"})
        yield self._event("text.delta", {"delta": f"effort={request.reasoningEffort}"})
        yield self._event("run.completed", {"status": "completed", "summary": "Done"})

    monkeypatch.setattr("hinaa_api.services.ConversationService.stream_turn", fake_stream_turn)

    with TestClient(app) as client:
        for depth, expected_effort in [("fast", "low"), ("balanced", "medium"), ("deep", "high")]:
            res = client.post(
                "/api/v1/chat",
                json={
                    "message": f"test depth {depth}",
                    "conversationId": "conv-depth",
                    "depth": depth,
                    "attachments": [
                        {
                            "assetId": "ast-audio-1",
                            "name": "test_katana_track.mp3",
                            "kind": "audio",
                            "mime": "audio/mpeg",
                            "url": "/v1/creative/assets/ast-audio-1/download",
                        }
                    ],
                },
            )
            assert res.status_code == 200
            assert "text/event-stream" in res.headers.get("content-type", "")
            frames = _parse_sse_frames(res.text)
            assert any(f["event"] == "run.started" and f["data"]["payload"]["reasoningEffort"] == expected_effort for f in frames)
            assert any(f["event"] == "thinking.delta" and f["data"]["payload"]["kind"] == "summary" for f in frames)
            assert any(f["event"] == "delta" and expected_effort in f["data"]["payload"]["text"] for f in frames)
            assert any(f["event"] == "run.completed" for f in frames)

        assert captured_requests[-1].attachment_ids == ["ast-audio-1"]
        assert captured_requests[-1].attachments[0]["kind"] == "audio"

        # Denylisted model rejected explicitly
        bad_model_res = client.post(
            "/api/v1/chat",
            json={"message": "hello", "model": "gemini-2.5-flash"},
        )
        assert bad_model_res.status_code == 400

        # 402 error must NOT fall back and must emit error + run.failed
        err_res = client.post(
            "/api/v1/chat",
            json={"message": "trigger-402", "conversationId": "conv-402"},
        )
        assert err_res.status_code == 200
        err_frames = _parse_sse_frames(err_res.text)
        err_types = [f["event"] for f in err_frames]
        assert "error" in err_types
        assert "run.failed" in err_types
        assert "fallback.used" not in err_types
        assert "run.completed" not in err_types

        # Storyboard & build/edit unify into ConversationService.stream_turn with agenticMode=True
        sb_res = client.post("/api/v1/cinema/storyboard", json={"message": "storyboard katana"})
        assert sb_res.status_code == 200
        assert captured_requests[-1].agenticMode is True
        be_res = client.post("/api/v1/build/edit", json={"message": "update footer"})
        assert be_res.status_code == 200
        assert captured_requests[-1].agenticMode is True


def test_last_event_id_reconnect_and_controls(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    db_file = tmp_path / "stage2_replay.db"
    app = create_app(_test_settings(HINAA_DATABASE_URL=f"sqlite+pysqlite:///{db_file}"))

    async def slow_stream(self: Any, request: Any, correlation_id: str, *, user_id: str | None = None):
        yield self._event("run.started", {"providerMode": request.providerMode, "brainModel": request.brainModel})
        yield self._event("planning.started", {})
        yield self._event("thought.delta", {"text": "First chunk", "source": "provider"})
        await asyncio.sleep(0.05)
        yield self._event("text.delta", {"delta": "After reconnect chunk"})
        yield self._event("run.completed", {"status": "completed", "summary": "Done"})

    monkeypatch.setattr("hinaa_api.services.ConversationService.stream_turn", slow_stream)

    with TestClient(app) as client:
        res = client.post("/api/v1/chat", json={"message": "test replay", "runId": "run-replay-42"})
        assert res.status_code == 200
        all_frames = _parse_sse_frames(res.text)
        seqs = [int(f["id"]) for f in all_frames]
        assert seqs == list(range(1, len(all_frames) + 1))

        # Reconnect after sequence 3 using Last-Event-ID header -> zero gaps, zero duplicates
        replay_res = client.get(
            "/api/v1/chat/runs/run-replay-42/events",
            headers={"Last-Event-ID": "3"},
        )
        assert replay_res.status_code == 200
        replayed = _parse_sse_frames(replay_res.text)
        replay_seqs = [int(f["id"]) for f in replayed]
        assert replay_seqs == list(range(4, len(all_frames) + 1))

        # Verify steer / pause / resume / cancel endpoints work cleanly on buffer
        from hinaa_api.routers.chat_v2_router import _allocate_run_buffer

        buf = _allocate_run_buffer("run-ctl-1")
        buf.publish("run.started", {"model": "gpt-6.2-sol", "reasoningEffort": "medium", "title": "ctl"})
        assert client.post("/api/v1/chat/runs/run-ctl-1/pause").json()["paused"] is True
        assert client.post("/api/v1/chat/runs/run-ctl-1/resume").json()["paused"] is False
        assert client.post("/api/v1/chat/runs/run-ctl-1/steer", json={"message": "faster pacing"}).json()["ok"] is True
        assert client.post("/api/v1/chat/runs/run-ctl-1/cancel").json()["ok"] is True
        ctl_types = [e["type"] for e in buf.events]
        assert {"run.started", "run.paused", "run.resumed", "run.steered", "run.cancelled"}.issubset(set(ctl_types))

        # DELETE /api/v1/conversations/{id} (404 when absent, 200 when persisted)
        missing_del = client.delete(
            "/api/v1/conversations/conv-missing-ok",
            headers={"X-HINAA-Dev-User": "test-local-user"},
        )
        assert missing_del.status_code == 404

    # Real MemoryService GET / PATCH / DELETE CRUD roundtrip (staying within Stage 1A primary lockdown)
    monkeypatch.undo()
    from hinaa_api.persistence.db import init_db
    from hinaa_api.persistence.memory_service import MemoryService

    crud_db = tmp_path / "stage2_crud.db"
    crud_settings = _test_settings(HINAA_DATABASE_URL=f"sqlite+pysqlite:///{crud_db}")
    crud_app = create_app(crud_settings)
    with TestClient(crud_app) as crud_client:
        sf = init_db(crud_settings)
        ms = MemoryService(sf)
        ms.append_turn("test-local-user", "hinaa", "conv-crud-1", "hi", "hello", "en-US")
        listed = crud_client.get("/api/v1/conversations", headers={"X-HINAA-Dev-User": "test-local-user"})
        assert listed.status_code == 200
        assert any(c["id"] == "conv-crud-1" for c in listed.json())
        patched = crud_client.patch(
            "/api/v1/conversations/conv-crud-1",
            headers={"X-HINAA-Dev-User": "test-local-user"},
            json={"title": "Renamed Session"},
        )
        assert patched.status_code == 200
        assert patched.json()["title"] == "Renamed Session"
        del_ok = crud_client.delete("/api/v1/conversations/conv-crud-1", headers={"X-HINAA-Dev-User": "test-local-user"})
        assert del_ok.status_code == 200
        assert del_ok.json()["cleared"] is True
        listed_after = crud_client.get("/api/v1/conversations", headers={"X-HINAA-Dev-User": "test-local-user"})
        assert all(c["id"] != "conv-crud-1" for c in listed_after.json())


def test_format_sse_frame_roundtrip() -> None:
    buf = _RunBuffer(run_id="run-fmt")
    ev = buf.publish("run.status", {"phase": "executing"}, step_id="step-1")
    raw = format_sse_frame(ev).decode("utf-8")
    parsed = _parse_sse_frames(raw)
    assert len(parsed) == 1
    assert parsed[0]["id"] == "1"
    assert parsed[0]["event"] == "run.status"
    assert parsed[0]["data"]["stepId"] == "step-1"
    assert parsed[0]["data"]["payload"] == {"phase": "executing"}
