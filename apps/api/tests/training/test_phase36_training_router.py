from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.main import create_app


def test_phase36_training_router_end_to_end(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("HINAA_TRAINING_EXPORT_DIR", str(tmp_path / "exports"))
    monkeypatch.setenv("HINAA_TRAINING_REGISTRY_DB", str(tmp_path / "training_runs.db"))
    monkeypatch.setenv("HINAA_LESSONS_DB_PATH", str(tmp_path / "lessons.db"))
    monkeypatch.setenv("HINAA_LEARNINGS_PATH", str(tmp_path / "learnings.json"))
    monkeypatch.setenv("HINAA_VERIFY_MATRIX_PATH", str(tmp_path / "verify_matrix.json"))

    settings = Settings(
        persistence_enabled=True,
        database_url=f"sqlite:///{(tmp_path / 'hinaa_test.db').as_posix()}",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        mem = app.state.memory_service
        mem.append_turn(
            user_id="default_user",
            companion_id="hina",
            conversation_id="conv_train_1",
            user_text="Render beat-locked promo reel",
            assistant_text="Validated v2 spec and exported 1080x1920 MP4 at -14.0 LUFS.",
            language="en",
        )
        pending = mem.list_training_candidates("default_user", status="pending_review")
        assert len(pending) >= 1
        cand_id = pending[0]["id"]

        res_sum = client.get("/api/v1/training/summary")
        assert res_sum.status_code == 200
        s_data = res_sum.json()
        assert s_data["onlineTraining"] is False
        assert s_data["online_weight_update"] is False
        assert s_data["candidate_counts"]["pending_review"] >= 1

        # Existing /v1/training/candidates preserves conversation_auth enforcement
        res_legacy_unauth = client.get("/v1/training/candidates")
        assert res_legacy_unauth.status_code == 401
        res_legacy = client.get("/v1/training/candidates", headers={"X-HINAA-Dev-User": "default_user"})
        assert res_legacy.status_code == 200

        res_cands = client.get("/api/v1/training/candidates?status=pending_review&user_id=default_user")
        assert res_cands.status_code == 200
        assert any(c["id"] == cand_id for c in res_cands.json()["candidates"])

        res_rev = client.post(
            f"/api/v1/training/candidates/{cand_id}/review",
            json={"status": "approved", "quality_score": 94, "user_id": "default_user"},
        )
        assert res_rev.status_code == 200
        assert res_rev.json()["candidate"]["status"] == "approved"

        # Crystallize failure -> verified fix lesson
        sample_traces = [
            {
                "goal": "Fix FastAPI router schema mismatch",
                "status": "completed",
                "verified": True,
                "summary": "Matched DatasetExportManifest.exported_count and ran pytest cleanly.",
                "steps": [
                    {
                        "tool": "workspace_run_command",
                        "arguments": {"command": "pytest -q"},
                        "status": "failed",
                        "error": "AttributeError: DatasetExportManifest has no attribute kept",
                    },
                    {
                        "tool": "workspace_edit_file",
                        "arguments": {"Path": "training_router.py"},
                        "status": "completed",
                        "verified": True,
                    },
                ],
            },
            {
                "goal": "Fix FastAPI router schema mismatch",
                "status": "failed",
                "verified": False,
                "summary": "Attempted export with unverified field name and leaked key sk-secret12345678901234567890",
                "steps": [{"tool": "workspace_run_command", "status": "failed", "error": "AttributeError"}],
            },
            {
                "goal": "Render kinetic promo",
                "status": "completed",
                "verified": True,
                "summary": "Rendered 1080x1920 H264 MP4 AAC 2ch (-14.0 LUFS).",
                "steps": [
                    {"tool": "motion_studio_plan", "arguments": {"aspect": "9:16"}, "status": "completed"},
                    {"tool": "motion_studio_render", "arguments": {"preview": True}, "status": "completed"},
                ],
            },
        ]

        res_cry = client.post("/api/v1/training/lessons/crystallize", json={"traces": sample_traces})
        assert res_cry.status_code == 200
        assert res_cry.json()["lessons_created"] >= 1

        res_lessons = client.get("/api/v1/training/lessons")
        assert res_lessons.status_code == 200
        assert len(res_lessons.json()["lessons"]) >= 1

        res_replay = client.post("/api/v1/training/replay")
        assert res_replay.status_code == 200
        rep = res_replay.json()
        assert rep["convergence_rate_pct"] == 100.0
        assert rep["critique_accuracy_pct"] == 100.0

        res_exp = client.post(
            "/api/v1/training/grade-and-export",
            json={"traces": sample_traces, "mode": "both", "min_reward": 0.5},
        )
        assert res_exp.status_code == 200
        exp = res_exp.json()
        assert exp["onlineTraining"] is False
        assert exp["manifests"]["sft"]["exported_count"] >= 1
        assert exp["manifests"]["dpo"]["exported_count"] >= 1
        assert exp["audits"]["sft"]["passed"] is True
        assert exp["audits"]["dpo"]["passed"] is True
        assert len(exp["recorded_runs"]) == 2
        assert all(r["online_weight_update"] is False for r in exp["recorded_runs"])

        res_runs = client.get("/api/v1/training/runs")
        assert res_runs.status_code == 200
        assert len(res_runs.json()["runs"]) >= 2
