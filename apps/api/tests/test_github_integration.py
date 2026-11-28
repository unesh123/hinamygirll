import shutil
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from hinaa_api.cognitive.github_integration import (
    GitHubIntegrationEngine,
    get_github_integration,
)
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app


def test_pr_auto_generation_and_diff_review():
    temp_dir = tempfile.mkdtemp()
    try:
        # Create a mock task dir
        task_id = "task_gh_01"
        task_p = Path(temp_dir) / ".hina" / "tasks" / task_id
        task_p.mkdir(parents=True, exist_ok=True)

        (task_p / "PLAN.md").write_text(
            "# Autonomous Task Plan: Enhance Router Security\n\n"
            "## Milestone Roadmap\n"
            "1. [x] **Add origin checks**\n"
            "2. [x] **Add rate limiter**\n",
            encoding="utf-8",
        )
        (task_p / "PROGRESS.md").write_text(
            "All unit and integration tests passed.\n", encoding="utf-8"
        )
        (task_p / "DECISIONS.md").write_text(
            "- Enforce HTTPS only in production.\n", encoding="utf-8"
        )

        engine = GitHubIntegrationEngine(workspace_root=temp_dir)

        # 1. Generate PR draft
        pr = engine.generate_pr_draft_from_task(task_id=task_id, base_branch="main")
        assert "Enhance Router Security" in pr.title
        assert "task_gh_01" in pr.body
        assert pr.head_branch == "hina/task_gh_01"
        assert pr.base_branch == "main"
        assert len(pr.milestones_included) == 2

        # 2. Analyze clean diff
        clean_diff = """--- a/router.py\n+++ b/router.py\n@@ -1,3 +1,4 @@\n def route():\n+    check_origin()\n     return True\n"""
        rev_clean = engine.analyze_pr_diff(clean_diff)
        assert rev_clean["verdict"] == "APPROVED"
        assert rev_clean["findings_count"] == 0

        # 3. Analyze dirty diff with secret leak
        dirty_diff = """--- a/config.py\n+++ b/config.py\n@@ -1,2 +1,3 @@\n+api_key = 'sk-1234567890abcdef'\n"""
        rev_dirty = engine.analyze_pr_diff(dirty_diff)
        assert rev_dirty["verdict"] == "CHANGES_REQUESTED"
        assert rev_dirty["findings_count"] >= 1
        assert any(f["severity"] == "CRITICAL" for f in rev_dirty["findings"])
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_ci_check_runs_evaluation():
    engine = GitHubIntegrationEngine()

    # Success case
    runs_ok = [
        {"name": "pytest", "status": "completed", "conclusion": "success"},
        {"name": "lint", "status": "completed", "conclusion": "success"},
    ]
    st_ok = engine.evaluate_ci_check_runs(runs_ok)
    assert st_ok.status == "success"
    assert st_ok.passed_checks == 2

    # Failure case
    runs_fail = [
        {"name": "pytest", "status": "completed", "conclusion": "failure"},
        {"name": "lint", "status": "completed", "conclusion": "success"},
    ]
    st_fail = engine.evaluate_ci_check_runs(runs_fail)
    assert st_fail.status == "failure"
    assert st_fail.failed_checks == 1


def test_github_api_endpoints():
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
    r_unauth = client.post("/v1/github/pr/review", json={"diff": ""})
    assert r_unauth.status_code == 401

    # 2. Review diff via POST /v1/github/pr/review
    sample_diff = "+++ b/file.py\n+print('hello')\n"
    r_rev = client.post(
        "/v1/github/pr/review",
        headers=headers,
        json={"diff": sample_diff},
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["review"]["verdict"] == "APPROVED"

    # 3. Evaluate CI via POST /v1/github/ci/evaluate
    r_ci = client.post(
        "/v1/github/ci/evaluate",
        headers=headers,
        json={
            "check_runs": [
                {"name": "build", "status": "completed", "conclusion": "success"}
            ]
        },
    )
    assert r_ci.status_code == 200
    assert r_ci.json()["ci"]["status"] == "success"
