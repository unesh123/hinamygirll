"""Phase 26: Tests for Safe Tool Acquisition & Typosquatting Defense Engine."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
import pytest
from starlette.testclient import TestClient

from hinaa_api.main import create_app
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.cognitive.safe_tool_acquisition import (
    TyposquattingDetector,
    SafeToolAcquisitionManager,
    get_tool_acquisition_manager,
)


@pytest.fixture
def temp_workspace():
    tmp = tempfile.mkdtemp(prefix="hina_test_acquire_")
    yield Path(tmp)
    shutil.rmtree(tmp, ignore_errors=True)


def test_typosquatting_detection():
    # 1. Exact match with trusted packages
    res_req = TyposquattingDetector.evaluate("requests")
    assert res_req.is_safe is True
    assert res_req.risk_level == "SAFE"

    # 2. Typosquatting single character swap/typo
    res_typo1 = TyposquattingDetector.evaluate("reqeusts")
    assert res_typo1.is_safe is False
    assert res_typo1.risk_level == "HIGH_RISK"
    assert res_typo1.matched_target == "requests"
    assert res_typo1.distance == 2

    # Character deletion (distance 1)
    res_del = TyposquattingDetector.evaluate("requsts")
    assert res_del.is_safe is False
    assert res_del.risk_level == "HIGH_RISK"
    assert res_del.distance == 1

    # 3. Addition of character
    res_typo2 = TyposquattingDetector.evaluate("fastapii")
    assert res_typo2.is_safe is False
    assert res_typo2.risk_level == "HIGH_RISK"
    assert res_typo2.matched_target == "fastapi"

    # 4. Legitimate unrelated package
    res_safe = TyposquattingDetector.evaluate("enterprise-internal-sdk")
    assert res_safe.is_safe is True
    assert res_safe.risk_level == "SAFE"


def test_tool_acquisition_lifecycle(temp_workspace: Path):
    mgr = SafeToolAcquisitionManager(workspace_root=str(temp_workspace))

    # Request legitimate package
    req_safe = mgr.request_tool("jinja2")
    assert req_safe.status == "pending"
    assert req_safe.risk_level == "SAFE"

    # Approve and install in sandbox
    res_install = mgr.approve_and_install(req_safe.request_id, sandbox_path="test_sandbox")
    assert res_install["ok"] is True
    assert res_install["status"] == "installed"
    manifest = temp_workspace / "test_sandbox" / "installed_tools.txt"
    assert manifest.exists()
    assert "jinja2==acquired" in manifest.read_text(encoding="utf-8")

    # Request high risk package
    req_mal = mgr.request_tool("reqeusts")
    assert req_mal.status == "blocked"
    assert req_mal.risk_level == "HIGH_RISK"

    # Attempting to approve blocked package raises PermissionError
    with pytest.raises(PermissionError):
        mgr.approve_and_install(req_mal.request_id)


def test_safe_tool_acquisition_api_endpoints(temp_workspace: Path):
    app = create_app()
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    # 1. Typosquat check endpoint
    res_check = client.post(
        "/v1/tools/typosquat/check",
        json={"package_name": "flsak"},
        headers=headers,
    )
    assert res_check.status_code == 200
    check_data = res_check.json()
    assert check_data["check"]["risk_level"] == "HIGH_RISK"
    assert check_data["check"]["matched_target"] == "flask"

    # 2. Request acquisition
    res_req = client.post(
        "/v1/tools/acquire/request",
        json={"package_name": "pytest", "requested_by": "qa_agent"},
        headers=headers,
    )
    assert res_req.status_code == 200
    req_id = res_req.json()["request"]["request_id"]

    # 3. List requests
    res_list = client.get("/v1/tools/acquire/requests", headers=headers)
    assert res_list.status_code == 200
    assert any(r["request_id"] == req_id for r in res_list.json()["requests"])

    # 4. Approve acquisition
    res_appr = client.post(
        "/v1/tools/acquire/approve",
        json={"request_id": req_id},
        headers=headers,
    )
    assert res_appr.status_code == 200
    assert res_appr.json()["result"]["status"] == "installed"
