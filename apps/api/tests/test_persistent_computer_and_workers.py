"""End-to-end verification for Sprint 3 (Persistent Personal Computer 12-Step Benchmark)
and Sprint 4 (Durable Concurrent Local Workers + Overlapping Timestamps + Restart Recovery).
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hinaa_api.computer import PersistentComputerService
from hinaa_api.resources import UniversalResourceLibrary
from hinaa_api.routers.computer_router import router as computer_router
from hinaa_api.routers.resources_router import router as resources_router
from hinaa_api.routers.workers_router import router as workers_router
from hinaa_api.workers import DurableWorkerOrchestrator


def _build_isolated_app(root: Path) -> TestClient:
    """Instantiate a completely fresh FastAPI app reading only from `root` on disk (simulates real server boot/restart)."""
    lib = UniversalResourceLibrary(storage_root=root / "library")
    comp = PersistentComputerService(storage_root=root / "computer")
    orch = DurableWorkerOrchestrator(storage_root=root / "workers", computer=comp, library=lib)
    app = FastAPI()
    app.state.resource_library = lib
    app.state.computer_service = comp
    app.state.worker_orchestrator = orch
    app.include_router(resources_router)
    app.include_router(computer_router)
    app.include_router(workers_router)
    return TestClient(app)


def test_sprint3_persistent_computer_12_step_benchmark(tmp_path: Path) -> None:
    headers = {"X-Tenant-ID": "org_bench", "X-User-ID": "unesh"}
    c1 = _build_isolated_app(tmp_path)

    # 1 & 2. Create a multi-file project in Conversation 1 and save it in the persistent workspace
    p_res = c1.post(
        "/v1/computer/projects",
        headers=headers,
        json={"project_id": "proj-finance", "title": "Finance Ledger", "conversation_id": "conv-1"},
    )
    assert p_res.status_code == 200

    files_v1 = {
        "pyproject.toml": '[project]\nname = "finance-ledger"\nversion = "0.1.0"\n',
        "src/__init__.py": "",
        "src/ledger.py": (
            "def compute_net_cents(amounts_cents: list[int], fee_bps: int = 100) -> int:\n"
            "    gross = sum(amounts_cents)\n"
            "    fee = (gross * fee_bps) // 10_000\n"
            "    return gross - fee\n"
        ),
        "src/generate_report.py": (
            "import json\nfrom pathlib import Path\nfrom src.ledger import compute_net_cents\n"
            "net = compute_net_cents([10_000, 25_000], fee_bps=200)\n"
            "Path('artifacts').mkdir(exist_ok=True)\n"
            "Path('artifacts/summary.json').write_text(json.dumps({'version': 1, 'net_cents': net}))\n"
            "print('GENERATED_OK', net)\n"
        ),
        "tests/test_ledger.py": (
            "import unittest\nfrom src.ledger import compute_net_cents\n\n"
            "class LedgerTests(unittest.TestCase):\n"
            "    def test_basic_net(self):\n"
            "        self.assertEqual(compute_net_cents([10_000, 20_000], fee_bps=100), 29_700)\n"
            "    def test_zero(self):\n"
            "        self.assertEqual(compute_net_cents([], fee_bps=250), 0)\n\n"
            "if __name__ == '__main__':\n    unittest.main()\n"
        ),
    }
    for rel, body in files_v1.items():
        w = c1.put(
            "/v1/computer/projects/proj-finance/file",
            headers=headers,
            json={"path": rel, "content": body, "conversation_id": "conv-1"},
        )
        assert w.status_code == 200, w.text

    # Take v1 snapshot before further mutations
    snap_v1 = c1.post(
        "/v1/computer/projects/proj-finance/snapshots",
        headers=headers,
        json={"label": "v1-initial-passing"},
    ).json()["snapshot"]

    # 3. Execute tests inside the real hardened Docker sandbox
    t1 = c1.post(
        "/v1/computer/projects/proj-finance/exec",
        headers=headers,
        json={"command": ["python3", "-m", "unittest", "discover", "-s", "tests", "-v"], "require_high_security": True},
    )
    assert t1.status_code == 200, t1.text
    r1 = t1.json()["receipt"]
    assert r1["backend_type"] == "DOCKER_CONTAINER"
    assert r1["exit_code"] == 0
    assert "Ran 2 tests" in (r1["stderr"] + r1["stdout"])

    # 4. Create a generated artifact inside the sandbox & publish to Resource Library
    gen = c1.post(
        "/v1/computer/projects/proj-finance/exec",
        headers=headers,
        json={"command": ["python3", "-m", "src.generate_report"], "require_high_security": True},
    )
    assert gen.status_code == 200
    assert gen.json()["receipt"]["exit_code"] == 0
    pub = c1.post(
        "/v1/computer/projects/proj-finance/publish-library",
        headers=headers,
        json={"path": "artifacts/summary.json", "conversation_id": "conv-1"},
    )
    assert pub.status_code == 200
    published_res_id = pub.json()["resource"]["resource_id"]

    # 5 & 6. Close Conversation 1 and RESTART the isolated backend (brand-new service instances from disk)
    del c1
    c2 = _build_isolated_app(tmp_path)

    # 7 & 8. Open Conversation 2 and retrieve the existing project, manifest, artifact, and execution history
    listing = c2.get("/v1/computer/projects/proj-finance/files", headers=headers).json()
    assert listing["project"]["file_count"] == 6
    assert any(m["path"] == "pyproject.toml" for m in listing["manifests"])
    hist = c2.get("/v1/computer/projects/proj-finance/history", headers=headers).json()
    assert hist["count"] >= 2
    art_json = json.loads(c2.get(f"/v1/resources/{published_res_id}/content", headers=headers).json()["content"])
    assert art_json == {"version": 1, "net_cents": 34300}

    # Verify tenant/user isolation across restart (other user sees zero files in proj-finance)
    other_list = c2.get("/v1/computer/projects", headers={"X-Tenant-ID": "org_other", "X-User-ID": "mallory"}).json()
    assert all(p["project_id"] != "proj-finance" for p in other_list["projects"])

    # 9. Modify the project in Conversation 2 (add VIP discount support + 3rd test)
    v2_ledger = (
        "def compute_net_cents(amounts_cents: list[int], fee_bps: int = 100, vip: bool = False) -> int:\n"
        "    eff_bps = fee_bps // 2 if vip else fee_bps\n"
        "    gross = sum(amounts_cents)\n"
        "    fee = (gross * eff_bps) // 10_000\n"
        "    return gross - fee\n"
    )
    v2_tests = files_v1["tests/test_ledger.py"].replace(
        "if __name__ == '__main__':",
        "    def test_vip_half_fee(self):\n        self.assertEqual(compute_net_cents([10_000], fee_bps=200, vip=True), 9_900)\n\nif __name__ == '__main__':",
    )
    assert c2.put("/v1/computer/projects/proj-finance/file", headers=headers, json={"path": "src/ledger.py", "content": v2_ledger, "conversation_id": "conv-2"}).status_code == 200
    assert c2.put("/v1/computer/projects/proj-finance/file", headers=headers, json={"path": "tests/test_ledger.py", "content": v2_tests, "conversation_id": "conv-2"}).status_code == 200

    # 10. Re-run tests inside Docker sandbox
    t2 = c2.post(
        "/v1/computer/projects/proj-finance/exec",
        headers=headers,
        json={"command": ["python3", "-m", "unittest", "discover", "-s", "tests", "-v"], "require_high_security": True},
    ).json()["receipt"]
    assert t2["backend_type"] == "DOCKER_CONTAINER"
    assert t2["exit_code"] == 0
    assert "Ran 3 tests" in (t2["stderr"] + t2["stdout"])

    # 11. Export the updated project as a ZIP archive
    exp = c2.get("/v1/computer/projects/proj-finance/export.zip", headers=headers)
    assert exp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(exp.content), "r") as zf:
        assert "vip: bool = False" in zf.read("src/ledger.py").decode("utf-8")

    # 12. Restore previous version (snap_v1) and verify exact restoration + auto-backup creation
    rest = c2.post(
        f"/v1/computer/projects/proj-finance/snapshots/{snap_v1['snapshot_id']}/restore",
        headers=headers,
    )
    assert rest.status_code == 200
    assert rest.json()["backup_snapshot"]["label"].startswith("auto-backup-before-")
    reverted = c2.get("/v1/computer/projects/proj-finance/file", headers=headers, params={"path": "src/ledger.py"}).json()["content"]
    assert "vip: bool = False" not in reverted
    assert reverted == files_v1["src/ledger.py"]


def test_sprint3_fail_closed_when_docker_image_unavailable(tmp_path: Path) -> None:
    c = _build_isolated_app(tmp_path)
    res = c.post(
        "/v1/computer/projects/default/exec",
        json={
            "command": ["python3", "-c", "print('should-not-run')"],
            "require_high_security": True,
            "docker_image": "nonexistent-local-image:never-pulled",
        },
    )
    assert res.status_code == 503
    assert "Refusing silent host-process fallback" in res.json()["detail"]


def test_sprint4_three_concurrent_local_workers_and_restart_recovery(tmp_path: Path) -> None:
    headers = {"X-Tenant-ID": "org_swarm", "X-User-ID": "unesh"}
    c1 = _build_isolated_app(tmp_path)

    # Seed project files + a library document for Worker 1 & Worker 2
    doc_up = c1.post(
        "/v1/resources/upload",
        headers=headers,
        files={"file": ("architecture_spec.md", b"# Architecture\n## Storage\nPersistent workspace + DAG workers.\n" * 40, "text/markdown")},
    ).json()
    c1.put(
        "/v1/computer/projects/proj-multi/file",
        headers=headers,
        json={
            "path": "tests/test_math.py",
            "content": (
                "import time, unittest\n"
                "class MathSuite(unittest.TestCase):\n"
                "    def test_compute(self):\n"
                "        time.sleep(0.35)\n"
                "        self.assertEqual(sum(range(101)), 5050)\n"
                "if __name__ == '__main__':\n    unittest.main()\n"
            ),
        },
    )

    # Run 3 genuinely concurrent local workers + 1 dependent Wave-2 aggregator
    run_resp = c1.post(
        "/v1/workers/runs?wait=true",
        headers=headers,
        json={
            "title": "3-Worker Concurrent Benchmark",
            "project_id": "proj-multi",
            "max_concurrency": 4,
            "workers": [
                {
                    "worker_id": "w1_docs",
                    "name": "Document Analyst",
                    "responsibility": "Synthesize uploaded architecture specification",
                    "kind": "document_analysis",
                    "params": {
                        "resource_ids": [doc_up["resource_id"]],
                        "min_work_seconds": 0.45,
                        "output_path": "reports/w1_doc_summary.md",
                    },
                    "target_paths": ["reports/w1_doc_summary.md"],
                },
                {
                    "worker_id": "w2_tests",
                    "name": "Docker Test Runner",
                    "responsibility": "Execute project unit tests inside isolated Docker container",
                    "kind": "sandbox_exec",
                    "params": {
                        "command": ["python3", "-m", "unittest", "discover", "-s", "tests", "-v"],
                        "require_high_security": True,
                        "receipt_output_path": "reports/w2_test_receipt.json",
                    },
                    "target_paths": ["reports/w2_test_receipt.json"],
                },
                {
                    "worker_id": "w3_media",
                    "name": "Procedural Media Renderer",
                    "responsibility": "Render & verify 720x1280 procedural MP4 with AAC audio",
                    "kind": "procedural_media",
                    "params": {
                        "duration_sec": 2.0,
                        "width": 720,
                        "height": 1280,
                        "output_path": "renders/w3_clip.mp4",
                    },
                    "target_paths": ["renders/w3_clip.mp4"],
                },
                {
                    "worker_id": "w4_gate",
                    "name": "DAG Verification Gate",
                    "responsibility": "Confirm all 3 concurrent worker artifacts landed",
                    "kind": "artifact_review",
                    "depends_on": ["w1_docs", "w2_tests", "w3_media"],
                },
            ],
        },
    )
    assert run_resp.status_code == 200, run_resp.text
    run_doc = run_resp.json()["run"]
    assert run_doc["status"] == "completed", json.dumps(run_doc, indent=2)
    assert run_doc["execution_classification"] == "deterministic_local_workers"
    rev = run_doc["review_summary"]
    assert rev["verdict"] == "VERIFIED_PASS"
    assert rev["verified_file_count"] == 3
    assert rev["overlapping_concurrency_verified"] is True
    assert rev["max_concurrent_workers"] >= 2

    # Simulate an interrupted mid-flight run saved right before a backend crash, then restart & resume!
    interrupted_id = "wrun-9999999999999-crash1"
    run_file = tmp_path / "workers" / "org_swarm" / "unesh" / "runs" / f"{interrupted_id}.json"
    crashed_doc = json.loads(json.dumps(run_doc))
    crashed_doc["run_id"] = interrupted_id
    crashed_doc["status"] = "running"
    # Keep w1_docs & w2_tests completed from checkpoint, mark w3_media running and w4_gate pending!
    for w in crashed_doc["workers"]:
        if w["worker_id"] == "w3_media":
            w["status"] = "running"
            w["generated_files"] = []
        elif w["worker_id"] == "w4_gate":
            w["status"] = "pending"
    run_file.write_text(json.dumps(crashed_doc, indent=2), encoding="utf-8")

    # Restart isolated backend -> run is automatically recovered as 'interrupted'
    del c1
    c2 = _build_isolated_app(tmp_path)
    after_boot = c2.get(f"/v1/workers/runs/{interrupted_id}", headers=headers).json()["run"]
    assert after_boot["status"] == "interrupted"

    # Resume from checkpoint -> skips completed w1_docs & w2_tests, executes only w3_media + w4_gate!
    resumed = c2.post(f"/v1/workers/runs/{interrupted_id}/resume?wait=true", headers=headers).json()["run"]
    assert resumed["status"] == "completed"
    assert resumed["review_summary"]["verdict"] == "VERIFIED_PASS"
