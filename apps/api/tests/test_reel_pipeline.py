"""Phase 15: Tests for Reel Pipeline Stability and Quality Controls."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
import pytest
from starlette.testclient import TestClient

from hinaa_api.main import create_app
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.multimodal.reel_pipeline import (
    ReelPipelineManager,
    get_reel_pipeline_manager,
)


@pytest.fixture
def temp_workspace():
    tmp = tempfile.mkdtemp(prefix="hina_test_reel_")
    yield Path(tmp)
    shutil.rmtree(tmp, ignore_errors=True)


def test_reel_pipeline_queue_and_bounds(temp_workspace: Path):
    mgr = ReelPipelineManager(workspace_root=str(temp_workspace))

    # Test duration clamping & vertical 9:16
    job = mgr.queue_job(
        reel_name="Cyberpunk Typography",
        html_content="<div class='text-4xl'>HINA Reel</div>",
        duration=1,  # Should clamp to 3
        aspect_ratio="9:16",
    )
    assert job.status == "queued"
    assert job.duration_seconds == 3
    assert job.width == 1080
    assert job.height == 1920
    assert Path(job.html_path).exists()

    # Test horizontal 16:9 & high duration clamp
    job2 = mgr.queue_job(
        reel_name="Horizontal Cinematic",
        html_content="<div>Landscape</div>",
        duration=999,  # Should clamp to 60
        aspect_ratio="16:9",
    )
    assert job2.duration_seconds == 60
    assert job2.width == 1920
    assert job2.height == 1080


def test_reel_pipeline_execution_and_fallback(temp_workspace: Path):
    mgr = ReelPipelineManager(workspace_root=str(temp_workspace))
    job = mgr.queue_job(
        reel_name="FallbackTest",
        html_content="<h1>Kinetic Text</h1>",
        duration=5,
    )

    # In headless test environments without full display/ffmpeg, it gracefully degrades to fallback_ready
    res = mgr.execute_job(job.job_id)
    assert res["ok"] is True
    assert res["status"] in ("completed", "fallback_ready")
    assert "/v1/reels/FallbackTest.html" in res["html_url"]

    # Quality check for missing MP4 when only fallback is available
    validation = mgr.validate_reel_quality(job.job_id)
    if res["status"] == "fallback_ready":
        assert validation["passed"] is False


def test_reel_pipeline_api_endpoints(temp_workspace: Path):
    app = create_app()
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    # 1. Queue job
    res_queue = client.post(
        "/v1/reels/jobs",
        json={"reel_name": "API Reel", "html_content": "<div id='reel'>Title</div>", "duration": 10},
        headers=headers,
    )
    assert res_queue.status_code == 200
    job_data = res_queue.json()["job"]
    job_id = job_data["job_id"]
    assert job_data["status"] == "queued"

    # 2. List jobs
    res_list = client.get("/v1/reels/jobs", headers=headers)
    assert res_list.status_code == 200
    assert any(j["job_id"] == job_id for j in res_list.json()["jobs"])

    # 3. Get job status
    res_status = client.get(f"/v1/reels/jobs/{job_id}", headers=headers)
    assert res_status.status_code == 200
    assert res_status.json()["job"]["job_id"] == job_id

    # 4. Execute job
    res_exec = client.post(f"/v1/reels/jobs/{job_id}/execute", headers=headers)
    assert res_exec.status_code == 200
    assert res_exec.json()["ok"] is True
