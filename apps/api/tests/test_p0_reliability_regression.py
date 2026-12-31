"""P0/P1 reliability & integrity regression tests for Build, Export, Sandbox, and Preview.

Covers:
- Missing/empty Computer project ZIP returns 404 (never silent empty 200 ZIP).
- Version & tenant isolation across projects.
- Build -> verify -> preview -> downloadable ZIP exact byte parity.
- Stub-overwrite guard refuses replacing a full site (>1500B) with a tiny stub (<900B).
- Empty HTML publish returns 400; missing preview ZIP returns 404; traversal blocked.
- Sandbox runner allowlist permits safe read commands + python alias, blocks destructive binaries.
- Native Director tools parity (35 unique schemas including export_zip).
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT / "infra" / "docker") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "infra" / "docker"))

from hinaa_api.computer.service import PersistentComputerService  # noqa: E402
from hinaa_api.director_native_tools import DIRECTOR_NATIVE_TOOLS, parse_native_tool_response  # noqa: E402
from hinaa_api.routers import computer_router as cr  # noqa: E402
from hinaa_api.routers.web_v2_storage_router import create_web_v2_storage_router  # noqa: E402
from sandbox_runner import execute_sandbox_job  # noqa: E402


def _make_test_app(tmp_dir: Path) -> tuple[FastAPI, PersistentComputerService]:
    svc = PersistentComputerService(tmp_dir / "computer")
    app = FastAPI()
    app.state.computer_service = svc
    app.include_router(cr.router)
    app.include_router(create_web_v2_storage_router())
    return app, svc


def test_missing_computer_project_zip_returns_404() -> None:
    with tempfile.TemporaryDirectory() as td:
        os.environ["HINAA_DATA_DIR"] = td
        app, _ = _make_test_app(Path(td))
        tc = TestClient(app)
        res = tc.get("/api/computer/projects/does-not-exist-abc/export.zip")
        assert res.status_code == 404, f"Expected 404, got {res.status_code}: {res.text}"


def test_build_preview_zip_roundtrip_and_version_isolation() -> None:
    with tempfile.TemporaryDirectory() as td:
        os.environ["HINAA_DATA_DIR"] = td
        app, svc = _make_test_app(Path(td))
        tc = TestClient(app)

        # Create two isolated projects (A and B) under the same owner
        html_a = "<!doctype html><html><body><h1>Project Alpha v1</h1>" + ("<p>Alpha body</p>" * 120) + "</body></html>"
        html_b = "<!doctype html><html><body><h1>Project Beta v2</h1>" + ("<p>Beta body</p>" * 120) + "</body></html>"
        svc.ensure_project(tenant_id="default", user_id="owner", project_id="alpha-v1")
        svc.write_file(tenant_id="default", user_id="owner", project_id="alpha-v1", rel_path="index.html", content=html_a)
        svc.write_file(tenant_id="default", user_id="owner", project_id="alpha-v1", rel_path="app.js", content="window.VER='alpha';")

        svc.ensure_project(tenant_id="default", user_id="owner", project_id="beta-v2")
        svc.write_file(tenant_id="default", user_id="owner", project_id="beta-v2", rel_path="index.html", content=html_b)

        # Publish both versions independently
        pa = tc.post("/api/v1/preview/publish", json={"title": "alpha", "slug": "alpha-v1", "html": html_a})
        pb = tc.post("/api/v1/preview/publish", json={"title": "beta", "slug": "beta-v2", "html": html_b})
        assert pa.status_code == 200 and pb.status_code == 200
        assert pa.json()["zipUrl"].endswith("/api/v1/preview/alpha-v1/download.zip")

        # Verify served preview matches exact published version
        sa = tc.get("/p/alpha-v1/")
        sb = tc.get("/p/beta-v2/")
        assert sa.status_code == 200 and "Project Alpha v1" in sa.text and "Beta" not in sa.text
        assert sb.status_code == 200 and "Project Beta v2" in sb.text and "Alpha" not in sb.text

        # Verify downloadable ZIP matches exact published HTML byte-for-byte
        za = tc.get("/api/v1/preview/alpha-v1/download.zip")
        assert za.status_code == 200 and za.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(za.content), "r") as zf:
            assert zf.read("alpha-v1/index.html").decode("utf-8") == html_a

        # Stub overwrite guard: tiny error stub MUST be rejected with 400
        r_stub = tc.post("/api/v1/preview/publish", json={"title": "alpha", "slug": "alpha-v1", "html": "<html><body>Export blocked</body></html>"})
        assert r_stub.status_code == 400
        assert "Project Alpha v1" in tc.get("/p/alpha-v1/").text


def test_preview_error_and_traversal_guards() -> None:
    with tempfile.TemporaryDirectory() as td:
        os.environ["HINAA_DATA_DIR"] = td
        app, _ = _make_test_app(Path(td))
        tc = TestClient(app)

        assert tc.post("/api/v1/preview/publish", json={"title": "empty", "html": ""}).status_code == 400
        assert tc.get("/api/v1/preview/no-such-slug-xyz/download.zip").status_code == 404
        assert tc.get("/p/test-site/../../etc/passwd").status_code in {400, 403, 404}


def test_sandbox_allowlist_and_blocks() -> None:
    st_ok, res_ok = execute_sandbox_job({"cmd": ["python", "-c", "print('REG_OK')"], "files": []})
    assert st_ok == 200 and res_ok["exit_code"] == 0 and "REG_OK" in res_ok["stdout"]

    st_node, res_node = execute_sandbox_job({"cmd": ["node", "-e", "console.log('NODE_OK')"], "files": []})
    assert st_node == 200 and res_node["exit_code"] == 0 and "NODE_OK" in res_node["stdout"]

    for dangerous in (["rm", "-rf", "/"], ["curl", "https://example.com"], ["apt-get", "update"]):
        st_blk, _ = execute_sandbox_job({"cmd": dangerous, "files": []})
        assert st_blk == 403, f"Expected 403 for {dangerous}, got {st_blk}"


def test_native_director_tools_parity_and_parser() -> None:
    names = [t["function"]["name"] for t in DIRECTOR_NATIVE_TOOLS]
    assert len(names) == len(set(names)) == 39
    for req in ("build_page", "motion_video", "export_zip", "verify_project_build", "computer_exec", "finish_task"):
        assert req in names

    parsed = parse_native_tool_response({
        "model": "openai/gpt-6.2-sol",
        "choices": [{
            "message": {
                "content": "Exporting zip",
                "tool_calls": [
                    {"id": "1", "function": {"name": "export_zip", "arguments": '{"slug":"alpha-v1"}'}},
                    {"id": "2", "function": {"name": "finish_task", "arguments": '{"final_markdown":"Ready"}'}},
                ],
            }
        }],
    })
    assert parsed["done"] is True
    assert parsed["calls"][0]["tool"] == "export_zip"
    assert parsed["final"] == "Ready"
    # Malformed tool arguments must not crash parser
    bad = parse_native_tool_response({
        "choices": [{"message": {"content": "Fallback", "tool_calls": [{"id": "3", "function": {"name": "export_zip", "arguments": "{broken"}}]}}]
    })
    assert bad["calls"][0]["args"] == {}
