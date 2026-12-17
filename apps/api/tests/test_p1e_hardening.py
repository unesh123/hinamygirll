"""Approval key isolation and non-blocking orphan migration."""

import json
import logging
import pytest
from sqlalchemy import create_engine, text
from hinaa_api.runs.standalone import isolated_store
from hinaa_api.runs.approvals import ToolApprovalService
from hinaa_api.runs.migrations import upgrade_runs


def test_env_signing_key_is_never_copied_to_database(monkeypatch):
    key = "ab" * 32
    monkeypatch.setenv("HINAA_APPROVAL_SIGNING_KEY", key)
    runs = isolated_store()
    approvals = ToolApprovalService(runs=runs, auth_mode="clerk")
    assert approvals.ceremony.signing_key == bytes.fromhex(key)
    assert runs.get_value("internal", "approval-signing-key") is None


def test_nondev_requires_env_key_even_with_old_database_key(monkeypatch):
    monkeypatch.delenv("HINAA_APPROVAL_SIGNING_KEY", raising=False)
    runs = isolated_store()
    runs.put_value("internal", "approval-signing-key", {"key": "cd" * 32})
    with pytest.raises(ValueError, match="required outside dev"):
        ToolApprovalService(runs=runs, auth_mode="clerk")


def test_dev_fallback_survives_restart_and_warns(monkeypatch, caplog):
    monkeypatch.delenv("HINAA_APPROVAL_SIGNING_KEY", raising=False)
    runs = isolated_store()
    with caplog.at_level(logging.WARNING):
        one = ToolApprovalService(runs=runs, auth_mode="dev")
        two = ToolApprovalService(runs=runs, auth_mode="dev")
    assert one.ceremony.signing_key == two.ceremony.signing_key
    assert "DEV ONLY" in caplog.text


def test_orphan_legacy_event_is_retained_skipped_and_logged(tmp_path, caplog):
    from hinaa_api.persistence.orm import AgentRunRecord, AgentEventRecord
    from hinaa_api.runs.store import RunStore
    from sqlalchemy.orm import sessionmaker

    engine = create_engine("sqlite:///" + str(tmp_path / "old.db"))
    AgentRunRecord.__table__.create(engine)
    AgentEventRecord.__table__.create(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO agent_events (id,run_id,sequence,event_type,payload_json) VALUES ('orphan-event','missing-run',1,'old-event','not valid JSON')"
            )
        )
    with caplog.at_level(logging.WARNING):
        upgrade_runs(engine)
        upgrade_runs(engine)
    assert "Skipping orphan legacy event id=orphan-event" in caplog.text
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM agent_events")) == 1
        assert connection.scalar(text("SELECT count(*) FROM run_events")) == 0
    engine.dispose()


@pytest.mark.asyncio
async def test_existing_1d_inflight_effect_is_not_reissued_under_new_step_key(
    tmp_path, monkeypatch
):
    from hinaa_api.runs.effects import execute_effect
    from hinaa_api.errors import HinaaError

    monkeypatch.setenv("HINAA_LOCAL_WORKSPACE_DIR", str(tmp_path))
    runs = isolated_store()
    run_id = runs.create("owner", "Old interrupted action")
    arguments = {"content": "old bytes", "file_path": str((tmp_path / "old.txt").resolve())}
    runs.reserve_effect("owner", run_id, "file_write", arguments, run_id, "old-worker")
    calls = []

    async def invoke():
        calls.append(1)
        return {"ok": True}

    with pytest.raises(HinaaError) as error:
        await execute_effect(
            runs, "owner", run_id, "file_write", arguments, invoke, step_id="existing-step"
        )
    assert error.value.code == "EFFECT_OUTCOME_UNCERTAIN"
    assert calls == []


@pytest.mark.asyncio
async def test_existing_1d_completed_receipt_is_reused_after_upgrade():
    from hinaa_api.runs.effects import execute_effect

    runs = isolated_store()
    run_id = runs.create("owner", "Old completed action")
    key, _, _ = runs.reserve_effect("owner", run_id, "offline_fixture", {}, run_id, "old-worker")
    runs.complete_effect("owner", key, {"oldReceipt": True})
    calls = []

    async def invoke():
        calls.append(1)
        return {"new": True}

    result = await execute_effect(
        runs, "owner", run_id, "offline_fixture", {}, invoke, step_id="existing-step"
    )
    assert result == {"oldReceipt": True} and calls == []
