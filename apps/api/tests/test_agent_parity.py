"""Acceptance tests for HINAA -> Claude-Code Parity Engineering Specification."""
from __future__ import annotations

import subprocess

import pytest
from hinaa_api.agent.compaction import compact
from hinaa_api.agent.contracts import MOTION_CONTRACT
from hinaa_api.agent.editor import EditError, str_replace
from hinaa_api.agent.fingerprint import fingerprint
from hinaa_api.agent.hooks import apply_guards
from hinaa_api.agent.loop import AgentLoop, StuckError
from hinaa_api.agent.repair import REPAIRS
from hinaa_api.agent.verify import verify_image, verify_pdf, verify_video

# ---------------------------------------------------------------------------
# Section 6: Core Acceptance Gate (all 6 required tests)
# ---------------------------------------------------------------------------

def test_f1_duration_overflow_is_clamped() -> None:
    payload = {"scenes": [{"duration": 3.088} for _ in range(10)]}
    out = apply_guards("render_code_animation", payload)
    total = sum(s["duration"] for s in out["scenes"])
    assert total <= 30.0 + 1e-9


def test_f2_scale_floor_is_clamped() -> None:
    payload = {"scenes": [{"layers": [{"keyframes": [{"scale": 0.02}]}]}]}
    out = apply_guards("render_code_animation", payload)
    assert out["scenes"][0]["layers"][0]["keyframes"][0]["scale"] == 0.05


def test_f3_layer_timing_fits_scene() -> None:
    payload = {
        "scenes": [
            {
                "duration": 3.0,
                "layers": [{"start": 2.8, "duration": 1.5}],
            }
        ]
    }
    err = {
        "type": "value_error",
        "msg": "layer timing must fit inside its scene",
        "loc": ["scenes", 0],
    }
    fix = next(f for m, f in REPAIRS if m(err))
    out = fix(payload, err)
    layer = out["scenes"][0]["layers"][0]
    assert layer["start"] + layer["duration"] <= 3.0 + 1e-9


def test_f4_identical_failure_raises_stuck() -> None:
    class FakeTool:
        def __call__(self, payload):
            class R:
                ok = False

            r = R()
            r.errors = [
                {
                    "type": "value_error",
                    "msg": "at most 30 seconds",
                    "loc": ["scenes"],
                }
            ]
            return r

    class FakeGen:
        def __call__(self, task):
            return {"scenes": [{"duration": 40.0}]}

        def repair(self, p, e):
            return p

    loop = AgentLoop(FakeTool(), FakeGen(), REPAIRS)
    with pytest.raises(StuckError):
        loop.run("test")


def test_fingerprint_is_stable_across_values() -> None:
    a = [
        {
            "type": "greater_than_equal",
            "msg": "must be >= 0.05",
            "loc": ["scenes", 0, "layers", 1, "keyframes", 0, "scale"],
        }
    ]
    b = [
        {
            "type": "greater_than_equal",
            "msg": "must be >= 0.05",
            "loc": ["scenes", 2, "layers", 3, "keyframes", 0, "scale"],
        }
    ]
    assert fingerprint(a) == fingerprint(b)


def test_verify_rejects_short_video(tmp_path) -> None:
    fake = tmp_path / "out.mp4"
    fake.write_bytes(b"\x00" * 200_000)
    with pytest.raises((subprocess.CalledProcessError, AssertionError, OSError)):
        verify_video(str(fake), expected_duration=18.0)


# ---------------------------------------------------------------------------
# Runtime Integration & Supporting Primitive Verification
# ---------------------------------------------------------------------------

def test_render_code_animation_params_clamps_f1_f2_f3_at_serialization() -> None:
    from hinaa_api.motion_studio import MotionComposition
    from hinaa_api.tools.code_animation_tool import RenderCodeAnimationParams

    rp = RenderCodeAnimationParams.model_validate(
        {
            "composition_json": {
                "version": 1,
                "scenes": [
                    {
                        "duration": 16.0,
                        "transition_duration": 0.5,
                        "layers": [
                            {
                                "kind": "text",
                                "text": "Scene One",
                                "start": 12.0,
                                "end": 18.0,
                                "keyframes": [{"time": 0.0, "scale": 0.02}],
                            }
                        ],
                    },
                    {
                        "duration": 14.88,
                        "layers": [
                            {
                                "kind": "text",
                                "text": "Scene Two",
                                "start": 20.0,
                                "end": 22.0,
                                "keyframes": [{"time": 0.0, "scale": 0.01}],
                            }
                        ],
                    },
                ],
                "accents": [0.5, 30.5],
            }
        }
    )
    comp = MotionComposition.model_validate(rp.composition_json)
    assert comp.duration <= 30.0
    assert comp.scenes[0].layers[0].keyframes[0].scale == 0.05
    assert comp.scenes[1].layers[0].keyframes[0].scale == 0.05
    assert all(t < comp.duration for t in comp.accents)


def test_motion_video_params_clamps_30s_overflow() -> None:
    from hinaa_api.tools.motion_video_tool import MotionVideoParams

    mv = MotionVideoParams.model_validate(
        {
            "title": "Audio Synced Edit",
            "scenes": [{"title": f"Cut {i}", "duration": 4.0} for i in range(8)],
        }
    )
    assert sum(s.duration for s in mv.scenes) <= 30.0 + 1e-6


def test_editor_str_replace_and_verifiers(tmp_path) -> None:
    target = tmp_path / "sample.py"
    target.write_text("alpha = 1\nbeta = 2\n", encoding="utf-8")

    with pytest.raises(EditError, match="anchor not found"):
        str_replace(target, "missing", "x")

    target_dup = tmp_path / "dup.py"
    target_dup.write_text("x = 1\nx = 1\n", encoding="utf-8")
    with pytest.raises(EditError, match="ambiguous"):
        str_replace(target_dup, "x = 1", "x = 2", count=1)

    res = str_replace(target, "beta = 2", "beta = 42")
    assert res["replaced"] == 1
    assert "beta = 42" in target.read_text(encoding="utf-8")

    # Image + PDF modality verifiers
    from PIL import Image

    img_path = tmp_path / "frame.png"
    Image.new("RGB", (512, 512), "cyan").save(img_path)
    assert verify_image(str(img_path))["ok"] is True

    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n" + (b"0" * 6000))
    assert verify_pdf(str(pdf_path))["ok"] is True


def test_compaction_preserves_tool_results_verbatim() -> None:
    messages = [
        {"role": "user", "content": "Build the animation " + ("A" * 1200)},
        {"role": "assistant", "content": "Checking files " + ("B" * 1200)},
        {"role": "tool", "content": '{"duration": 18.0, "ok": true}'},
        *[
            {"role": "user" if i % 2 == 0 else "assistant", "content": f"Turn {i}"}
            for i in range(8)
        ],
    ]
    out = compact(messages, keep_recent=4, budget=500)
    assert out[0]["role"] == "system"
    assert any(m.get("role") == "tool" and '"duration": 18.0' in m.get("content", "") for m in out)


def test_motion_contract_injected_in_prompts() -> None:
    from hinaa_api.agent.live_agentic_service import (
        build_agentic_messages,
        build_agentic_system_prompt,
        build_compact_tool_prompt,
    )

    sys_native = build_agentic_system_prompt("Create a reel", native_tools=True)
    sys_compact = build_agentic_system_prompt("Create a reel", native_tools=False)
    assert "StudioFX" in sys_native
    assert "StudioFX" in sys_compact
    assert "MOTION COMPOSITION CONTRACT" in MOTION_CONTRACT

    msgs = build_agentic_messages(
        {"render_code_animation"},
        [{"role": "user", "content": "Create a reel"}],
        1,
        8,
    )
    assert "Create a reel" in msgs[0]["content"]

    compact_prompt = build_compact_tool_prompt(
        {"render_code_animation"},
        [{"role": "user", "content": "Create a reel"}],
        1,
        8,
    )
    assert "render_code_animation" in compact_prompt


@pytest.mark.asyncio
async def test_agentic_runner_blocks_identical_failing_payloads(tmp_path) -> None:
    from hinaa_api.agent.agentic_runner import AgenticLoopRunner

    calls = 0

    async def bad_planner(_transcript, _step):
        nonlocal calls
        calls += 1
        return {
            "action": "call_tool",
            "tool": "workspace_read_file",
            "arguments": {"file_path": "does_not_exist_999.py"},
        }

    runner = AgenticLoopRunner(
        max_steps=8,
        max_consecutive_failures=4,
        workspace_root=str(tmp_path),
    )
    res = await runner.run(
        goal="Read missing file",
        planner=bad_planner,
        allowed_tools={"workspace_read_file"},
    )
    assert res.status == "blocked"
    assert res.steps_executed == 3
    assert any("IDENTICAL_RETRY_BLOCKED" in str(s.observation) for s in res.steps)


@pytest.mark.asyncio
async def test_agentic_runner_rejects_midtext_planning_and_zero_tool_completion(
    tmp_path,
) -> None:
    from hinaa_api.agent.agentic_runner import AgenticLoopRunner

    async def talk_only_planner(_transcript, _step):
        return (
            "Honest answer first: Yes I can do this. "
            "Let me pull the exact composition schema now."
        )

    runner = AgenticLoopRunner(max_steps=3, workspace_root=str(tmp_path))
    res = await runner.run(
        goal="Create a viral TikTok typography MP4 right now",
        planner=talk_only_planner,
        allowed_tools={"render_code_animation", "workspace_read_file"},
    )
    assert res.status == "failed"
    assert res.blocker == "NO_TOOL_EXECUTED"
    assert res.steps_executed == 0

    calls = 0

    async def recover_after_nudge(_transcript, step_num: int):
        nonlocal calls
        calls += 1
        if step_num == 1:
            return (
                "You're right to be annoyed — let me stop talking and render it. "
                "Checking the workspace now."
            )
        if step_num == 2:
            return {
                "action": "call_tool",
                "tool": "workspace_write_file",
                "arguments": {
                    "file_path": "ok.txt",
                    "content": "rendered",
                },
            }
        return {"action": "final", "summary": "Wrote ok.txt."}

    runner2 = AgenticLoopRunner(max_steps=4, workspace_root=str(tmp_path))
    res2 = await runner2.run(
        goal="Create a viral TikTok typography MP4",
        planner=recover_after_nudge,
        allowed_tools={"workspace_write_file"},
    )
    assert res2.status == "completed"
    assert calls == 3
    assert (tmp_path / "ok.txt").read_text(encoding="utf-8") == "rendered"


@pytest.mark.asyncio
async def test_viral_tiktok_followup_triggers_agentic_route(settings) -> None:
    from hinaa_api.models import TurnRequest
    from hinaa_api.prompts.assembly import assemble_prompt
    from hinaa_api.prompts.models import MoodSnapshot, PersonalitySettings, PromptInput
    from hinaa_api.services import ConversationService

    prompt_pkg = assemble_prompt(
        PromptInput(
            user_text="What are your current capacities?",
            companion_id="hinaa",
            interaction_mode="realtime",
            personality=PersonalitySettings(),
            mood=MoodSnapshot(label="calm", intensity=0.4),
        )
    )
    assert "no interactive tool runner" not in prompt_pkg.system_instruction.lower()

    svc = ConversationService(settings)
    tiktok_events = [
        ev.decode("utf-8", "replace") if isinstance(ev, bytes) else str(ev)
        async for ev in svc.stream_turn(
            TurnRequest(
                sessionId="tiktok-parity-route",
                text="Create a viral TikTok motion video showcase for our app.",
                providerMode="mock",
                agenticMode=True,
            ),
            "cid-tiktok",
        )
    ]
    assert any("agentic.started" in ev for ev in tiktok_events)

    cap_events = [
        ev.decode("utf-8", "replace") if isinstance(ev, bytes) else str(ev)
        async for ev in svc.stream_turn(
            TurnRequest(
                sessionId="cap-parity-route",
                text="What are your current capacities?",
                providerMode="mock",
                agenticMode=True,
            ),
            "cid-cap",
        )
    ]
    assert not any("agentic.started" in ev for ev in cap_events)


@pytest.mark.asyncio
async def test_native_prompt_required_tool_choice_and_one_go_routing(tmp_path, monkeypatch) -> None:
    import contextlib
    import json

    import httpx
    from pydantic import SecretStr

    from hinaa_api.agent import live_agentic_service as las
    from hinaa_api.config import Settings
    from hinaa_api.models import TurnRequest
    from hinaa_api.providers.openai_llm import OpenAILLMProvider
    from hinaa_api.services import ConversationService

    # 1. Native system prompt keeps StudioFX, Unicode safety, anti-filler, and anti-fabrication rules
    assert "window.StudioFX" in las._AGENTIC_NATIVE_SYSTEM_PROMPT
    assert "HINAA ANIMA" in las._AGENTIC_NATIVE_SYSTEM_PROMPT
    assert "StudioFX.graphemes" in las._AGENTIC_NATIVE_SYSTEM_PROMPT
    assert "Zero hallucination" in las._AGENTIC_NATIVE_SYSTEM_PROMPT

    # 2. OpenAILLMProvider forwards tool_choice="required" and downgrades to "auto" cleanly on 400
    seen_choices: list[object] = []

    class _FakeClient:
        async def post(self, _url, *, headers=None, json=None):  # noqa: A002
            seen_choices.append((json or {}).get("tool_choice"))
            if (json or {}).get("tool_choice") == "required":
                return httpx.Response(400, json={"error": {"message": "unsupported tool_choice=required"}})
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "workspace_glob",
                                            "arguments": '{"pattern": "*.py"}',
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

    @contextlib.asynccontextmanager
    async def _fake_pool():
        yield _FakeClient()

    monkeypatch.setattr("hinaa_api.providers.openai_llm._pooled_client", _fake_pool)

    adapter = OpenAILLMProvider(
        key="sk-test-key-1234",
        model="Top-Tools-Ai-Pro",
        base_url="https://example.invalid/v1",
        provider_id="custom-test-native",
    )
    out = await adapter.complete_raw_agentic(
        system_prompt="sys",
        user_prompt="usr",
        tool_schemas=[{"type": "function", "function": {"name": "workspace_glob", "parameters": {"type": "object", "properties": {}}}}],
        tool_choice="required",
    )
    assert seen_choices == ["required", "auto"]
    parsed_out = json.loads(out)
    assert parsed_out["action"] == "call_tool"
    assert parsed_out["tool"] == "workspace_glob"

    # 3. make_provider_planner passes tool_choice="required" on Step 1 action goals & TOOL_REQUIRED retries
    seen_planner_choices: list[str | None] = []

    class _RecordingRawProvider:
        async def complete_raw_agentic(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            max_tokens: int = 8192,
            images=None,
            tool_schemas=None,
            messages=None,
            tool_choice: str = "auto",
        ) -> str:
            seen_planner_choices.append(tool_choice)
            return '{"action": "final", "summary": "done"}'

    class _Router:
        def llm(self, *_a, **_kw):
            return _RecordingRawProvider()

    planner = las.make_provider_planner(
        router=_Router(),
        settings=Settings(
            _env_file=None,
            provider_mode="mock",
            enabled_providers_raw="*",
            approved_fallback_models_raw="Top-Tools-Ai-Pro",
        ),
        provider_mode="toptools",
        brain_model="Top-Tools-Ai-Pro",
        allowed_tools={"workspace_glob"},
        max_steps=4,
    )
    await planner([{"role": "user", "content": "Create a kinetic typography MP4"}], 1)
    await planner(
        [
            {"role": "user", "content": "Create a kinetic typography MP4"},
            {"role": "tool_observation", "observation": {"status": "error", "code": "TOOL_REQUIRED"}},
        ],
        2,
    )
    # One-Brain rule: Step 1 always passes tool_choice="auto"; TOOL_REQUIRED retry uses "required"
    assert seen_planner_choices == ["auto", "required"]

    # 4. One-go phrasing bypasses Muse clarifying pause and runs synchronously; URL with ? triggers instant nav
    monkeypatch.setenv("HINAA_LOCAL_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setenv("HINAA_AGENTIC_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr("hinaa_api.agent.live_agentic_service._STORE_SINGLETON", None)

    def _one_go_planner(**_kwargs):
        async def _p(_transcript, step_num: int, images=None):
            if step_num == 1:
                return {
                    "action": "call_tool",
                    "tool": "workspace_write_file",
                    "arguments": {"file_path": "one_go.html", "content": "<h1>One Go</h1>"},
                }
            return {"action": "final", "summary": "Built one_go.html in one go."}

        return _p

    monkeypatch.setattr("hinaa_api.agent.live_agentic_service.make_provider_planner", _one_go_planner)
    toptools_settings = Settings(
        _env_file=None,
        provider_mode="toptools",
        enabled_providers_raw="*",
        approved_fallback_models_raw="Top-Tools-Ai-Pro",
        toptools_api_key=SecretStr("sk-toptools-test-12345"),
        full_autonomy=True,
        auto_approve=True,
    )
    svc = ConversationService(toptools_settings)
    one_go_events = [
        json.loads(line)
        async for chunk in svc.stream_turn(
            TurnRequest(
                sessionId="one-go-sess",
                text="Build me a dark portfolio website landing page in one go, don't ask questions",
                providerMode="toptools",
            ),
            "cid-onego",
        )
        for line in chunk.decode("utf-8").splitlines()
        if line.strip()
    ]
    one_go_types = [e.get("type") for e in one_go_events]
    assert "agentic.started" in one_go_types
    assert "agentic.background" not in one_go_types
    assert (tmp_path / "one_go.html").is_file()

    # 5. Live One-Brain turn routes explicit creation command to agentic execution (while pure questions don't force tools)
    combo_events = [
        json.loads(line)
        async for chunk in svc.stream_turn(
            TurnRequest(
                sessionId="combo-exec-sess",
                text="Make an animation for me now!",
                providerMode="toptools",
                agenticMode=True,
            ),
            "cid-combo",
        )
        for line in chunk.decode("utf-8").splitlines()
        if line.strip()
    ]
    assert any(e.get("type") == "agentic.started" for e in combo_events)

    # 6. Pre-LLM deterministic-intent routing no longer intercepts URL messages
    nav_events = [
        json.loads(line)
        async for chunk in svc.stream_turn(
            TurnRequest(
                sessionId="nav-q-sess",
                text="browse https://example.com?q=anime",
                providerMode="mock",
            ),
            "cid-navq",
        )
        for line in chunk.decode("utf-8").splitlines()
        if line.strip()
    ]
    plan_ev = next(e for e in nav_events if e.get("type") == "plan")
    assert plan_ev.get("provider") != "deterministic-intent"


@pytest.mark.asyncio
async def test_unified_context_steering_traces_and_repo_memory_sync(tmp_path, monkeypatch) -> None:
    import json

    import httpx

    from hinaa_api.agent import live_agentic_service as las
    from hinaa_api.config import Settings
    from hinaa_api.main import create_app

    (tmp_path / ".hina").mkdir(parents=True)
    (tmp_path / ".hina" / "architecture.md").write_text("# Arch\n- Strict workspace containment.", encoding="utf-8")
    (tmp_path / ".hina" / "current-state.md").write_text("# HINAA Operational Current State\n", encoding="utf-8")

    skill_dir = tmp_path / ".agents" / "skills" / "unity-il2cpp-audit"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: unity-il2cpp-audit\ndescription: Audit Unity IL2CPP GameAssembly offsets and SDK dumps.\n---\n\nAlways verify RVA builds.\n",
        encoding="utf-8",
    )
    for topic in ("shader-debug", "save-checksum", "net-packet", "audio-mixer"):
        d_f = tmp_path / ".agents" / "skills" / topic
        d_f.mkdir(parents=True)
        (d_f / "SKILL.md").write_text(
            f"---\nname: {topic}\ndescription: Unrelated playbook for {topic}.\n---\nNo match.\n",
            encoding="utf-8",
        )
    from hinaa_api.skills import loader as skill_loader_mod

    monkeypatch.setattr(skill_loader_mod, "_loader", skill_loader_mod.SkillLoader([tmp_path / ".agents" / "skills"]))

    msgs = las.build_agentic_messages(
        {"workspace_read_file"},
        [
            {"role": "user", "content": "Audit unity il2cpp gameassembly offsets sdk cleanly"},
            {"role": "user", "content": "[LIVE USER DIRECTION WHILE BUILDING]: Keep offsets build-pinned"},
        ],
        1,
        6,
        workspace_root=str(tmp_path),
    )
    assert "Strict workspace containment" in msgs[0]["content"]
    assert "unity-il2cpp-audit" in msgs[0]["content"]
    assert any("Keep offsets build-pinned" in str(m.get("content") or "") for m in msgs)

    runs_dir = tmp_path / "runs"
    monkeypatch.setenv("HINAA_AGENTIC_RUNS_DIR", str(runs_dir))
    monkeypatch.setenv("HINAA_LOCAL_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setattr("hinaa_api.agent.live_agentic_service._STORE_SINGLETON", None)

    def _trace_planner(**_kwargs):
        async def _p(_transcript, step_num: int, images=None):
            if step_num == 1:
                return {
                    "action": "call_tool",
                    "tool": "workspace_write_file",
                    "arguments": {"file_path": "module.py", "content": "def ping() -> str:\n    return 'pong'\n"},
                }
            return {"action": "final", "summary": "Wrote module.py and verified syntax."}

        return _p

    monkeypatch.setattr("hinaa_api.agent.live_agentic_service.make_provider_planner", _trace_planner)
    st = las.AgenticRunStore(runs_dir)
    rec = await las.run_agentic_job(
        goal="Write module.py",
        router=object(),
        settings=Settings(_env_file=None, provider_mode="mock", full_autonomy=True, auto_approve=True),
        provider_mode="toptools",
        allowed_tools={"workspace_write_file"},
        workspace_root=str(tmp_path),
        run_id="run-unified-trace-1",
        store=st,
    )
    assert rec.result.status == "completed"
    assert any(r.get("check") == "python_ast" and r.get("passed") for r in rec.result.verification_receipts)
    assert "run-unified-trace-1" in (tmp_path / ".hina" / "current-state.md").read_text(encoding="utf-8")

    app = create_app(Settings(_env_file=None, provider_mode="mock"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000") as client:
        tr_resp = await client.get("/api/v1/agent/agentic-runs/run-unified-trace-1/trace")
        assert tr_resp.status_code == 200, tr_resp.text
        tr_data = tr_resp.json()
        assert tr_data["count"] >= 2
        ev_names = [item["event"] for item in tr_data["trace"]]
        assert "run.started" in ev_names
        assert "run.finalized" in ev_names


@pytest.mark.asyncio
async def test_hooks_verification_gate_and_isolated_subagent_worktree(tmp_path) -> None:
    from hinaa_api.agent.agentic_runner import AgenticLoopRunner
    from hinaa_api.harness.lifecycle_hooks import default_lifecycle_hooks

    runner = AgenticLoopRunner(max_steps=4, workspace_root=str(tmp_path))

    # 1. Objective gate blocks broken Python / JSON before final
    (tmp_path / "bad.py").write_text("def broken(:\n", encoding="utf-8")
    receipts_bad, errs_bad = await runner._verify_outputs_before_final(["bad.py"], [], "hook-run-bad")
    assert errs_bad
    assert receipts_bad[0]["passed"] is False

    # 2. Live hooks + isolated_worktree subagent never pollutes main workspace
    before_count = len(default_lifecycle_hooks.recent_events(200))

    async def _subagent_planner(transcript, step_num: int):
        goal_str = str(transcript[0].get("content") or "")
        if "Subagent Role" in goal_str:
            if step_num == 1:
                return {
                    "action": "call_tool",
                    "tool": "workspace_write_file",
                    "arguments": {"file_path": "isolated_only.txt", "content": "worktree safe"},
                }
            return {"action": "final", "summary": "Isolated subagent wrote isolated_only.txt."}
        if step_num == 1:
            return {
                "action": "call_tool",
                "tool": "workspace_spawn_subagent",
                "arguments": {
                    "role": "Patch Builder",
                    "task": "Write isolated_only.txt",
                    "isolated_worktree": True,
                    "allow_edits": True,
                },
            }
        return {"action": "final", "summary": "Parent verified subagent completion."}

    res = await runner.run(
        goal="Run an isolated worktree subagent",
        planner=_subagent_planner,
        allowed_tools={"workspace_spawn_subagent", "workspace_write_file", "workspace_read_file"},
    )
    assert res.status == "completed"
    assert not (tmp_path / "isolated_only.txt").exists()
    after_events = default_lifecycle_hooks.recent_events(200)
    assert any(e.get("session_id") == res.run_id for e in after_events)
    ev_types = {e["event"] for e in after_events}
    assert {"session_start", "on_subagent_fork", "on_subagent_join", "session_close"} <= ev_types


@pytest.mark.asyncio
async def test_self_upgrade_worktree_hard_gate_promote_and_swarm_tool(tmp_path) -> None:
    from hinaa_api.skills.loader import SkillLoader
    from hinaa_api.tools.self_upgrade_tool import SelfUpgradeParams, hina_self_upgrade_handler
    from hinaa_api.tools.swarm_tool import SwarmOrchestrationInput, swarm_orchestrate_handler

    (tmp_path / ".hina").mkdir(parents=True)
    (tmp_path / "app_mod.py").write_text("def val() -> int:\n    return 1\n", encoding="utf-8")
    (tmp_path / "test_app_mod.py").write_text(
        "from app_mod import val\n\ndef test_val():\n    assert val() == 2\n",
        encoding="utf-8",
    )

    # 1. Failing hard gate rejects patch and leaves main workspace untouched
    bad_res = await hina_self_upgrade_handler(
        SelfUpgradeParams(
            action="propose_and_verify",
            title="Bad value test",
            patch_operations=[{
                "op": "str_replace",
                "file_path": "app_mod.py",
                "old_text": "return 1",
                "new_text": "return 99",
            }],
            verification_command="pytest test_app_mod.py -q",
            workspace_root=str(tmp_path),
        )
    )
    assert bad_res["status"] == "error"
    assert bad_res["code"] == "UPGRADE_GATE_FAILED"
    assert "return 1" in (tmp_path / "app_mod.py").read_text(encoding="utf-8")

    # 2. Passing hard gate verifies in isolated worktree without modifying main workspace until promoted
    good_res = await hina_self_upgrade_handler(
        SelfUpgradeParams(
            action="propose_and_verify",
            title="Fix val to 2",
            patch_operations=[{
                "op": "str_replace",
                "file_path": "app_mod.py",
                "old_text": "return 1",
                "new_text": "return 2",
            }],
            verification_command="pytest test_app_mod.py -q",
            workspace_root=str(tmp_path),
        )
    )
    assert good_res["status"] == "success"
    assert good_res["receipt"]["passed"] is True
    assert "return 1" in (tmp_path / "app_mod.py").read_text(encoding="utf-8")

    # 3. Promote verified upgrade + record ADR
    promo_res = await hina_self_upgrade_handler(
        SelfUpgradeParams(
            action="promote_verified",
            upgrade_id=good_res["upgradeId"],
            verification_command="pytest test_app_mod.py -q",
            workspace_root=str(tmp_path),
        )
    )
    assert promo_res["status"] == "success"
    assert promo_res["receipt"]["passed"] is True
    assert "return 2" in (tmp_path / "app_mod.py").read_text(encoding="utf-8")
    assert list((tmp_path / ".hina" / "decisions").glob("*.md"))

    # 4. Synthesize skill cleanly into .agents/skills and load via SkillLoader
    skill_res = await hina_self_upgrade_handler(
        SelfUpgradeParams(
            action="synthesize_skill",
            skill_name="fast-pytest-verify",
            skill_description="Verify Python patches fast using pytest gate.",
            skill_steps=["Apply patch in worktree", "Run pytest gate before promoting"],
            skill_commands=["pytest test_app_mod.py -q"],
            workspace_root=str(tmp_path),
        )
    )
    assert skill_res["status"] == "success"
    loaded_skills = SkillLoader([tmp_path / ".agents" / "skills"]).load()
    assert any(s.name == "fast-pytest-verify" for s in loaded_skills)

    # 5. A standalone call cannot certify a manifest as completed engineering.
    swarm_res = await swarm_orchestrate_handler(
        SwarmOrchestrationInput(
            title="Enterprise Swarm Check",
            description="Validate swarm tool wiring against SwarmOrchestrator.",
            acceptance_criteria=["Pass syntax and security review"],
            workspace_root=str(tmp_path),
        )
    )
    assert swarm_res["status"] == "error"
    assert swarm_res["verdict"] == "BLOCKED"
    assert swarm_res["code"] == "PARENT_AGENT_REQUIRED"



