import pytest
from pathlib import Path
from hinaa_api.tools.git_tools import (
    handle_git_status,
    handle_git_log,
    handle_git_diff,
    handle_git_branch,
    verify_git_push_safety,
)
from hinaa_api.security.action_approvals import ActionApprovalGate, ToolRiskLevel


def test_git_status_current_repo():
    res = handle_git_status()
    assert res["ok"] is True
    assert isinstance(res["branch"], str)
    assert len(res["branch"]) > 0
    assert "staged" in res
    assert "unstaged" in res
    assert "untracked" in res


def test_git_log_retrieval():
    res = handle_git_log(max_count=5)
    assert res["ok"] is True
    assert res["count"] > 0
    assert len(res["commits"]) > 0
    first = res["commits"][0]
    assert "hash" in first
    assert "author" in first
    assert "message" in first


def test_git_diff_retrieval():
    res = handle_git_diff(staged=False)
    assert res["ok"] is True
    assert "diff" in res
    assert "files_changed" in res


def test_git_push_safety_enforcement():
    # Dangerous pushes MUST raise PermissionError
    with pytest.raises(PermissionError, match="Force-pushing"):
        verify_git_push_safety("git push --force origin feat")

    with pytest.raises(PermissionError, match="Force-pushing"):
        verify_git_push_safety("git push -f origin feat")

    with pytest.raises(PermissionError, match="Direct push to primary branch"):
        verify_git_push_safety("git push origin main")

    with pytest.raises(PermissionError, match="Direct push to primary branch"):
        verify_git_push_safety("git push origin master")

    # Safe branch pushes must pass without exception
    verify_git_push_safety("git push origin feature/workstream-g")
    verify_git_push_safety("git status")


def test_git_approval_risk_levels():
    gate = ActionApprovalGate()
    # git_commit MUST be DANGEROUS requiring human approval
    assert gate.classify_risk("git_commit", {"message": "feat: test"}) == ToolRiskLevel.DANGEROUS
    
    # Read-only git actions MUST be SAFE
    assert gate.classify_risk("git_status", {}) == ToolRiskLevel.SAFE
    assert gate.classify_risk("git_diff", {}) == ToolRiskLevel.SAFE
    assert gate.classify_risk("git_log", {}) == ToolRiskLevel.SAFE
    assert gate.classify_risk("git_branch", {}) == ToolRiskLevel.SAFE
