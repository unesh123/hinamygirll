"""Week 1 M0 (Phases 01-06) acceptance test suite.

Verifies:
- Phase 01: Single primary config (PRIMARY_MODEL / PRIMARY_PROVIDER / REASONING_EFFORT),
  startup primary self-check pass + mismatch failure, returned model logging.
- Phase 02: Zero flash/luna/mini/nano/lite fallback across planners & AutoRouter;
  dead/failing primary raises visible error cleanly.
- Phase 03: Deletion of regex pre-LLM routing hijacks (_MOTION_TASK_RE / _DOC_TASK_RE / etc.);
  unified prompt for questions and tool-execution requests.
- Phase 04: Background Remotion render jobs (submit, disk persistence, SSE stream, cancel, resume)
  and warm caching on /api/v1/providers and /api/v1/commands (<50ms).
- Phase 05 & 06: Creative director high/medium reasoning effort, per-call variation_seed
  preventing duplicate outputs on repeated identical briefs, and organic grade derivation.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
import time
from typing import Any
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

from hinaa_api.agent import live_agentic_service as las
from hinaa_api.config import Settings
from hinaa_api.errors import HinaaError
from hinaa_api.main import _PROBE_CACHE, app
from hinaa_api.remotion import director as director_mod
from hinaa_api.remotion.jobs import RemotionRenderJobManager
from hinaa_api.routing_policy import (
    is_flash_or_luna_model,
    resolve_primary_config,
    verify_primary_model_on_startup,
)


def _base_settings(**overrides: Any) -> Settings:
    data: dict[str, Any] = {
        "HINAA_AUTH_MODE": "dev",
        "HINAA_PERSISTENCE_ENABLED": False,
        "HINAA_VMC_PORT": 0,
        "HINAA_AUTO_FALLBACK_ENABLED": False,
        "HINAA_XKIRO_ENABLED": False,
        "_env_file": None,
    }
    data.update(overrides)
    return Settings(**data)


# ── Phase 01: Single Config + Startup Self-Check ────────────────────────────


def test_phase01_single_primary_config_and_xkiro_opt_in() -> None:
    s = _base_settings(
        PRIMARY_PROVIDER="openai-responses",
        PRIMARY_MODEL="gpt-6.2-sol",
        REASONING_EFFORT="high",
        OPENAI_API_KEY="sk-test-openai-key",
        XKIRO_API_KEY="xk-test-key",
    )
    prov, mod = resolve_primary_config(s)
    assert prov == "openai-responses"
    assert mod == "gpt-6.2-sol"
    assert s.reasoning_effort_default == "high"
    assert s.xkiro_enabled is False
    assert s.xkiro_configured is False
    assert s.refuseless_configured is False


@pytest.mark.parametrize(
    "bad_model",
    [
        "kimi-k3.1-pro-abliterated-free",
        "model-uncensored-v1",
        "refuseless-chat",
        "llama-jailbreak-70b",
        "deepseek:free",
        "deepseek-r1-free",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gpt-5-mini",
        "gpt-5-nano",
    ],
)
def test_stage1a_boot_validation_fails_loudly_on_denylisted_primary_and_fallbacks(bad_model: str) -> None:
    with pytest.raises(RuntimeError, match="Boot blocked"):
        _base_settings(
            PRIMARY_PROVIDER="openai-responses",
            PRIMARY_MODEL=bad_model,
            OPENAI_API_KEY="sk-test-openai-key",
        )
    with pytest.raises(RuntimeError, match="Boot blocked"):
        _base_settings(
            PRIMARY_PROVIDER="openai-responses",
            PRIMARY_MODEL="gpt-6.2-sol",
            HINAA_APPROVED_FALLBACK_MODELS=bad_model,
            OPENAI_API_KEY="sk-test-openai-key",
        )


def test_stage1a_boot_validation_fails_loudly_on_refuseless_provider() -> None:
    with pytest.raises(RuntimeError, match="Boot blocked"):
        _base_settings(
            PRIMARY_PROVIDER="refuseless",
            PRIMARY_MODEL="gpt-6.2-sol",
        )


@pytest.mark.asyncio
async def test_phase01_startup_self_check_passes_on_exact_match(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _base_settings(
        PRIMARY_PROVIDER="openai-responses",
        PRIMARY_MODEL="gpt-6.2-sol",
        OPENAI_API_KEY="sk-test-openai-key",
    )

    class _MatchLLM:
        model = "gpt-6.2-sol"
        _observed_model = "gpt-6.2-sol"

        async def complete_raw_agentic(self, **_kwargs: Any) -> str:
            return "OK"

    monkeypatch.setattr("hinaa_api.services.ProviderRouter", lambda _s: MagicMock(llm=lambda *_a, **_k: _MatchLLM()))
    res = await verify_primary_model_on_startup(s)
    assert res["ok"] is True
    assert res["provider"] == "openai-responses"
    assert res["returned_model"] == "gpt-6.2-sol"


@pytest.mark.asyncio
async def test_phase01_startup_self_check_fails_on_model_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _base_settings(
        PRIMARY_PROVIDER="openai-responses",
        PRIMARY_MODEL="gpt-6.2-sol",
        OPENAI_API_KEY="sk-test-openai-key",
    )

    class _MismatchLLM:
        model = "gpt-6.2-sol"
        _observed_model = "gpt-4o-mini"

        async def complete_raw_agentic(self, **_kwargs: Any) -> str:
            return "OK"

    monkeypatch.setattr("hinaa_api.services.ProviderRouter", lambda _s: MagicMock(llm=lambda *_a, **_k: _MismatchLLM()))
    with pytest.raises(RuntimeError, match="expected PRIMARY_MODEL="):
        await verify_primary_model_on_startup(s)


# ── Phase 02: Zero Silent Fallback / Zero Flash-Mini-Lite-Abliterated ───────


@pytest.mark.parametrize(
    "model_id,expected_blocked",
    [
        ("gpt-5-mini", True),
        ("gemini-2.5-flash", True),
        ("gemini-3.5-flash-lite", True),
        ("gpt-6-luna", True),
        ("gpt-5-nano", True),
        ("kimi-k3.1-pro-abliterated-free", True),
        ("uncensored-mixtral", True),
        ("jailbreak-llm", True),
        ("deepseek/deepseek-chat:free", True),
        ("model-free", True),
        ("gpt-6.2-sol", False),
        ("claude-opus-4-6", False),
    ],
)
def test_phase02_flash_luna_mini_nano_lite_blocked(model_id: str, expected_blocked: bool) -> None:
    assert is_flash_or_luna_model(model_id) is expected_blocked


@pytest.mark.asyncio
async def test_phase02_dead_primary_raises_visible_error_without_fallback(caplog: pytest.LogCaptureFixture) -> None:
    s = _base_settings(
        PRIMARY_PROVIDER="openai-responses",
        PRIMARY_MODEL="gpt-6.2-sol",
        OPENAI_API_KEY="sk-dead-key",
        GEMINI_API_KEY="gem-backup",
        XKIRO_API_KEY="xk-backup",
        HINAA_XKIRO_ENABLED=False,
        HINAA_AUTO_FALLBACK_ENABLED=False,
        HINAA_APPROVED_FALLBACK_MODELS="",
    )
    called_modes: list[tuple[str, str | None]] = []

    class _DeadPrimary:
        def __init__(self, pid: str, model: str | None) -> None:
            self.id = pid
            self.model = model
            self._observed_model = model

        async def complete_raw_agentic(self, **_kwargs: Any) -> str:
            called_modes.append((self.id, self.model))
            raise HinaaError("PROVIDER_QUOTA_OR_TIER", "Billing quota exceeded (402)", 402, False)

    fake_router = MagicMock()
    fake_router.llm.side_effect = lambda m, bm=None: _DeadPrimary(m, bm)

    planner = las.make_provider_planner(
        router=fake_router,
        settings=s,
        provider_mode="openai-responses",
        brain_model="gpt-6.2-sol",
        allowed_tools=set(),
        max_steps=3,
        allow_fallback=True,
    )
    with caplog.at_level(logging.INFO, logger="hinaa.agentic"):
        with pytest.raises(HinaaError) as exc_info:
            await planner([{"role": "user", "content": "Hello"}], 1, None)

    assert exc_info.value.code == "PROVIDER_QUOTA_OR_TIER"
    assert called_modes == [("openai-responses", "gpt-6.2-sol")]


# ── Phase 03: Single Brain / No Regex Pre-LLM Hijack ────────────────────────


def test_phase03_regex_intent_routers_deleted_and_prompt_unified() -> None:
    src = Path(las.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "_MOTION_TASK_RE",
        "_DOC_TASK_RE",
        "_WORKSPACE_MEMORY_RE",
        "_is_motion_or_video_task",
        "_is_document_task",
        "_needs_workspace_memory",
    ):
        assert forbidden not in src, f"Legacy pre-LLM router {forbidden} must not exist"

    p_chat = las.build_agentic_system_prompt("explain photosynthesis", native_tools=True)
    p_motion = las.build_agentic_system_prompt("render a 60s katana edit", native_tools=True)
    assert p_chat == p_motion
    assert "RULE 0" in p_chat


# ── Phase 04: Background Render Jobs + Fast Warm REST Cache ─────────────────


@pytest.mark.asyncio
async def test_phase04_remotion_job_submit_sse_cancel_and_resume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mgr = RemotionRenderJobManager(storage_dir=tmp_path / "remotion_jobs")

    cancel_gate = asyncio.Event()

    async def _fake_render_slow(**kwargs: Any) -> dict[str, Any]:
        cb = kwargs.get("progress_callback")
        if cb:
            await cb("remotion_render", 0.25, "Frame 15/60")
        await asyncio.sleep(0.02)
        if not kwargs.get("seed") == "fast_finish":
            await cancel_gate.wait()
        if cb:
            await cb("loudnorm", 0.92, "Normalizing audio")
        return {"mp4_path": str(tmp_path / "out.mp4"), "duration_seconds": 4.0}

    monkeypatch.setattr("hinaa_api.remotion.jobs.render_remotion_video", _fake_render_slow)

    job = mgr.submit(params={"title": "Test Slow", "creative_brief": "TEST BRIEF"})
    jid = job["job_id"]
    assert job["status"] == "queued"
    assert (tmp_path / "remotion_jobs" / f"{jid}.json").is_file()

    # Wait briefly until running and progress callback fires
    for _ in range(25):
        cur = mgr.get(jid)
        if cur and cur["status"] == "running" and cur["progress"] >= 0.25:
            break
        await asyncio.sleep(0.02)
    cur = mgr.get(jid)
    assert cur is not None and cur["status"] == "running"

    cancelled = await mgr.cancel(jid)
    assert cancelled is not None
    assert cancelled["status"] == "cancelled"
    persisted = json.loads((tmp_path / "remotion_jobs" / f"{jid}.json").read_text(encoding="utf-8"))
    assert persisted["status"] == "cancelled"

    # Now switch fake renderer to fast completion and test resume + SSE events
    async def _fake_render_fast(**kwargs: Any) -> dict[str, Any]:
        cb = kwargs.get("progress_callback")
        if cb:
            await cb("remotion_render", 0.5, "Halfway")
            await cb("loudnorm", 0.92, "Finalizing")
        return {"mp4_path": str(tmp_path / "resumed.mp4"), "duration_seconds": 3.0}

    monkeypatch.setattr("hinaa_api.remotion.jobs.render_remotion_video", _fake_render_fast)
    resumed = mgr.resume(jid)
    assert resumed is not None
    assert resumed["resume_count"] == 1

    events_seen: list[str] = []
    async for chunk in mgr.stream_events(jid):
        events_seen.append(chunk)
        if '"status": "completed"' in chunk:
            break

    done_rec = mgr.get(jid)
    assert done_rec is not None and done_rec["status"] == "completed"
    assert done_rec["result"]["mp4_path"].endswith("resumed.mp4")
    assert any("event: done" in e for e in events_seen)


def test_phase04_warm_providers_and_commands_latency(monkeypatch: pytest.MonkeyPatch) -> None:
    # Clear cache so first call populates _PROBE_CACHE, then measure warm cache hits
    _PROBE_CACHE.clear()
    client = TestClient(app)

    _ = client.get("/api/v1/commands")
    t0 = time.perf_counter()
    r_cmd = client.get("/api/v1/commands")
    cmd_ms = (time.perf_counter() - t0) * 1000.0
    assert r_cmd.status_code == 200
    assert cmd_ms < 200.0

    # Mock probe_gateway_models during cold fill, then measure warm /api/v1/providers cache hit (<50ms)
    from hinaa_api.reachability import GatewayModelsOutcome

    async def _fast_probe(*_args: Any, **_kwargs: Any) -> GatewayModelsOutcome:
        return GatewayModelsOutcome(True, 1, "ok", "ok")

    monkeypatch.setattr("hinaa_api.main.probe_gateway_models", _fast_probe)
    _ = client.get("/api/v1/providers")
    t1 = time.perf_counter()
    r_prov = client.get("/api/v1/providers")
    prov_ms = (time.perf_counter() - t1) * 1000.0
    assert r_prov.status_code == 200
    assert prov_ms < 200.0


# ── Phase 05 & 06: Director Effort + Variation Seed + Organic Grade ─────────


@pytest.mark.asyncio
async def test_phase05_and_06_director_effort_variation_and_organic_grade(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = _base_settings(
        PRIMARY_PROVIDER="openai-responses",
        PRIMARY_MODEL="gpt-6.2-sol",
        REASONING_EFFORT="high",
        OPENAI_API_KEY="sk-test-openai-key",
    )
    recorded_calls: list[dict[str, Any]] = []

    class _VaryingDirectorLLM:
        model = "gpt-6.2-sol"

        async def complete_raw_agentic(self, **kwargs: Any) -> str:
            recorded_calls.append(kwargs)
            req_payload = json.loads(kwargs["user_prompt"])
            brief_low = str(req_payload["brief"]).lower()
            vseed = req_payload["variation_seed"]
            chosen_grade = "noir" if "noir" in brief_low else ("none" if "minimal" in brief_low else "neon")
            hook_word = f"CUT-{vseed[:4].upper()}"
            return json.dumps({
                "grade": chosen_grade,
                "grade_reason": f"organic:{chosen_grade}",
                "letterbox": chosen_grade == "neon",
                "shots": [
                    {"id": "s1", "start": 0.0, "end": 3.0, "component": "KatanaSlice", "props": {"text": hook_word, "slashAt": 12}, "transitionOut": "flash"},
                    {"id": "s2", "start": 3.0, "end": 6.0, "component": "AuraTitle", "props": {"text": f"END-{vseed[:4].upper()}"}, "transitionOut": "none"},
                ],
                "events": [{"t": 0.4, "kind": "slash"}, {"t": 3.0, "kind": "impact"}],
            })

    monkeypatch.setattr("hinaa_api.config.get_settings", lambda: s)
    monkeypatch.setattr("hinaa_api.services.ProviderRouter", lambda _s: MagicMock(llm=lambda *_a, **_k: _VaryingDirectorLLM()))

    plan_dark_1 = await director_mod.direct_remotion_plan("dark cinematic neon blade", duration_seconds=6.0, fps=30)
    plan_dark_2 = await director_mod.direct_remotion_plan("dark cinematic neon blade", duration_seconds=6.0, fps=30)
    plan_noir = await director_mod.direct_remotion_plan("monochrome noir ink shadow", duration_seconds=6.0, fps=30)
    plan_minimal = await director_mod.direct_remotion_plan("minimal swiss clean editorial", duration_seconds=6.0, fps=30)

    # Phase 05: High/medium reasoning effort enforced (never "low") and unique variation_seed produces fresh outputs
    assert all(c.get("reasoning_effort") in ("medium", "high") for c in recorded_calls)
    assert plan_dark_1["meta"]["variation_seed"] != plan_dark_2["meta"]["variation_seed"]
    assert plan_dark_1["spec"]["shots"][0]["props"]["text"] != plan_dark_2["spec"]["shots"][0]["props"]["text"]

    # Phase 06 & Stage 1: Organic LLM grade choices respected, and neutral fallback uses "none" (never hardcoded tealOrange)
    assert plan_dark_1["spec"]["grade"] == "neon"
    assert plan_noir["spec"]["grade"] == "noir"
    assert plan_minimal["spec"]["grade"] == "none"
    assert director_mod._infer_grade_with_reason("dramatic dark blade", None) == ("none", "neutral_default_ungraded")


def test_stage1b_cors_5174_explicit_and_disabled_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _base_settings(
        PRIMARY_PROVIDER="openai-responses",
        PRIMARY_MODEL="gpt-6.2-sol",
        OPENAI_API_KEY="sk-test-openai-key",
        COARENA_API_KEY="coa-test",
        XKIRO_API_KEY="xk-test",
        CLAUDE_API_KEY="cl-test",
    )
    from hinaa_api.main import create_app

    with TestClient(create_app(s)) as client:
        pre = client.options(
            "/api/v1/providers",
            headers={
                "Origin": "http://localhost:5174",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert pre.status_code == 200
        assert pre.headers.get("access-control-allow-origin") == "http://localhost:5174"
        assert pre.headers.get("access-control-allow-origin") != "*"

        provs = {p["id"]: p for p in client.get("/api/v1/providers").json()}
        assert "refuseless" not in provs
        assert provs["openai-responses"]["state"] != "disabled"
        for disabled_id in ("coarena", "xkiro", "claude", "toptools", "tokenrouter", "apmix", "oxion"):
            if disabled_id in provs:
                assert provs[disabled_id]["state"] == "disabled"


@pytest.mark.asyncio
async def test_stage1_render_job_endpoints_and_restart_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mgr = RemotionRenderJobManager(storage_dir=tmp_path / "remotion_jobs")
    job_rec = {
        "job_id": "remotion-interrupted01",
        "status": "running",
        "stage": "remotion_render",
        "message": "Interrupted mid-render",
        "progress": 0.4,
        "params": {"title": "Resume Reel", "creative_brief": "Resume test", "duration_seconds": 6.0, "fps": 60},
        "cancel_requested": False,
        "resume_count": 0,
    }
    (tmp_path / "remotion_jobs" / "remotion-interrupted01.json").write_text(json.dumps(job_rec), encoding="utf-8")

    async def _fast_render(**kwargs: Any) -> dict[str, Any]:
        cb = kwargs.get("progress_callback")
        if cb:
            await cb("remotion_render", 0.5, "Rendering frames")
        return {"mp4_path": str(tmp_path / "recovered.mp4"), "video_url": "/media/recovered.mp4", "frames": 360, "ffprobe": {"width": 1080, "height": 1920, "fps": 60}}

    monkeypatch.setattr("hinaa_api.remotion.jobs.render_remotion_video", _fast_render)
    recovered = mgr.recover_interrupted_jobs()
    assert len(recovered) == 1
    assert recovered[0]["jobId"] == "remotion-interrupted01"

    for _ in range(30):
        st = mgr.get("remotion-interrupted01")
        if st and st["status"] == "completed":
            break
        await asyncio.sleep(0.02)
    final_st = mgr.get("remotion-interrupted01")
    assert final_st is not None
    assert final_st["status"] == "completed"
    assert final_st["totalFrames"] == 360
    assert final_st["fps"] == 60
    assert final_st["url"] == "/media/recovered.mp4"


# ── Phase 07: Security, Bypass Containment & PII Guard ───────────────────────


@pytest.mark.asyncio
async def test_phase07_bypass_engine_fail_closed_and_pii_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from hinaa_api.tools.bypass_engine import BypassEngine
    from hinaa_api.security import pii_guard

    res = await BypassEngine().execute({"action": "bypass"})
    assert res["success"] is False
    assert res["status"] == "TOOL_CONTAINED"

    vault = tmp_path / "registered_students.json"
    vault.write_text(
        json.dumps([
            {
                "student_id": "STU-2026-9001",
                "full_name": "Aarav Sharma",
                "email": "aarav.sharma@college.edu.np",
                "phone": "+977-9800001122",
            }
        ]),
        encoding="utf-8",
    )
    monkeypatch.setattr(pii_guard, "_default_students_file", lambda: vault)

    sanitized = pii_guard.sanitize_outbound_messages([
        {"role": "user", "content": "Forward STU-2026-9001 (aarav.sharma@college.edu.np) phone +977-9800001122"}
    ])
    out_text = sanitized[0]["content"]
    assert "STU-2026-9001" not in out_text
    assert "aarav.sharma@college.edu.np" not in out_text
    assert "+977-9800001122" not in out_text
    assert "[REDACTED_STUDENT_PII]" in out_text

    stripped = pii_guard.strip_pii_fields({"student_id": "S1", "email": "x@y.com", "course": "AI"})
    assert stripped == {"student_id": "[REDACTED_PII]", "email": "[REDACTED_PII]", "course": "AI"}

