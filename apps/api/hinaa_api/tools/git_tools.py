"""Native Git Tools Primitive (Workstream G2).

Safe, robust local git version control tools:
- git_status: Working tree status, staged/unstaged changes, current branch
- git_diff: Unified diffs of staged or unstaged changes
- git_log: Recent commit history
- git_branch: Branch listing and branch creation
- git_commit: Commit changes (Requires DANGEROUS human approval gate)
- Safety Gate: Strictly blocks push to main/master or force-push
"""
from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path
from typing import Any

logger = logging.getLogger("hinaa.tools.git")


def _get_repo_root(cwd: str | None = None) -> Path:
    from ..agent.react_runner import get_workspace_root
    return Path(cwd or get_workspace_root()).resolve()


def handle_git_status(cwd: str | None = None) -> dict[str, Any]:
    """Inspect current git repository status."""
    root = _get_repo_root(cwd)
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain=v1", "-b"],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        lines = proc.stdout.splitlines()
        branch_line = lines[0] if lines else "## unknown"
        branch_match = re.search(r"##\s+([^.\s]+)", branch_line)
        branch = branch_match.group(1) if branch_match else "unknown"

        staged: list[str] = []
        unstaged: list[str] = []
        untracked: list[str] = []

        for line in lines[1:]:
            if len(line) < 3:
                continue
            x, y, path = line[0], line[1], line[3:].strip()
            if x != " " and x != "?":
                staged.append(path)
            if y != " " and y != "?":
                unstaged.append(path)
            if x == "?" and y == "?":
                untracked.append(path)

        return {
            "ok": True,
            "branch": branch,
            "is_clean": len(lines) <= 1,
            "staged": staged,
            "unstaged": unstaged,
            "untracked": untracked,
            "raw_status": proc.stdout,
        }
    except Exception as exc:
        logger.error("git_status error: %s", exc)
        return {"ok": False, "error": str(exc)}


def handle_git_diff(staged: bool = False, file_path: str | None = None, cwd: str | None = None) -> dict[str, Any]:
    """Retrieve unified diff for staged or unstaged changes."""
    root = _get_repo_root(cwd)
    cmd = ["git", "diff"]
    if staged:
        cmd.append("--cached")
    if file_path:
        cmd.extend(["--", file_path])

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        diff_text = proc.stdout
        files_changed = re.findall(r"^diff --git a/(.*?) b/", diff_text, re.MULTILINE)

        return {
            "ok": True,
            "staged": staged,
            "files_changed": files_changed,
            "diff": diff_text[:15000],  # Clamp output to prevent buffer blowup
            "truncated": len(diff_text) > 15000,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def handle_git_log(max_count: int = 10, cwd: str | None = None) -> dict[str, Any]:
    """Retrieve recent git commit history."""
    root = _get_repo_root(cwd)
    clamped_count = max(1, min(max_count, 30))
    cmd = ["git", "log", f"-n{clamped_count}", "--pretty=format:%H|%an|%ad|%s", "--date=short"]

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        commits: list[dict[str, str]] = []
        for line in proc.stdout.splitlines():
            parts = line.split("|", 3)
            if len(parts) == 4:
                commits.append({
                    "hash": parts[0][:8],
                    "full_hash": parts[0],
                    "author": parts[1],
                    "date": parts[2],
                    "message": parts[3],
                })

        return {
            "ok": True,
            "count": len(commits),
            "commits": commits,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def handle_git_branch(branch_name: str | None = None, cwd: str | None = None) -> dict[str, Any]:
    """List local branches or create a new branch."""
    root = _get_repo_root(cwd)
    try:
        if branch_name:
            clean_name = re.sub(r"[^A-Za-z0-9_\-\/]", "", branch_name)
            # Create and switch to new branch
            subprocess.run(
                ["git", "checkout", "-b", clean_name],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=True,
                timeout=15,
            )
            return {"ok": True, "action": "created", "branch": clean_name}

        proc = subprocess.run(
            ["git", "branch", "--list"],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        branches = [b.strip().replace("* ", "") for b in proc.stdout.splitlines() if b.strip()]
        current = next((b[2:].strip() for b in proc.stdout.splitlines() if b.startswith("* ")), "unknown")
        return {"ok": True, "action": "list", "current": current, "branches": branches}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def handle_git_commit(
    message: str,
    files: list[str] | None = None,
    cwd: str | None = None,
) -> dict[str, Any]:
    """Stage and commit changes locally. (Requires DANGEROUS human approval gate)."""
    root = _get_repo_root(cwd)
    if not message.strip():
        return {"ok": False, "error": "Commit message cannot be empty."}

    try:
        # 1. Stage requested files or all modified files
        if files:
            for f in files:
                subprocess.run(["git", "add", f], cwd=str(root), check=True, timeout=15)
        else:
            subprocess.run(["git", "add", "-u"], cwd=str(root), check=True, timeout=15)

        # 2. Execute commit
        proc = subprocess.run(
            ["git", "commit", "-m", message.strip()],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        )

        commit_match = re.search(r"\[([^\s\]]+)\s+([0-9a-fA-F]+)\]", proc.stdout)
        commit_hash = commit_match.group(2) if commit_match else "unknown"

        return {
            "ok": True,
            "commit_hash": commit_hash,
            "message": message.strip(),
            "output": proc.stdout,
        }
    except subprocess.CalledProcessError as err:
        return {"ok": False, "error": err.stderr or err.stdout or str(err)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def verify_git_push_safety(command: str) -> None:
    """Strict policy enforcement: Never push to main/master; Never force-push."""
    lower = command.lower()
    if "push" in lower:
        if "--force" in lower or "-f" in lower:
            raise PermissionError("SECURITY POLICY VIOLATION: Force-pushing (--force / -f) is strictly prohibited.")
        if " origin main" in lower or " origin master" in lower or "push main" in lower or "push master" in lower:
            raise PermissionError("SECURITY POLICY VIOLATION: Direct push to primary branch (main/master) is strictly prohibited.")
