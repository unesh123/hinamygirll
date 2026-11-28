import shutil
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from hinaa_api.cognitive.self_healing import (
    DiagnosticReport,
    ErrorCategory,
    SelfHealingDiagnosticEngine,
    get_diagnostic_engine,
)
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app


def test_syntax_and_rate_limit_diagnostics():
    engine = SelfHealingDiagnosticEngine()

    # 1. Syntax Error
    rep_syntax = engine.diagnose(
        error_message="SyntaxError: invalid syntax at line 42, unexpected indent",
        tool_name="edit_file",
        params={"path": "src/main.py"},
    )
    assert rep_syntax.category == ErrorCategory.SYNTAX_ERROR
    assert rep_syntax.confidence >= 0.9
    assert any(a.action_type == "patch_syntax" for a in rep_syntax.suggested_actions)

    # 2. Rate Limit
    rep_429 = engine.diagnose(
        error_message="HTTP 429: Resource has been exhausted (e.g. check quota)",
        tool_name="gemini_call",
    )
    assert rep_429.category == ErrorCategory.RATE_LIMIT
    assert any(a.action_type == "backoff_retry" for a in rep_429.suggested_actions)

    # Remediation for backoff retry
    res_backoff = engine.remediate(rep_429.report_id, action_type="backoff_retry")
    assert res_backoff["ok"] is True
    assert res_backoff["retry_ready"] is True
    assert res_backoff["backoff_seconds"] > 0


def test_file_not_found_and_auto_dir_creation():
    temp_dir = tempfile.mkdtemp()
    try:
        engine = SelfHealingDiagnosticEngine(workspace_root=temp_dir)
        target_relative = "deep/nested/subfolder/output.json"

        # Diagnose missing directory
        rep = engine.diagnose(
            error_message=f"FileNotFoundError: [Errno 2] No such file or directory: '{target_relative}'",
            tool_name="write_file",
            params={"path": target_relative},
            workspace_root=temp_dir,
        )
        assert rep.category == ErrorCategory.FILE_NOT_FOUND
        assert any(a.action_type == "create_parent_dir" for a in rep.suggested_actions)

        # Execute auto-remediation: creates missing parent directories
        res = engine.remediate(
            rep.report_id,
            action_type="create_parent_dir",
            workspace_root=temp_dir,
        )
        assert res["ok"] is True
        created_p = Path(res["created_dir"])
        assert created_p.exists()
        assert created_p.is_dir()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_circuit_breaker_halts_retry_loops():
    engine = SelfHealingDiagnosticEngine()
    tool = "failing_command"

    # Fail twice
    engine.diagnose("Command failed with exit code 1", tool_name=tool)
    engine.diagnose("Command failed with exit code 1", tool_name=tool)

    # 3rd failure trips circuit breaker
    rep3 = engine.diagnose("Command failed with exit code 1", tool_name=tool)
    assert any(a.action_type == "circuit_breaker_tripped" for a in rep3.suggested_actions)


def test_diagnostics_api_endpoints():
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=".",
    )
    app = create_app(settings)
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    # 1. Unauthenticated request rejected
    r_unauth = client.get("/v1/diagnostics/history")
    assert r_unauth.status_code == 401

    # 2. Analyze failure via POST /v1/diagnostics/analyze
    r_diag = client.post(
        "/v1/diagnostics/analyze",
        headers=headers,
        json={
            "error_message": "Rate limit exceeded (429): please try again in 5s",
            "tool_name": "claude_stream",
        },
    )
    assert r_diag.status_code == 200
    report = r_diag.json()["report"]
    report_id = report["report_id"]
    assert report["category"] == "rate_limit"

    # 3. Remediate via POST /v1/diagnostics/remediate
    r_rem = client.post(
        "/v1/diagnostics/remediate",
        headers=headers,
        json={
            "report_id": report_id,
            "action_type": "backoff_retry",
        },
    )
    assert r_rem.status_code == 200
    assert r_rem.json()["retry_ready"] is True

    # 4. History via GET /v1/diagnostics/history
    r_hist = client.get("/v1/diagnostics/history", headers=headers)
    assert r_hist.status_code == 200
    assert r_hist.json()["total"] >= 1
