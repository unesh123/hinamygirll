"""Regression tests for OpenAI Responses, Codex read-only review, and LibreChat isolation."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from starlette.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.errors import HinaaError
from hinaa_api.integrations.codex_specialist import (
    CodexQuotaTracker,
    build_codex_env,
    normalize_codex_event,
    resolve_server_checkout,
    run_codex_review,
)
from hinaa_api.main import create_app
from hinaa_api.models import TurnRequest
from hinaa_api.orgs.permissions import permissions_for
from hinaa_api.persistence.auth import AuthContext
from hinaa_api.persistence.migrations import MIGRATIONS
from hinaa_api.prompts.models import PromptPackage
from hinaa_api.prompts.turn_prompt import build_turn_prompt
from hinaa_api.providers.openai_responses import OpenAIResponsesLLMProvider
from hinaa_api.routers.upstream_router import validate_librechat_url
from hinaa_api.run_ledger import get_run_ledger
from hinaa_api.tools import load_all_tools, registry


def _make_git_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / ".git").mkdir(exist_ok=True)
    return path


def test_migrations_unchanged_at_0019() -> None:
    """Upstream integration must not alter existing SQLAlchemy migration definitions."""
    versions = [v for v, _name, _fn in MIGRATIONS]
    assert len(versions) == 19
    assert versions[-1] == "0019"


def test_codex_review_tool_registered_read_only_with_policy_coverage() -> None:
    """Codex tool stays read-only, confirmation-gated, and preserves coding_agent."""
    load_all_tools()
    tdef = registry.get("codex_review")
    assert tdef is not None
    assert tdef.is_read_only is True
    assert tdef.is_destructive is False
    assert tdef.requires_confirmation is True
    assert tdef.risk_tier == 3
    assert "cannot edit files" in tdef.description.lower()

    coding_def = registry.get("coding_agent")
    assert coding_def is not None
    audit = registry.audit_registry()
    assert "codex_review" not in audit["unmapped_policy"]


@pytest.mark.asyncio
async def test_openai_responses_provider_streams_and_captures_usage() -> None:
    """Streams real text deltas from Responses SSE and extracts token usage."""
    sse_lines = [
        'data: {"type":"response.output_text.delta","delta":"Hello "}',
        'data: {"type":"response.output_text.delta","delta":"from Responses"}',
        (
            'data: {"type":"response.completed","response":{"id":"resp_1","usage":'
            '{"input_tokens":12,"output_tokens":5,"total_tokens":17}}}'
        ),
    ]
    sse_body = ("\n\n".join(sse_lines) + "\n\n").encode("utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/responses"
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["store"] is False
        assert payload["stream"] is True
        assert payload["model"] == "gpt-5-mini"
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse_body,
        )

    transport = httpx.MockTransport(handler)
    provider = OpenAIResponsesLLMProvider(
        key="sk-test-123",
        model="gpt-5-mini",
        client_factory=lambda: httpx.AsyncClient(transport=transport),
    )

    deltas: list[str] = []

    async def emit_delta(chunk: str) -> None:
        deltas.append(chunk)

    prompt = build_turn_prompt(
        request=TurnRequest(
            sessionId="sess_resp",
            text="Say hi",
            providerMode="openai-responses",
            brainModel="gpt-5-mini",
        ),
        history=(),
        settings=Settings(
            environment="development",
            auth_mode="dev",
            database_url="sqlite:///:memory:",
            openai_api_key="sk-test-123",
            _env_file=None,
        ),
        interaction_mode="realtime",
    )
    res = await provider.create_live_plan(
        "Say hi",
        "hinaa",
        "en-US",
        (),
        emit_delta,
        prompt,
    )
    assert "".join(deltas) == "Hello from Responses"
    assert res.value.displayText == "Hello from Responses"
    assert res.provider == "openai-responses:gpt-5-mini"
    assert res.stages is not None
    assert res.stages["usage_input_tokens"] == 12
    assert res.stages["usage_output_tokens"] == 5
    assert res.stages["usage_total_tokens"] == 17


@pytest.mark.asyncio
async def test_openai_responses_raises_when_incomplete_no_fake_completion() -> None:
    """A stream ending without response.completed must raise instead of faking success."""
    sse_body = b'data: {"type":"response.output_text.delta","delta":"partial"}\n\n'
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse_body,
        )
    )
    provider = OpenAIResponsesLLMProvider(
        key="sk-test-123",
        model="gpt-5-mini",
        client_factory=lambda: httpx.AsyncClient(transport=transport),
    )

    with pytest.raises(HinaaError) as exc_info:
        await provider.create_plan("hi", "hinaa", "en-US", ())
    assert exc_info.value.code == "MODEL_RESPONSE_INVALID"


@pytest.mark.asyncio
async def test_stream_turn_openai_responses_blocks_silent_memory_and_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Opt-in openai-responses must not leak private HINA memory or fall back to mock."""
    from hinaa_api.services import ConversationService

    settings = Settings(
        environment="development",
        auth_mode="dev",
        database_url=f"sqlite:///{tmp_path}/hina_resp.db",
        openai_api_key="sk-test-secret",
        openai_model="gpt-6.2-sol",
        auto_fallback_enabled=True,
        persistence_enabled=False,
        _env_file=None,
    )
    service = ConversationService(settings=settings)
    monkeypatch.setattr(service, "_approved_blocks", lambda _u: ("SECRET PRIVATE USER FACT",))

    captured_prompts: list[str] = []

    async def fail_create_live_plan(
        self: Any,
        text: str,
        companion_id: Any,
        language: Any,
        history: Any,
        emit_delta: Any,
        prompt: PromptPackage | None = None,
    ) -> Any:
        captured_prompts.append(str(getattr(prompt, "user_contents", "")))
        raise HinaaError("PROVIDER_UNAVAILABLE", "upstream down", 503, True)

    monkeypatch.setattr(OpenAIResponsesLLMProvider, "create_live_plan", fail_create_live_plan)

    req = TurnRequest(
        sessionId="sess_optin",
        text="Hello external",
        providerMode="openai-responses",
        brainModel="gpt-6.2-sol",
        allowExternalMemory=False,
    )
    with pytest.raises(HinaaError) as exc_info:
        async for _chunk in service.stream_turn(req, "corr-1", user_id="u1"):
            pass

    assert exc_info.value.code == "PROVIDER_UNAVAILABLE"
    assert len(captured_prompts) == 1
    assert "SECRET PRIVATE USER FACT" not in captured_prompts[0]


def test_codex_normalize_strips_reasoning_commands_and_paths() -> None:
    msg = normalize_codex_event(
        '{"type":"item.completed","item":{"type":"agent_message","text":"All good"}}'
    )
    assert msg == {"type": "codex.message", "text": "All good"}

    reason = normalize_codex_event(
        json.dumps(
            {"type": "item.completed", "item": {"type": "reasoning", "text": "PRIVATE SECRET"}}
        )
    )
    assert "PRIVATE" not in str(reason)
    assert "SECRET" not in str(reason)

    cmd = normalize_codex_event(
        '{"type":"item.completed","item":{"type":"command_execution","command":"cat .env"}}'
    )
    assert "cat" not in str(cmd)
    assert ".env" not in str(cmd)


def test_codex_checkout_validation_and_env_isolation(tmp_path: Path) -> None:
    clean_repo = _make_git_dir(tmp_path / "clean_repo")
    dirty_repo = _make_git_dir(tmp_path / "dirty_repo")
    nested = dirty_repo / "apps" / "api"
    nested.mkdir(parents=True)
    (nested / ".env.local").write_text("CLERK_SECRET_KEY=secret", encoding="utf-8")

    settings = Settings(
        environment="development",
        auth_mode="dev",
        database_url=f"sqlite:///{tmp_path}/t.db",
        codex_review_workspaces_raw=f"clean={clean_repo},dirty={dirty_repo}",
        codex_isolated_home=str(tmp_path / "codex_home"),
        _env_file=None,
    )

    assert resolve_server_checkout("clean", settings) == clean_repo.resolve()
    with pytest.raises(HinaaError) as bad_ws:
        resolve_server_checkout("../etc", settings)
    assert bad_ws.value.code == "CODEX_WORKSPACE_FORBIDDEN"

    with pytest.raises(HinaaError) as sec_err:
        resolve_server_checkout("dirty", settings)
    assert sec_err.value.code == "CHECKOUT_NOT_SECRET_FREE"

    env_patch = {"CLERK_SECRET_KEY": "sk_live_abc", "DATABASE_URL": "postgres://secret"}
    with patch.dict("os.environ", env_patch, clear=False):
        env = build_codex_env(settings)
        assert "CLERK_SECRET_KEY" not in env
        assert "DATABASE_URL" not in env
        assert env["CODEX_HOME"] == str((tmp_path / "codex_home").resolve())


@pytest.mark.asyncio
async def test_codex_timeout_kills_process_and_records_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_git_dir(tmp_path / "repo")

    class SlowProc:
        def __init__(self) -> None:
            self.returncode: int | None = None
            self.killed = False
            self.stdin = type(
                "S",
                (),
                {
                    "write": lambda _s, _b: None,
                    "drain": lambda _s: asyncio.sleep(0),
                    "close": lambda _s: None,
                },
            )()

            async def _lines():
                await asyncio.sleep(5)
                yield b""

            self.stdout = _lines()

        def kill(self) -> None:
            self.killed = True
            self.returncode = -9

        async def wait(self) -> int:
            return self.returncode if self.returncode is not None else -9

    slow_proc = SlowProc()

    async def fake_exec(*args: Any, **kwargs: Any) -> SlowProc:
        assert "--sandbox" in args and "read-only" in args
        return slow_proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    tracker = CodexQuotaTracker(max_concurrent=1, max_per_hour=10)

    with pytest.raises(HinaaError) as exc_info:
        async for _ in run_codex_review(
            workspace=repo,
            prompt="Check auth boundaries",
            tenant_id="org_test",
            turn_id="turn_timeout_1",
            timeout_seconds=1.0,
            quota_tracker=tracker,
        ):
            pass

    assert exc_info.value.code == "CODEX_TIMEOUT"
    assert slow_proc.killed is True
    receipts = get_run_ledger().recent_receipts(turn_id="turn_timeout_1", limit=5)
    assert any(r["stepType"] == "codex_review" and r["status"] == "timeout" for r in receipts)


def test_upstream_routes_enforce_auth_consent_and_no_secret_leak(tmp_path: Path) -> None:
    repo = _make_git_dir(tmp_path / "safe_repo")
    settings = Settings(
        environment="development",
        auth_mode="dev",
        database_url=f"sqlite:///{tmp_path}/api_test.db",
        persistence_enabled=False,
        codex_review_workspaces_raw=f"safe={repo}",
        librechat_enabled=True,
        librechat_url="http://127.0.0.1:3080",
        _env_file=None,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        ready = client.get("/health/ready")
        assert ready.status_code in (200, 503)
        readyz = client.get("/readyz")
        assert readyz.status_code in (200, 503)
        assert "database" in readyz.json()

        edge_status = client.get("/v1/upstream/status", headers={"cf-ray": "fake-edge"})
        assert edge_status.status_code == 401

        local_status = client.get(
            "/v1/upstream/status",
            headers={"X-HINAA-Dev-User": "owner-u1", "host": "127.0.0.1:8000"},
        )
        assert local_status.status_code == 200
        body = local_status.json()
        assert body["codexSpecialist"]["workspaceIds"] == ["safe"]
        assert body["librechat"]["url"] == "http://127.0.0.1:3080"
        assert str(repo) not in json.dumps(body)

        no_confirm = client.post(
            "/v1/upstream/codex/review",
            headers={"X-HINAA-Dev-User": "owner-u1", "host": "127.0.0.1:8000"},
            json={"workspace_id": "safe", "prompt": "Check code", "confirmed": False},
        )
        assert no_confirm.status_code == 403

        remote_attempt = client.post(
            "/v1/upstream/codex/review",
            headers={"X-HINAA-Dev-User": "owner-u1", "cf-ray": "public-edge"},
            json={"workspace_id": "safe", "prompt": "Check code", "confirmed": True},
        )
        assert remote_attempt.status_code == 401


def test_validate_librechat_url_rejects_unsafe_inputs() -> None:
    assert validate_librechat_url("http://127.0.0.1:3080/") == "http://127.0.0.1:3080"
    assert validate_librechat_url("javascript:alert(1)") is None
    assert validate_librechat_url("http://user:pass@127.0.0.1:3080") is None
    assert validate_librechat_url("file:///C:/secret") is None


def test_codex_quota_and_cross_role_viewer_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tracker = CodexQuotaTracker(max_concurrent=1, max_per_hour=5)
    tracker.acquire("org_alpha")
    with pytest.raises(HinaaError) as exc_info:
        tracker.acquire("org_alpha")
    assert exc_info.value.code == "CODEX_QUOTA_EXCEEDED"
    tracker.release("org_alpha")

    repo = _make_git_dir(tmp_path / "rbac_repo")
    settings = Settings(
        environment="development",
        auth_mode="dev",
        database_url=f"sqlite:///{tmp_path}/rbac.db",
        persistence_enabled=False,
        codex_review_workspaces_raw=f"safe={repo}",
        _env_file=None,
    )

    monkeypatch.setattr(
        "hinaa_api.routers.upstream_router._resolve_caller",
        lambda *_a, **_kw: AuthContext(
            user_id="viewer_1",
            auth_subject="viewer_1",
            mode="dev",
            org_id="org_other",
            role="viewer",
            permissions=permissions_for("viewer"),
        ),
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        denied = client.post(
            "/v1/upstream/codex/review",
            headers={"host": "127.0.0.1:8000"},
            json={"workspace_id": "safe", "prompt": "Audit code", "confirmed": True},
        )
        assert denied.status_code == 403


@pytest.mark.asyncio
async def test_openai_responses_maps_quota_exhaustion_to_402() -> None:
    """Upstream quota/billing failures map to 402 PROVIDER_QUOTA_OR_TIER with key redacted."""
    api_key_value = "sk-quota-test-999"  # noqa: S105
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            429,
            json={
                "error": {
                    "code": "insufficient_quota",
                    "type": "insufficient_quota",
                    "message": f"You exceeded your current quota using {api_key_value}.",
                }
            },
        )
    )
    provider = OpenAIResponsesLLMProvider(
        key=api_key_value,
        model="gpt-5-mini",
        client_factory=lambda: httpx.AsyncClient(transport=transport),
    )

    with pytest.raises(HinaaError) as exc_info:
        await provider.create_plan("hi", "hinaa", "en-US", ())
    assert exc_info.value.code == "PROVIDER_QUOTA_OR_TIER"
    assert exc_info.value.status_code == 402
    assert exc_info.value.retryable is False
    assert exc_info.value.user_action_required is True
    assert api_key_value not in exc_info.value.message
    assert api_key_value not in (exc_info.value.developer_message or "")


@pytest.mark.asyncio
async def test_codex_resolves_windows_cmd_executable_via_which(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Resolve codex via shutil.which so Windows npm .CMD shims execute cleanly."""
    repo = _make_git_dir(tmp_path / "win_cmd_repo")
    seen_args: list[tuple[Any, ...]] = []

    class DoneProc:
        def __init__(self) -> None:
            self.returncode: int | None = 0
            self.stdin = type(
                "S",
                (),
                {
                    "write": lambda _s, _b: None,
                    "drain": lambda _s: asyncio.sleep(0),
                    "close": lambda _s: None,
                },
            )()

            async def _lines():
                yield b'{"type":"item.completed","item":{"type":"agent_message","text":"clean"}}\n'
                yield b'{"type":"turn.completed"}\n'

            self.stdout = _lines()

        def kill(self) -> None:
            self.returncode = -9

        async def wait(self) -> int:
            return 0

    async def fake_exec(*args: Any, **kwargs: Any) -> DoneProc:
        seen_args.append(args)
        return DoneProc()

    monkeypatch.setattr(
        "shutil.which",
        lambda name: r"C:\npm\codex.CMD" if name == "codex" else None,
    )
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    tracker = CodexQuotaTracker(max_concurrent=1, max_per_hour=10)

    events = [
        ev
        async for ev in run_codex_review(
            workspace=repo,
            prompt="Check auth boundaries",
            tenant_id="org_win",
            turn_id="turn_win_cmd_1",
            timeout_seconds=10.0,
            quota_tracker=tracker,
        )
    ]
    assert seen_args and seen_args[0][0] == r"C:\npm\codex.CMD"
    assert "--sandbox" in seen_args[0] and "read-only" in seen_args[0]
    assert events[-1]["type"] == "codex.result"
    assert events[-1]["success"] is True
