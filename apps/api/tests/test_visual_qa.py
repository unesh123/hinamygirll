"""Phase 16: Tests for Visual Verification and Artifact QA Engine."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
import pytest
from starlette.testclient import TestClient

from hinaa_api.main import create_app
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.multimodal.visual_qa import (
    VisualVerificationEngine,
    get_visual_qa_engine,
)


@pytest.fixture
def temp_workspace():
    tmp = tempfile.mkdtemp(prefix="hina_test_qa_")
    yield Path(tmp)
    shutil.rmtree(tmp, ignore_errors=True)


def test_html_visual_audit(temp_workspace: Path):
    engine = VisualVerificationEngine(workspace_root=str(temp_workspace))

    # 1. Blank markup test
    blank_res = engine.audit_html_content("<div></div>", target_name="blank_page")
    assert blank_res.blank_screen_detected is True
    assert blank_res.passed is False
    assert blank_res.score < 50

    # 2. Rich responsive markup test
    rich_html = """<!DOCTYPE html>
    <html>
      <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Showcase</title>
      </head>
      <body>
        <main class="max-w-4xl mx-auto p-4">
          <h1>Product Launch</h1>
          <p>Autonomous AI features ready for production deployment.</p>
        </main>
      </body>
    </html>"""
    rich_res = engine.audit_html_content(rich_html, target_name="rich_page")
    assert rich_res.blank_screen_detected is False
    assert rich_res.passed is True
    assert rich_res.score >= 90


def test_document_artifact_audit(temp_workspace: Path):
    engine = VisualVerificationEngine(workspace_root=str(temp_workspace))

    # 1. Non-existent file
    missing_res = engine.audit_document_artifact("missing_doc.md")
    assert missing_res.passed is False
    assert missing_res.score == 0

    # 2. Valid markdown document
    doc_path = temp_workspace / "spec.md"
    doc_path.write_text("# Project Specification\n\n## Overview\nThis document outlines requirements.", encoding="utf-8")
    doc_res = engine.audit_document_artifact("spec.md")
    assert doc_res.passed is True
    assert doc_res.blank_screen_detected is False
    assert doc_res.score == 100


def test_visual_qa_api_endpoints(temp_workspace: Path):
    app = create_app()
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    # 1. Verify visual HTML endpoint
    res_vis = client.post(
        "/v1/qa/visual-verify",
        json={
            "html_content": "<!DOCTYPE html><html><head><meta name='viewport' content='width=device-width'></head><body><h1>Verified Artifact</h1><p>Visual testing passed.</p></body></html>",
            "target_name": "API Preview",
        },
        headers=headers,
    )
    assert res_vis.status_code == 200
    report = res_vis.json()["report"]
    assert report["passed"] is True
    assert report["score"] >= 80

    # 2. List reports
    res_list = client.get("/v1/qa/reports", headers=headers)
    assert res_list.status_code == 200
    assert len(res_list.json()["reports"]) >= 1
