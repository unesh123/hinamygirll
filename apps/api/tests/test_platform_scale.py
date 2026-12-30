"""Tests for multi-file full-stack scaffolder, durable async job queue, and dry-run deploy adapters."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from hinaa_api.builder.fullstack_scaffold import scaffold_fullstack_project
from hinaa_api.computer.service import PersistentComputerService
from hinaa_api.deploy.adapters import build_deploy_manifest, list_deploy_providers
from hinaa_api.jobs.queue_service import DurableJobQueue


def test_fullstack_scaffold_generates_valid_multifile_project(tmp_path: Path) -> None:
    comp = PersistentComputerService(storage_root=tmp_path / "comp")
    res = scaffold_fullstack_project(
        tenant_id="t1",
        user_id="u1",
        project_id="lbef-portal",
        app_name="LBEF Portal",
        tagline="Modern campus portal",
        accent="#22d3ee",
        pages=["Home", "Programmes", "Admissions", "Contact"],
        entities=["programmes", "enquiries"],
        computer=comp,
    )
    assert res["projectId"] == "lbef-portal"
    assert res["fileCount"] >= 15
    for expected in (
        "package.json",
        "vite.config.ts",
        "tsconfig.json",
        "src/styles/tokens.css",
        "src/App.tsx",
        "src/pages/Home.tsx",
        "src/pages/Catalog.tsx",
        "src/pages/Contact.tsx",
        "backend/main.py",
        "backend/schema.sql",
        "tests/test_api.py",
        "Dockerfile",
    ):
        assert expected in res["files"], f"Missing scaffolded file: {expected}"

    # Verify generated Python backend and test files parse cleanly
    for py_path in ("backend/main.py", "tests/test_api.py"):
        src = comp.read_file(tenant_id="t1", user_id="u1", project_id="lbef-portal", rel_path=py_path)["content"]
        ast.parse(src, filename=py_path)


def test_durable_job_queue_limits_owner_scope_and_restart_recovery(tmp_path: Path) -> None:
    q1 = DurableJobQueue(root=tmp_path / "q", max_concurrent=1, max_active_per_owner=2)
    j1 = q1.enqueue(tenant_id="t1", user_id="u1", kind="scaffold_fullstack", payload={"appName": "A"}, start_worker=False)
    q1.enqueue(tenant_id="t1", user_id="u1", kind="scaffold_fullstack", payload={"appName": "B"}, start_worker=False)

    # Per-user limit enforced
    with pytest.raises(RuntimeError, match="limit reached"):
        q1.enqueue(tenant_id="t1", user_id="u1", kind="scaffold_fullstack", payload={"appName": "C"}, start_worker=False)

    # Cross-tenant isolation enforced
    with pytest.raises(PermissionError):
        q1.get(j1["jobId"], tenant_id="t2", user_id="u2")

    # Simulated restart marks queued/running jobs as interrupted
    q2 = DurableJobQueue(root=tmp_path / "q", max_concurrent=1, max_active_per_owner=2)
    rec = q2.get(j1["jobId"], tenant_id="t1", user_id="u1")
    assert rec is not None
    assert rec["status"] == "interrupted"

    # Cancel immutability
    j3 = q2.enqueue(tenant_id="t1", user_id="u1", kind="verify_visual", payload={"html": "<html></html>"}, start_worker=False)
    cancelled = q2.cancel(j3["jobId"], tenant_id="t1", user_id="u1")
    assert cancelled["status"] == "cancelled"


def test_deploy_adapters_are_honest_dry_run_only() -> None:
    providers = list_deploy_providers()
    ids = {p["id"] for p in providers}
    assert ids == {"cloudflare-pages", "vercel", "github-pr"}
    assert all(p["dryRunReady"] is True for p in providers)

    manifest = build_deploy_manifest(
        target="cloudflare-pages",
        project_id="lbef-portal",
        files=[{"path": "index.html", "size_bytes": 1200}, {"path": "src/App.tsx", "size_bytes": 900}],
    )
    assert manifest["mode"] == "dry_run"
    assert manifest["liveDeployExecuted"] is False
    assert len(manifest["bundleSha256"]) == 16
    assert manifest["fileCount"] == 2
