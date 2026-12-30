"""Tests for opt-in uncensored slot, playable game scaffolder, build verifier, deep video caps, and learning lessons."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from hinaa_api.builder.game_scaffold import scaffold_playable_game
from hinaa_api.builder.project_runner import verify_computer_project
from hinaa_api.computer.service import PersistentComputerService
from hinaa_api.config import Settings
from hinaa_api.errors import HinaaError
from hinaa_api.media.deep_video_analyzer import probe_video_ml_capabilities
from hinaa_api.memory.lessons import LessonsStore
from hinaa_api.routing_policy import resolve_user_facing_primary
from hinaa_api.tools.uncensored_mode import UncensoredMode


def test_uncensored_mode_remains_permanently_disabled() -> None:
    UncensoredMode.enable()
    assert UncensoredMode.is_on() is False
    assert UncensoredMode.should_bypass_gate("computer_exec", {}) is False
    assert UncensoredMode.should_allow_dangerous() is False


def test_bypassed_provider_is_fail_closed_by_default_and_explicit_opt_in_only() -> None:
    # Default: disabled even if key is set
    s_default = Settings(
        _env_file=None,
        BYPASSED_API_KEY="test-placeholder-not-real",
        HINAA_ALLOW_MANUAL_UNCENSORED_MODELS=False,
    )
    with pytest.raises(HinaaError) as exc:
        resolve_user_facing_primary(
            requested_mode="bypassed",
            requested_model="deepseek-v4.1-flash-unlocked-free",
            settings=s_default,
            resolved_default_model_fn=lambda: "openai/gpt-6.2-sol",
        )
    assert exc.value.code == "PROVIDER_OPTIN_DISABLED"

    # Explicit opt-in + manual selection succeeds
    s_optin = Settings(
        _env_file=None,
        BYPASSED_API_KEY="test-placeholder-not-real",
        HINAA_ALLOW_MANUAL_UNCENSORED_MODELS=True,
    )
    prov, model, label = resolve_user_facing_primary(
        requested_mode="bypassed",
        requested_model="deepseek-v4.1-flash-unlocked-free",
        settings=s_optin,
        resolved_default_model_fn=lambda: "openai/gpt-6.2-sol",
    )
    assert prov == "bypassed"
    assert model == "deepseek-v4.1-flash-unlocked-free"
    assert "opt-in" in label


def test_game_scaffold_and_pytest_verification(tmp_path: Path) -> None:
    comp = PersistentComputerService(storage_root=tmp_path / "comp")
    res = scaffold_playable_game(
        tenant_id="t1",
        user_id="u1",
        project_id="smoke-game",
        game_title="TEST DRIFT",
        computer=comp,
    )
    assert res["file_count"] == 6
    assert "preview.html" in res["files"]
    verify = verify_computer_project(
        tenant_id="t1",
        user_id="u1",
        project_id="smoke-game",
        run_playwright=False,
        computer=comp,
    )
    assert verify["passed"] is True
    assert verify["pytest"]["exit_code"] == 0


def test_verify_project_fails_closed_when_high_security_without_docker(tmp_path: Path) -> None:
    comp = PersistentComputerService(storage_root=tmp_path / "comp")
    scaffold_playable_game(
        tenant_id="t1",
        user_id="u1",
        project_id="sec-game",
        game_title="SEC DRIFT",
        computer=comp,
    )
    with patch("hinaa_api.builder.project_runner.RuntimeDiscovery.probe_docker", return_value=False):
        res = verify_computer_project(
            tenant_id="t1",
            user_id="u1",
            project_id="sec-game",
            high_security=True,
            run_playwright=False,
            computer=comp,
        )
    assert res["status"] == "blocked"
    assert res["passed"] is False


def test_video_ml_capabilities_keys() -> None:
    caps = probe_video_ml_capabilities()
    for key in ("faster_whisper", "demucs", "librosa", "soundfile", "cv2", "numpy"):
        assert key in caps
        assert isinstance(caps[key], bool)


def test_learning_lessons_roundtrip(tmp_path: Path) -> None:
    store = LessonsStore(db_path=tmp_path / "lessons.db")
    lid = store.record_lesson(
        topic="vite-build",
        failure_pattern="dynamic import warning",
        fix_pattern="use static import for backend.ts",
    )
    assert lid > 0
    recent = store.list_recent(limit=5)
    assert any(r.topic == "vite-build" and "static import" in r.fix_pattern for r in recent)


def test_build_result_salvages_raw_fenced_and_truncated_html() -> None:
    from hinaa_api.routers.web_v2_storage_router import _extract_build_result

    sample_html = "<!doctype html><html><head><title>ALTITUDE</title></head><body><canvas id='g'></canvas><script>console.log('ok')</script></body></html>"

    r_fence = _extract_build_result(f"Here you go!\n```html\n{sample_html}\n```")
    assert r_fence["files"][0]["path"] == "index.html"
    assert "ALTITUDE" in r_fence["files"][0]["content"]

    r_bare = _extract_build_result(f"Sure, building it now.\n{sample_html}")
    assert r_bare["files"][0]["path"] == "index.html"
    assert "<canvas" in r_bare["files"][0]["content"]

    r_top = _extract_build_result('{"summary":"ok","html":"' + sample_html.replace('"', '\\"') + '"}')
    assert r_top["files"][0]["path"] == "index.html"

    # Truncated JSON string without closing brace
    r_trunc = _extract_build_result('{"thought":"x","files":[{"path":"index.html","content":"' + sample_html.replace('"', '\\"'))
    assert r_trunc["files"][0]["path"] == "index.html"
    assert "</html>" in r_trunc["files"][0]["content"]


def test_director_json_repairs_trailing_commas() -> None:
    from hinaa_api.routers.motion_code_router import _extract_json_obj

    parsed = _extract_json_obj('<think>hmm</think>\n```json\n{"thought":"ok","plan":[{"title":"a","done":true,},],"calls":[],"done":true,}\n```')
    assert parsed["done"] is True
    assert parsed["plan"][0]["title"] == "a"


def test_access_token_auth_is_constant_time_and_fail_closed(monkeypatch) -> None:
    from fastapi import HTTPException
    from starlette.requests import Request
    from hinaa_api.persistence.resource_auth import resolve_verified_owner

    from types import SimpleNamespace
    def _req(headers: dict[str, str]) -> Request:
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/v1/resources/upload",
            "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
            "app": SimpleNamespace(state=SimpleNamespace()),
        }
        return Request(scope)

    monkeypatch.setenv("HINAA_ACCESS_TOKEN", "secret-token-for-test-only")
    assert resolve_verified_owner(_req({"Authorization": "Bearer secret-token-for-test-only"})) == ("owner_tenant", "owner_user")
    with pytest.raises(HTTPException) as exc:
        resolve_verified_owner(_req({"X-Forwarded-For": "203.0.113.1"}))
    assert exc.value.status_code == 401



