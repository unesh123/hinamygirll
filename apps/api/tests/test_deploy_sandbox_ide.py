"""Regression & integration tests for HINA v2 Sandbox, Deploy Vault, Vercel/GitHub/SFTP, Full-Stack & Replay."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from hinaa_api.builder.fullstack_runtime import detect_project_stack, validate_sql_migrations
from hinaa_api.deploy.adapters import (
    build_deploy_manifest,
    deploy_github_pr_live,
    deploy_vercel_live,
    list_deploy_providers,
)
from hinaa_api.deploy.harness_checkpoint import HarnessCheckpointStore
from hinaa_api.deploy.sftp_adapter import build_local_sync_plan, execute_sync, validate_remote_dir
from hinaa_api.deploy.vault import DeployVault
from hinaa_api.director_native_tools import DIRECTOR_NATIVE_TOOLS


def _load_sandbox_runner():
    runner_path = Path(__file__).resolve().parents[3] / "infra" / "docker" / "sandbox_runner.py"
    spec = importlib.util.spec_from_file_location("hina_sandbox_runner_test", runner_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_sandbox_persistent_workspace_sync_git_and_stream(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    mod = _load_sandbox_runner()
    monkeypatch.setattr(mod, "WORKSPACES_ROOT", tmp_path / "sbx_ws")

    code, sync_res = mod.sync_project_files({
        "project_id": "demo-app",
        "files": [{"path": "hello.txt", "content": "first version\n"}],
    })
    assert code == 200
    assert sync_res["persistent"] is True
    assert sync_res["files_written"] == 1

    # Second command in SAME project sees persisted file without re-uploading it!
    code2, exec_res = mod.execute_sandbox_job({
        "project_id": "demo-app",
        "cmd": ["python", "-c", "print(open('hello.txt').read(), end='')"],
    })
    assert code2 == 200
    assert exec_res["exit_code"] == 0
    assert "first version" in exec_res["stdout"]

    # Blocked dangerous git push
    code_push, push_res = mod.execute_sandbox_job({
        "project_id": "demo-app",
        "cmd": ["git", "push", "--force", "origin", "main"],
    })
    assert code_push == 403
    assert "blocked" in push_res["error"].lower()

    # Streaming emits stdout + done events
    events: list[dict] = []
    mod.stream_sandbox_job(
        {"project_id": "demo-app", "cmd": ["python", "-c", "print(open('hello.txt').read(), end='')"]},
        events.append,
    )
    assert any(e["type"] == "stdout" and "first version" in e["line"] for e in events)
    assert events[-1]["type"] == "done" and events[-1]["exit_code"] == 0

    # Reset clears workspace cleanly
    code_r, res_r = mod.reset_project_workspace({"project_id": "demo-app"})
    assert code_r == 200 and res_r["reset"] is True


def test_sandbox_header_alignment_across_callers():
    root = Path(__file__).resolve().parents[3]
    runner = (root / "infra" / "docker" / "sandbox_runner.py").read_text(encoding="utf-8")
    proj_runner = (root / "apps" / "api" / "hinaa_api" / "builder" / "project_runner.py").read_text(encoding="utf-8")
    comp_svc = (root / "apps" / "api" / "hinaa_api" / "computer" / "service.py").read_text(encoding="utf-8")
    comp_router = (root / "apps" / "api" / "hinaa_api" / "routers" / "computer_router.py").read_text(encoding="utf-8")

    assert "X-Sandbox-Token" in runner
    assert "X-Sandbox-Token" in proj_runner
    assert "X-Sandbox-Token" in comp_svc
    assert "X-Sandbox-Token" in comp_router
    assert "X-Sandbox-Secret" not in proj_runner
    assert "X-Sandbox-Secret" not in comp_svc


def test_deploy_vault_encrypts_and_isolates_users(tmp_path: Path):
    vault = DeployVault(db_path=tmp_path / "vault.db")
    saved = vault.set_secret(tenant_id="t1", user_id="u1", key_name="VERCEL_TOKEN", value="vercel_secret_123456")
    assert saved["configured"] is True
    assert "vercel_secret_123456" not in str(saved)

    # Same user reads decrypted secret; different user sees nothing
    assert vault.get_secret(tenant_id="t1", user_id="u1", key_name="VERCEL_TOKEN", env_fallback=False) == "vercel_secret_123456"
    assert vault.get_secret(tenant_id="t1", user_id="u2", key_name="VERCEL_TOKEN", env_fallback=False) is None

    # status API never leaks plaintext
    status = vault.list_status(tenant_id="t1", user_id="u1")
    assert "vercel_secret_123456" not in str(status)
    providers = list_deploy_providers(status)
    vercel_p = next(p for p in providers if p["id"] == "vercel")
    assert vercel_p["configured"] is True

    # deploy receipt strips token/secret fields automatically
    rec = vault.record_deploy(
        tenant_id="t1",
        user_id="u1",
        project_id="my-site",
        target="vercel",
        mode="live",
        status="READY",
        url="https://my-site.vercel.app",
        detail={"url": "https://my-site.vercel.app", "api_token": "MUST_NOT_BE_SAVED"},
    )
    assert "api_token" not in rec["detail"]
    assert len(vault.list_history(tenant_id="t1", user_id="u1")) == 1
    assert len(vault.list_history(tenant_id="t1", user_id="u2")) == 0


def test_vercel_and_github_pr_adapters_mocked_and_guarded():
    # Vercel rejects missing token
    with pytest.raises(PermissionError):
        asyncio.run(deploy_vercel_live(token="", project_name="x", files=[{"path": "index.html", "bytes": b"<h1>hi</h1>"}]))

    # Vercel happy path posts to /v13/deployments with base64 files
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"id": "dpl_abc", "name": "demo", "url": "demo-123.vercel.app", "readyState": "QUEUED"}
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_cm = AsyncMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_client)
    mock_cm.__aexit__ = AsyncMock(return_value=None)

    with patch("hinaa_api.deploy.adapters.httpx.AsyncClient", return_value=mock_cm):
        res = asyncio.run(
            deploy_vercel_live(
                token="v_tok",
                project_name="Demo App",
                files=[{"path": "index.html", "bytes": b"<h1>ok</h1>"}, {"path": "vite.config.ts", "bytes": b"export default {}"}],
            )
        )
    assert res["liveDeployExecuted"] is True
    assert res["url"] == "https://demo-123.vercel.app"
    posted_json = mock_client.post.call_args.kwargs["json"]
    assert posted_json["projectSettings"]["framework"] == "vite"
    assert posted_json["files"][0]["encoding"] == "base64"

    # GitHub adapter refuses pushing directly to protected branch `main`
    with pytest.raises(PermissionError, match="protected branch"):
        asyncio.run(
            deploy_github_pr_live(
                token="gh_tok",
                owner="unesh123",
                repo="demo",
                project_id="demo",
                files=[{"path": "index.html", "bytes": b"hi"}],
                branch_name="main",
            )
        )

    # Dry-run manifest reports deterministic checksum
    m = build_deploy_manifest(target="vercel", project_id="demo", files=[{"path": "index.html", "size_bytes": 12}])
    assert m["mode"] == "dry_run" and len(m["bundleSha256"]) == 16


def test_sftp_adapter_security_guards():
    files = [{"path": "index.html", "bytes": b"<h1>hi</h1>", "size_bytes": 11}]

    # Plaintext FTP blocked by default
    with pytest.raises(PermissionError, match="Plaintext"):
        build_local_sync_plan(files=files, remote_dir="/public_html/app", protocol="ftp")

    # Root / system directories blocked
    for bad in ("/", "/etc", "/root", "/public_html/../etc"):
        with pytest.raises(ValueError):
            validate_remote_dir(bad)

    # FTPS dry-run plan works cleanly
    plan = build_local_sync_plan(files=files, remote_dir="/public_html/demo", protocol="ftps")
    assert plan["counts"]["upload"] == 1
    assert plan["actions"][0]["remotePath"] == "/public_html/demo/index.html"

    # Upload requires explicit approval
    with pytest.raises(PermissionError, match="approval"):
        execute_sync(
            host="ftp.example.com",
            port=21,
            username="u",
            password="p",
            remote_dir="/public_html/demo",
            files=files,
            approved=False,
        )


def test_fullstack_stack_detection_and_sql_validation(tmp_path: Path):
    (tmp_path / "vite.config.ts").write_text("export default {}", encoding="utf-8")
    (tmp_path / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()", encoding="utf-8")
    (tmp_path / ".env.example").write_text("DATABASE_URL=\nAPI_SECRET=\n", encoding="utf-8")
    (tmp_path / "001_init.sql").write_text("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT);", encoding="utf-8")

    info = detect_project_stack(tmp_path)
    assert info["stack"] == "fullstack-react-fastapi"
    assert info["requiredEnvKeys"] == ["API_SECRET", "DATABASE_URL"]
    mig = validate_sql_migrations(tmp_path, info["sqlMigrations"])
    assert mig["passed"] is True and mig["checked"] == 1

    # Broken SQL gets caught honestly
    (tmp_path / "002_bad.sql").write_text("CREATE TABEL oops (", encoding="utf-8")
    mig_bad = validate_sql_migrations(tmp_path, ["002_bad.sql"])
    assert mig_bad["passed"] is False and len(mig_bad["errors"]) == 1


def test_harness_checkpoint_replays_without_repeating_side_effects(tmp_path: Path):
    store = HarnessCheckpointStore(db_path=tmp_path / "ckpt.db")
    calls = {"n": 0}

    def side_effect():
        calls["n"] += 1
        return {"status": "ok", "deployUrl": "https://demo.vercel.app"}

    first = store.run_once(run_id="r1", step=1, op_seq=0, op_name="deploy_vercel", fn=side_effect)
    second = store.run_once(run_id="r1", step=1, op_seq=0, op_name="deploy_vercel", fn=side_effect)
    assert calls["n"] == 1
    assert first["replayed"] is False
    assert second["replayed"] is True
    assert second["result"]["deployUrl"] == "https://demo.vercel.app"
    assert len(store.list_run("r1")) == 1


def test_native_tools_include_new_deploy_and_fullstack_tools():
    names = {t["function"]["name"] for t in DIRECTOR_NATIVE_TOOLS}
    assert {"deploy_vercel", "deploy_github_pr", "sftp_plan", "fullstack_verify"}.issubset(names)
    assert len(names) >= 39
