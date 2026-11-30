"""Gated git write tools reusing git_tools, git_worktrees, and ActionApprovalGate (P27)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..errors import HinaaError
from ..harness.git_worktrees import GitWorktreeManager, get_worktree_manager
from .git_tools import handle_git_branch, verify_git_push_safety
from .registry import RiskTier, ToolDefinition, ToolEffect, registry

_VALID_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/\-]{0,119}$")
_VALID_REMOTE_RE = re.compile(r"^[A-Za-z0-9._\-]{1,64}$")

_FORBIDDEN_GIT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?:^|\s)--hard(?:\s|$)", re.IGNORECASE), "git reset --hard is strictly prohibited"),
    (re.compile(r"\breset\b.*--hard", re.IGNORECASE), "git reset --hard is strictly prohibited"),
    (re.compile(r"\bclean\b.*(?:-[a-zA-Z]*[fd]|--force)", re.IGNORECASE), "git clean -fd / --force is strictly prohibited"),
    (re.compile(r"(?:^|\s)--amend(?:\s|$)", re.IGNORECASE), "git commit --amend is strictly prohibited"),
    (re.compile(r"\brebase\b", re.IGNORECASE), "git rebase is strictly prohibited"),
    (re.compile(r"(?:^|\s)(?:--force|-f|--force-with-lease)(?:\s|$)", re.IGNORECASE), "force-push / --force is strictly prohibited"),
)


def validate_git_operation_safety(
    operation: str,
    *,
    args: dict[str, Any] | None = None,
    command_text: str | None = None,
) -> None:
    """Unconditionally reject destructive git ops (reset --hard, clean -fd, --amend, rebase, force/+ push)."""
    params = args or {}
    if params.get("amend") or params.get("force") or params.get("hard") or params.get("rebase"):
        raise HinaaError(
            "GIT_DESTRUCTIVE_OP_BLOCKED",
            f"Forbidden destructive git flag in {operation}: --amend / --force / --hard / rebase are never allowed.",
            403,
            False,
        )

    texts: list[str] = []
    if command_text:
        texts.append(str(command_text))
    for val in params.values():
        if isinstance(val, str):
            texts.append(val)
        elif isinstance(val, list):
            texts.extend(str(item) for item in val)

    joined = " ".join(texts)
    for pattern, reason in _FORBIDDEN_GIT_PATTERNS:
        if pattern.search(joined):
            raise HinaaError("GIT_DESTRUCTIVE_OP_BLOCKED", reason, 403, False)

    op = operation.lower().strip()
    if op == "git_push":
        branch_or_ref = str(params.get("refspec") or params.get("branch") or "").strip()
        if branch_or_ref.startswith("+") or ":+" in branch_or_ref:
            raise HinaaError(
                "GIT_FORCE_PUSH_BLOCKED",
                "Force refspec ('+' prefix) is strictly prohibited on git_push.",
                403,
                False,
            )
        remote = str(params.get("remote") or "origin").strip()
        cmd_preview = f"git push {remote} {branch_or_ref}".strip()
        try:
            verify_git_push_safety(cmd_preview)
        except PermissionError as exc:
            raise HinaaError("GIT_PUSH_POLICY_BLOCKED", str(exc), 403, False) from exc
        target_leaf = branch_or_ref.split(":")[-1].strip().lower()
        if target_leaf in ("main", "master", "refs/heads/main", "refs/heads/master"):
            raise HinaaError(
                "GIT_PUSH_POLICY_BLOCKED",
                "Direct push to main/master is strictly prohibited.",
                403,
                False,
            )


def _resolve_repo_root(workspace_root: str | None = None, worktree_subagent_id: str | None = None) -> Path:
    mgr = get_worktree_manager(workspace_root=workspace_root) if workspace_root is None else GitWorktreeManager(workspace_root=workspace_root)
    if worktree_subagent_id:
        wt = mgr.get_worktree(worktree_subagent_id)
        if wt is None:
            clean_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", worktree_subagent_id.strip()) or "subagent"
            existing_dir = Path(mgr.worktrees_root) / clean_id
            if existing_dir.exists() and (existing_dir / ".git").exists():
                return existing_dir.resolve()
            wt = mgr.create_worktree(subagent_id=worktree_subagent_id)
        return Path(wt.worktree_path).resolve()
    return Path(mgr.workspace_root).resolve()


class GitDiffStatParams(BaseModel):
    model_config = ConfigDict(extra="allow")

    staged: bool = Field(False, description="Show diff --stat for staged changes (--cached).")
    base_ref: str | None = Field(None, max_length=120, description="Optional base ref/commit to compare against.")
    workspace_root: str | None = Field(None, max_length=500)
    worktree_subagent_id: str | None = Field(None, max_length=120)


class GitBranchParams(BaseModel):
    model_config = ConfigDict(extra="allow")

    branch_name: str | None = Field(None, max_length=120, description="New branch name to create and checkout; omit to list branches.")
    workspace_root: str | None = Field(None, max_length=500)
    worktree_subagent_id: str | None = Field(None, max_length=120)


class GitCommitParams(BaseModel):
    model_config = ConfigDict(extra="allow")

    message: str = Field(..., min_length=1, max_length=500, description="Commit message.")
    files: list[str] | None = Field(None, description="Relative file paths to stage; omit to stage modified tracked files.")
    include_untracked: bool = Field(False, description="When files omitted, include untracked files via git add -A.")
    amend: bool = Field(False, description="Forbidden; commits with amend=True are rejected.")
    workspace_root: str | None = Field(None, max_length=500)
    worktree_subagent_id: str | None = Field(None, max_length=120)


class GitPushParams(BaseModel):
    model_config = ConfigDict(extra="allow")

    remote: str = Field("origin", max_length=64, description="Git remote name (default origin).")
    branch: str = Field(..., min_length=1, max_length=120, description="Target non-main feature branch to push.")
    confirmed: bool = Field(False, description="Explicit human confirmation required for git_push.")
    approval_challenge_id: str | None = Field(None, max_length=120)
    tenant_id: str = Field("default", max_length=120)
    force: bool = Field(False, description="Forbidden; force pushes are rejected even with approval.")
    workspace_root: str | None = Field(None, max_length=500)


def _git_diff_stat_sync(params: GitDiffStatParams) -> dict[str, Any]:
    validate_git_operation_safety("git_diff_stat", args=params.model_dump())
    root = _resolve_repo_root(params.workspace_root, params.worktree_subagent_id)
    cmd = ["git", "diff", "--stat"]
    if params.staged:
        cmd.append("--cached")
    if params.base_ref:
        clean_ref = params.base_ref.strip()
        if clean_ref.startswith("-") or not re.match(r"^[A-Za-z0-9._/\-~^]+$", clean_ref):
            raise HinaaError("GIT_INVALID_REF", f"Invalid base_ref: {params.base_ref}", 400, False)
        cmd.append(clean_ref)
    proc = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, timeout=20, check=False)
    if proc.returncode != 0:
        return {"status": "error", "ok": False, "error": proc.stderr.strip() or proc.stdout.strip()}
    return {
        "status": "success",
        "ok": True,
        "staged": params.staged,
        "workspace": str(root),
        "diff_stat": proc.stdout.strip(),
    }


def _git_branch_sync(params: GitBranchParams) -> dict[str, Any]:
    validate_git_operation_safety("git_branch", args=params.model_dump())
    root = _resolve_repo_root(params.workspace_root, params.worktree_subagent_id)
    if params.branch_name is not None:
        raw = params.branch_name.strip()
        if not raw or not _VALID_BRANCH_RE.match(raw) or ".." in raw or raw.startswith("-"):
            raise HinaaError("GIT_INVALID_BRANCH", f"Invalid branch name: {params.branch_name!r}", 400, False)
        res = handle_git_branch(branch_name=raw, cwd=str(root))
    else:
        res = handle_git_branch(branch_name=None, cwd=str(root))
    if not res.get("ok"):
        return {"status": "error", **res}
    return {"status": "success", "workspace": str(root), **res}


def _git_commit_sync(params: GitCommitParams) -> dict[str, Any]:
    validate_git_operation_safety("git_commit", args=params.model_dump())
    root = _resolve_repo_root(params.workspace_root, params.worktree_subagent_id)
    msg = (params.message or "").strip()
    if not msg:
        return {"status": "error", "ok": False, "error": "Commit message cannot be empty."}

    if params.files:
        safe_files: list[str] = []
        for rel in params.files:
            rel_path = Path(rel)
            if rel_path.is_absolute():
                raise HinaaError("WORKSPACE_ESCAPE", f"Commit file path must be relative: {rel}", 400, False)
            resolved = (root / rel_path).resolve()
            if root not in resolved.parents and resolved != root:
                raise HinaaError("WORKSPACE_ESCAPE", f"Commit file escapes repository root: {rel}", 400, False)
            safe_files.append(str(rel_path).replace("\\", "/"))
        add_proc = subprocess.run(["git", "add", "--", *safe_files], cwd=str(root), capture_output=True, text=True, timeout=20, check=False)
    else:
        flag = "-A" if params.include_untracked else "-u"
        add_proc = subprocess.run(["git", "add", flag], cwd=str(root), capture_output=True, text=True, timeout=20, check=False)

    if add_proc.returncode != 0:
        return {"status": "error", "ok": False, "error": add_proc.stderr.strip() or add_proc.stdout.strip()}

    commit_proc = subprocess.run(
        ["git", "commit", "-m", msg],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    if commit_proc.returncode != 0:
        err_text = (commit_proc.stderr or commit_proc.stdout or "git commit failed").strip()
        return {"status": "error", "ok": False, "error": err_text}

    rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(root), capture_output=True, text=True, timeout=10, check=False)
    commit_hash = rev.stdout.strip() if rev.returncode == 0 else "unknown"
    stat = subprocess.run(["git", "show", "--stat", "--oneline", "HEAD"], cwd=str(root), capture_output=True, text=True, timeout=15, check=False)
    return {
        "status": "success",
        "ok": True,
        "commit_hash": commit_hash,
        "message": msg,
        "workspace": str(root),
        "diff_stat": stat.stdout.strip(),
        "output": commit_proc.stdout.strip(),
    }


def _git_push_sync(params: GitPushParams, *, gate: Any | None = None, runner: Any | None = None) -> dict[str, Any]:
    # 1. Always enforce safety rules FIRST (force / + / main / master refused even if approved)
    validate_git_operation_safety("git_push", args=params.model_dump())

    remote = params.remote.strip()
    branch = params.branch.strip()
    if not _VALID_REMOTE_RE.match(remote):
        raise HinaaError("GIT_INVALID_REMOTE", f"Invalid git remote name: {remote!r}", 400, False)
    if not _VALID_BRANCH_RE.match(branch) or ".." in branch:
        raise HinaaError("GIT_INVALID_BRANCH", f"Invalid git branch name: {branch!r}", 400, False)

    # 2. Enforce explicit human confirmation (never run git push unapproved)
    if params.approval_challenge_id:
        from ..security.action_approvals import get_approval_gate

        active_gate = gate or get_approval_gate()
        ok, msg = active_gate.verify_and_consume(
            params.approval_challenge_id,
            {"remote": remote, "branch": branch},
            tenant_id=params.tenant_id,
        )
        if not ok:
            raise HinaaError("TOOL_CONFIRMATION_REQUIRED", f"git_push challenge rejected: {msg}", 403, False)
    elif not params.confirmed:
        raise HinaaError(
            "TOOL_CONFIRMATION_REQUIRED",
            f"git_push to '{remote}/{branch}' modifies remote state and requires explicit human approval.",
            409,
            True,
        )

    root = _resolve_repo_root(params.workspace_root, None)
    cmd = ["git", "push", remote, branch]
    if runner is not None:
        return runner(cmd, root)
    proc = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, timeout=45, check=False)
    if proc.returncode != 0:
        return {
            "status": "error",
            "ok": False,
            "remote": remote,
            "branch": branch,
            "error": (proc.stderr or proc.stdout or "git push failed").strip(),
        }
    return {
        "status": "success",
        "ok": True,
        "remote": remote,
        "branch": branch,
        "output": (proc.stdout or proc.stderr or "").strip(),
    }


async def git_diff_stat_handler(params: GitDiffStatParams) -> dict[str, Any]:
    return _git_diff_stat_sync(params)


async def git_branch_handler(params: GitBranchParams) -> dict[str, Any]:
    return _git_branch_sync(params)


async def git_commit_handler(params: GitCommitParams) -> dict[str, Any]:
    return _git_commit_sync(params)


async def git_push_handler(params: GitPushParams) -> dict[str, Any]:
    return _git_push_sync(params)


registry.register(
    ToolDefinition(
        name="git_diff_stat",
        display_name="Git Diff Stat",
        description="Inspect working tree or staged git diff --stat summary (read-only).",
        parameters={
            "staged": {"type": "boolean", "description": "Inspect staged changes (--cached --stat)."},
            "base_ref": {"type": "string", "description": "Optional base commit or branch to compare against."},
            "workspace_root": {"type": "string", "description": "Optional repository root override."},
            "worktree_subagent_id": {"type": "string", "description": "Optional isolated worktree subagent id."},
        },
        required_parameters=[],
        is_read_only=True,
        is_concurrency_safe=True,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_0_READ_ONLY,
        risk_level="low",
        tool_effect=ToolEffect.READ,
    ),
    git_diff_stat_handler,
)

registry.register(
    ToolDefinition(
        name="git_branch",
        display_name="Git Branch",
        description="List branches or create and checkout a new local feature branch (trusted workspace).",
        parameters={
            "branch_name": {"type": "string", "description": "New branch name to create; omit to list branches."},
            "workspace_root": {"type": "string", "description": "Optional repository root override."},
            "worktree_subagent_id": {"type": "string", "description": "Optional isolated worktree subagent id."},
        },
        required_parameters=[],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_2_EXTERNAL,
        risk_level="medium",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
    ),
    git_branch_handler,
)

registry.register(
    ToolDefinition(
        name="git_commit",
        display_name="Git Commit",
        description="Stage safe relative paths and create a non-amend local git commit.",
        parameters={
            "message": {"type": "string", "description": "Commit message."},
            "files": {"type": "array", "description": "Optional relative file paths to stage."},
            "include_untracked": {"type": "boolean", "description": "Stage untracked files when files omitted."},
            "workspace_root": {"type": "string", "description": "Optional repository root override."},
            "worktree_subagent_id": {"type": "string", "description": "Optional isolated worktree subagent id."},
        },
        required_parameters=["message"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=False,
        risk_tier=RiskTier.TIER_2_EXTERNAL,
        risk_level="medium",
        tool_effect=ToolEffect.MUTATE_WORKSPACE,
    ),
    git_commit_handler,
)

registry.register(
    ToolDefinition(
        name="git_push",
        display_name="Git Push",
        description="Push a local non-main feature branch to a remote. Requires explicit human approval; refuses force push and main/master.",
        parameters={
            "remote": {"type": "string", "description": "Remote name (default origin)."},
            "branch": {"type": "string", "description": "Feature branch name to push (never main/master or +ref)."},
            "confirmed": {"type": "boolean", "description": "Must have explicit human confirmation."},
            "workspace_root": {"type": "string", "description": "Optional repository root override."},
        },
        required_parameters=["branch"],
        is_read_only=False,
        is_concurrency_safe=False,
        requires_confirmation=True,
        risk_tier=RiskTier.TIER_3_PROCESS,
        risk_level="high",
        tool_effect=ToolEffect.EXTERNAL_NETWORK,
    ),
    git_push_handler,
)
