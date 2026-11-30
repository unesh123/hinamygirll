"""Tests for P27 gated git write tools, approval gate enforcement, and destructive command refusal."""

from __future__ import annotations

import asyncio
import secrets
import subprocess
from pathlib import Path

import pytest

from hinaa_api.errors import HinaaError
from hinaa_api.harness.loop_tools import validate_action
from hinaa_api.harness.tool_surface import build_surface
from hinaa_api.security.action_approvals import ActionApprovalGate
from hinaa_api.tools import policy
from hinaa_api.tools.git_write import (
    GitBranchParams,
    GitCommitParams,
    GitDiffStatParams,
    GitPushParams,
    _git_branch_sync,
    _git_commit_sync,
    _git_diff_stat_sync,
    _git_push_sync,
    validate_git_operation_safety,
)


def _init_temp_git_repo(repo: Path) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "hina-test@example.com"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.name", "Hina Test"], cwd=str(repo), check=True)
    (repo / "README.md").write_text("# Init\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "chore: initial commit"], cwd=str(repo), check=True, capture_output=True)
    return repo


def test_git_branch_diff_stat_and_commit_in_scratch_repo(tmp_path: Path) -> None:
    repo = _init_temp_git_repo(tmp_path / "scratch_repo")

    br = _git_branch_sync(GitBranchParams(branch_name="feat/p27-scratch", workspace_root=str(repo)))
    assert br["status"] == "success"
    assert br["branch"] == "feat/p27-scratch"

    (repo / "README.md").write_text("# Updated in P27\n", encoding="utf-8")
    (repo / "notes.txt").write_text("hello git_write\n", encoding="utf-8")

    diff_res = _git_diff_stat_sync(GitDiffStatParams(workspace_root=str(repo)))
    assert diff_res["status"] == "success"
    assert "README.md" in diff_res["diff_stat"]

    commit_res = _git_commit_sync(
        GitCommitParams(
            message="feat: update readme and add notes",
            files=["README.md", "notes.txt"],
            workspace_root=str(repo),
        )
    )
    assert commit_res["status"] == "success"
    assert commit_res["commit_hash"] and commit_res["commit_hash"] != "unknown"
    assert "README.md" in commit_res["diff_stat"]


@pytest.mark.parametrize(
    "op,kwargs",
    [
        ("git_commit", {"message": "bad", "amend": True, "confirmed": True}),
        ("git_commit", {"message": "--amend oops", "confirmed": True}),
        ("git_push", {"branch": "feat/ok", "force": True, "confirmed": True}),
        ("git_push", {"branch": "+feat/ok", "confirmed": True}),
        ("git_push", {"branch": "main", "confirmed": True}),
        ("git_push", {"branch": "master", "confirmed": True}),
        ("git_push", {"branch": "feat/ok --force", "confirmed": True}),
        ("git_push", {"branch": "feat/ok -f", "confirmed": True}),
        ("git_branch", {"branch_name": "reset --hard HEAD", "confirmed": True}),
        ("git_branch", {"branch_name": "clean -fd", "confirmed": True}),
        ("git_branch", {"branch_name": "rebase main", "confirmed": True}),
    ],
)
def test_destructive_git_ops_unconditionally_rejected_even_with_approval(op: str, kwargs: dict) -> None:
    with pytest.raises(HinaaError) as exc_info:
        policy.check_arguments(op, kwargs)
    assert exc_info.value.status_code == 403

    with pytest.raises(HinaaError):
        validate_git_operation_safety(op, args=kwargs, command_text=" ".join(str(v) for v in kwargs.values()))


def test_git_push_requires_explicit_approval_and_consumes_challenge(tmp_path: Path) -> None:
    repo = _init_temp_git_repo(tmp_path / "push_repo")
    called = False

    def fake_runner(cmd: list[str], root: Path):
        nonlocal called
        called = True
        return {"status": "success", "ok": True, "cmd": cmd, "root": str(root)}

    # Unapproved push must fail BEFORE invoking runner
    with pytest.raises(HinaaError) as exc_info:
        _git_push_sync(
            GitPushParams(branch="feat/p27-approved", workspace_root=str(repo), confirmed=False),
            runner=fake_runner,
        )
    assert exc_info.value.code == "TOOL_CONFIRMATION_REQUIRED"
    assert called is False

    # Approved challenge consumed through ActionApprovalGate succeeds once and rejects replay
    db_file = tmp_path / "approvals.db"
    gate = ActionApprovalGate(db_path=db_file, signing_key=secrets.token_bytes(32))
    params_digest_target = {"remote": "origin", "branch": "feat/p27-approved"}

    async def _approve() -> str:
        task = asyncio.create_task(
            gate.request_approval(
                "git_push",
                params_digest_target,
                tenant_id="default",
                actor_id="owner",
                device_id="local",
                timeout_seconds=10.0,
            )
        )
        await asyncio.sleep(0.05)
        cid = gate.list_pending(tenant_id="default")[0]["challenge_id"]
        gate.resolve_challenge(cid, approved=True, tenant_id="default")
        await task
        return cid

    cid = asyncio.run(_approve())
    res = _git_push_sync(
        GitPushParams(
            remote="origin",
            branch="feat/p27-approved",
            approval_challenge_id=cid,
            workspace_root=str(repo),
        ),
        gate=gate,
        runner=fake_runner,
    )
    assert res["status"] == "success"
    assert called is True

    # Replay attempt must fail
    with pytest.raises(HinaaError):
        _git_push_sync(
            GitPushParams(
                remote="origin",
                branch="feat/p27-approved",
                approval_challenge_id=cid,
                workspace_root=str(repo),
            ),
            gate=gate,
            runner=fake_runner,
        )


def test_git_write_tools_on_runtime_a_surface_and_rejected_when_unwired() -> None:
    surface = {s.name: s for s in build_surface()}
    for name in ("git_diff_stat", "git_branch", "git_commit", "git_push"):
        assert name in surface

    spec, parsed, err = validate_action(
        {"type": "git_commit", "message": "feat: test", "confirm": True},
        surface=surface,
    )
    assert err is None and spec is not None and parsed is not None
    assert surface["git_diff_stat"].risk_tier == 0
    assert surface["git_push"].risk_tier >= 3
    assert surface["git_push"].requires_confirmation is True

    unwired = {s.name: s for s in build_surface(enabled={"read_file"})}
    bad_spec, _, bad_err = validate_action(
        {"type": "git_push", "branch": "feat/x", "confirm": True},
        surface=unwired,
    )
    assert bad_spec is None and bad_err and "unknown action type" in bad_err
