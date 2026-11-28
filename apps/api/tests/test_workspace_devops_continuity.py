"""Unit & API verification tests for Antigravity DevOps & Session Continuity Core (Phases 41-58)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from hinaa_api.cognitive.workspace_continuity import WorkspaceContinuityStore
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app
from hinaa_api.security.action_approvals import ActionApprovalGate, ToolRiskLevel
from hinaa_api.tools import load_all_tools, registry
from hinaa_api.tools.workspace_devops_tools import (
    WorkspaceAsyncCommandParams,
    WorkspaceBootstrapRepoParams,
    WorkspaceContinuityParams,
    WorkspaceToolchainDoctorParams,
    workspace_async_command_handler,
    workspace_bootstrap_repo_handler,
    workspace_continuity_state_handler,
    workspace_toolchain_doctor_handler,
)


def test_devops_tools_registered_and_risk_tiered():
    load_all_tools()
    for name in (
        "workspace_toolchain_doctor",
        "workspace_async_command",
        "workspace_bootstrap_repo",
        "workspace_async_job_status",
        "workspace_continuity_state",
    ):
        assert registry.get_tool(name) is not None, f"Missing tool: {name}"

    gate = ActionApprovalGate()
    assert gate.classify_risk("workspace_toolchain_doctor", {}) == ToolRiskLevel.SAFE
    assert gate.classify_risk("workspace_async_job_status", {}) == ToolRiskLevel.SAFE
    assert gate.classify_risk("workspace_continuity_state", {}) == ToolRiskLevel.CONFIRM
    assert gate.classify_risk("workspace_bootstrap_repo", {}) == ToolRiskLevel.DANGEROUS
    assert gate.classify_risk("workspace_async_command", {}) == ToolRiskLevel.DANGEROUS

    async_def = registry.get_tool("workspace_async_command")
    assert async_def is not None
    assert async_def.is_long_running is True
    assert async_def.timeout_seconds >= 300.0


def test_workspace_continuity_persistence_across_reloads(tmp_path):
    store1 = WorkspaceContinuityStore(tmp_path)
    store1.update_session_context(
        "sess_multi",
        active_repo_dir="trendclip-studio",
        venv_python="trendclip-studio/.venv/Scripts/python.exe",
        last_topic="GTA 6 clips",
        active_urls={"dashboard": "http://127.0.0.1:8765"},
    )
    store1.record_artifact(
        "sess_multi",
        path="GTA6_Best_Moments_Clips/01_trailer.mp4",
        kind="clip",
        label="Trailer clip 01",
        topic="GTA 6",
    )

    store2 = WorkspaceContinuityStore(tmp_path)
    state = store2.get_state("sess_multi")
    assert state["session"]["active_repo_dir"] == "trendclip-studio"
    assert state["session"]["last_topic"] == "GTA 6"
    assert state["session"]["active_urls"]["dashboard"] == "http://127.0.0.1:8765"
    assert len(state["session"]["recent_artifacts"]) == 1
    assert "GTA6_Best_Moments_Clips/01_trailer.mp4" in store2.format_continuity_summary("sess_multi")


@pytest.mark.asyncio
async def test_toolchain_doctor_and_continuity_handlers(tmp_path):
    res = await workspace_toolchain_doctor_handler(
        WorkspaceToolchainDoctorParams(workspace_root=str(tmp_path))
    )
    assert res["status"] == "success"
    assert "python" in res["checks"]
    assert res["checks"]["python"]["available"] is True

    upd = await workspace_continuity_state_handler(
        WorkspaceContinuityParams(
            action="update",
            session_id="sess_doc",
            active_repo_dir="demo-repo",
            last_topic="Gojo best moments",
            workspace_root=str(tmp_path),
        )
    )
    assert upd["status"] == "success"
    assert upd["session"]["active_repo_dir"] == "demo-repo"
    assert upd["toolchains"]["python"]["available"] is True


@pytest.mark.asyncio
async def test_async_command_security_gates_and_execution(tmp_path):
    bad_shell = await workspace_async_command_handler(
        WorkspaceAsyncCommandParams(
            command="pytest && rm -rf /",
            workspace_root=str(tmp_path),
            async_job=False,
        )
    )
    assert bad_shell["status"] == "error"
    assert bad_shell["code"] == "COMMAND_REJECTED"

    bad_inline = await workspace_async_command_handler(
        WorkspaceAsyncCommandParams(
            command="python -c print(1)",
            workspace_root=str(tmp_path),
            async_job=False,
        )
    )
    assert bad_inline["status"] == "error"
    assert bad_inline["code"] == "COMMAND_REJECTED"

    bad_url = await workspace_async_command_handler(
        WorkspaceAsyncCommandParams(
            command="git clone https://token:secret@github.com/org/repo.git",
            workspace_root=str(tmp_path),
            async_job=False,
        )
    )
    assert bad_url["status"] == "error"
    assert bad_url["code"] == "COMMAND_REJECTED"

    ok_sync = await workspace_async_command_handler(
        WorkspaceAsyncCommandParams(
            command="git --version",
            args=None,
            workspace_root=str(tmp_path),
            async_job=False,
        )
    )
    # git --version without allowed git subcommand is rejected; test approved git status
    assert ok_sync["status"] == "error"

    test_file = tmp_path / "sample.py"
    test_file.write_text("x = 1 + 2\n", encoding="utf-8")
    py_compile_res = await workspace_async_command_handler(
        WorkspaceAsyncCommandParams(
            command="python -m py_compile sample.py",
            workspace_root=str(tmp_path),
            async_job=False,
        )
    )
    assert py_compile_res["status"] == "success"
    assert py_compile_res["exitCode"] == 0

    async_res = await workspace_async_command_handler(
        WorkspaceAsyncCommandParams(
            command="python -m py_compile sample.py",
            workspace_root=str(tmp_path),
            async_job=True,
            session_id="sess_async",
        )
    )
    assert async_res["status"] == "running"
    assert async_res["job_id"].startswith("job_")
    assert "/v1/jobs/" in async_res["statusUrl"]


@pytest.mark.asyncio
async def test_bootstrap_repo_validation_and_local_repo_pipeline(tmp_path, monkeypatch):
    bad_dir = await workspace_bootstrap_repo_handler(
        WorkspaceBootstrapRepoParams(
            repo_url="https://github.com/org/repo.git",
            target_dir="../escape",
            workspace_root=str(tmp_path),
            async_job=False,
        )
    )
    assert bad_dir["status"] == "error"
    assert bad_dir["code"] == "INVALID_TARGET_DIR"

    bad_cred = await workspace_bootstrap_repo_handler(
        WorkspaceBootstrapRepoParams(
            repo_url="https://user:pass@github.com/org/repo.git",
            target_dir="clean_repo",
            workspace_root=str(tmp_path),
            async_job=False,
        )
    )
    assert bad_cred["status"] == "error"

    repo_dir = tmp_path / "demo_proj"
    (repo_dir / ".git").mkdir(parents=True)
    (repo_dir / "requirements.txt").write_text("requests==2.32.0\n", encoding="utf-8")

    async def fake_subproc(argv, cwd, timeout_seconds):
        return 0, "ok", "", 12.0

    monkeypatch.setattr("hinaa_api.tools.workspace_devops_tools._run_subproc_step", fake_subproc)
    boot = await workspace_bootstrap_repo_handler(
        WorkspaceBootstrapRepoParams(
            repo_url="https://github.com/example/demo_proj.git",
            target_dir="demo_proj",
            create_venv=True,
            install_deps=True,
            run_verify=True,
            async_job=False,
            session_id="sess_boot",
            workspace_root=str(tmp_path),
        )
    )
    assert boot["status"] == "success"
    assert boot["relativeDir"] == "demo_proj"
    assert any(s["step"] == "pip_install" for s in boot["steps"])
    store = WorkspaceContinuityStore(tmp_path)
    assert store.get_state("sess_boot")["session"]["active_repo_dir"] == str(repo_dir.resolve())


def test_workspace_devops_api_endpoints(tmp_path):
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=str(tmp_path),
    )
    app = create_app(settings)
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    assert client.get("/v1/workspace/doctor").status_code == 401

    res_doc = client.get("/v1/workspace/doctor", headers=headers)
    assert res_doc.status_code == 200
    assert res_doc.json()["status"] == "success"
    assert "python" in res_doc.json()["checks"]

    res_post = client.post(
        "/v1/workspace/continuity",
        headers=headers,
        json={
            "session_id": "sess_api",
            "active_repo_dir": "trendclip-studio",
            "last_topic": "GTA 6 clipping",
        },
    )
    assert res_post.status_code == 200
    assert res_post.json()["session"]["active_repo_dir"] == "trendclip-studio"

    res_get = client.get("/v1/workspace/continuity?session_id=sess_api", headers=headers)
    assert res_get.status_code == 200
    assert res_get.json()["session"]["last_topic"] == "GTA 6 clipping"
