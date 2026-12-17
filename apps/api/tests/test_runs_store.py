"""Canonical run ownership, replay, migration, concurrency and budget gates."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import pytest
from sqlalchemy import select
from hinaa_api.errors import HinaaError
from hinaa_api.persistence.db import init_db
from hinaa_api.persistence.orm import AgentEventRecord, AgentRunRecord, AgentPlanRecord
from hinaa_api.runs import RunStore, Budget, RunStatus
from hinaa_api.runs.models import EventRow
from hinaa_api.runs.migrations import upgrade_runs
from hinaa_api.agent.persistence import AgentPersistenceService
from hinaa_api.agent.contracts import AgentRun, AgentPlan, PlanStep, OperationType


@pytest.fixture
def store(settings):
    factory = init_db(settings)
    value = RunStore(factory)
    yield value
    factory.kw["bind"].dispose()


def test_run_contract_and_owner_are_preserved(store):
    run = store.create("alice", "Goal", run_id="existing-run-id")
    assert run == "existing-run-id"
    assert store.get("alice", run)["status"] == "queued"
    with pytest.raises(HinaaError) as error:
        store.get("bob", run)
    assert error.value.status_code == 404
    with pytest.raises(HinaaError):
        store.create("bob", "Different", run_id=run)
    assert store.get("alice", run)["goal"] == "Goal"


def test_events_are_atomic_ordered_hashed_and_idempotent(store):
    run = store.create("alice", "Goal")
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(
            pool.map(
                lambda i: store.append(
                    "alice", run, "step.finished", {"i": i}, event_id=f"event-{i}"
                ),
                range(32),
            )
        )
    events = store.events("alice", run)
    assert [e.seq for e in events] == list(range(1, 33))
    assert store.verify_chain("alice", run)
    event = events[0]
    assert (
        store.append("alice", run, "step.finished", event.payload, event_id=event.id).seq
        == event.seq
    )
    assert len(store.events("alice", run)) == 32
    assert [e.seq for e in store.events("alice", run, 30)] == [31, 32]
    with pytest.raises(HinaaError):
        store.append("alice", run, "step.finished", {"forged": True}, event_id=event.id)


def test_hash_chain_detects_tampered_payload_and_tail(store):
    run = store.create("alice", "Goal")
    event = store.append("alice", run, "run.started", {})
    with store.transaction() as session:
        row = session.get(EventRow, event.id)
        data = json.loads(row.data_json)
        data["payload"] = {"tampered": True}
        row.data_json = json.dumps(data)
    assert store.verify_chain("alice", run) is False


def test_legacy_rows_migrate_once_without_rewriting_run_ids_or_deleting_sources(store):
    run = "legacy-run"
    with store.transaction() as session:
        session.add(
            AgentRunRecord(
                run_id=run,
                user_id="legacy-owner",
                goal="Original",
                status="interrupted",
                metadata_json="{}",
            )
        )
        session.flush()
        session.add(
            AgentEventRecord(
                id="legacy-event",
                run_id=run,
                sequence=1,
                event_type="agent.run.created",
                payload_json='{"original":true}',
                timestamp=datetime.now(timezone.utc),
            )
        )
    upgrade_runs(store.engine)
    upgrade_runs(store.engine)
    events = store.events("legacy-owner", run)
    assert len(events) == 1 and events[0].id == "legacy-event"
    assert events[0].payload["legacy"]["payload"] == {"original": True}
    assert store.get("legacy-owner", run)["status"] == "paused"
    assert store.verify_chain("legacy-owner", run)
    with store.factory() as session:
        assert session.get(AgentEventRecord, "legacy-event") is not None


def test_plan_and_children_roll_back_together(store):
    persistence = AgentPersistenceService(store.factory)
    run = AgentRun(run_id="atomic-run", user_id="alice", goal="Goal")
    persistence.save_run(run)
    plan = AgentPlan(
        plan_id="atomic-plan",
        run_id=run.run_id,
        goal="Goal",
        steps=[
            PlanStep(
                plan_id="nonexistent",
                sequence=0,
                title="Bad foreign key",
                operation_type=OperationType.RESPOND,
            )
        ],
    )
    with pytest.raises(Exception):
        persistence.save_plan(plan)
    with store.factory() as session:
        assert session.get(AgentPlanRecord, plan.plan_id) is None


def test_step_and_wall_budgets_exhaust_durably(store):
    run = store.create("alice", "Goal", budget=Budget(maxSteps=1))
    key, _, _ = store.reserve_effect("alice", run, "test", {}, "key-one", "worker")
    store.complete_effect("alice", key, {"ok": True})
    with pytest.raises(HinaaError) as error:
        store.reserve_effect("alice", run, "test", {}, "key-two", "worker")
    assert error.value.code == "BUDGET_EXHAUSTED"
    assert store.get("alice", run)["status"] == "budget_exhausted"


def test_integer_cost_and_depth_budgets(store):
    run = store.create("alice", "Cost", budget=Budget(maxCostUsd=0.3, maxDepth=0))
    store.charge("alice", run, 0.1)
    store.charge("alice", run, 0.2)
    with pytest.raises(HinaaError):
        store.charge("alice", run, 0.000001)
    assert store.get("alice", run)["status"] == "budget_exhausted"
    with pytest.raises(HinaaError):
        store.create("alice", "Child", parent=run)


def test_parallel_effect_claims_are_bounded_and_do_not_repeat(store):
    run = store.create("alice", "Goal", budget=Budget(maxParallel=1))
    key, state, _ = store.reserve_effect("alice", run, "test", {"a": 1}, "a", "worker-one")
    assert state == "claimed"
    assert store.reserve_effect("alice", run, "test", {"a": 1}, "a", "worker-two")[1] == "running"
    with pytest.raises(HinaaError):
        store.reserve_effect("alice", run, "test", {"a": 2}, "b", "worker-two")
    with pytest.raises(HinaaError):
        store.reserve_effect("alice", run, "test", {"a": 3}, "a", "worker-two")
    store.complete_effect("alice", key, {"ok": True})
    assert store.reserve_effect("alice", run, "test", {"a": 1}, "a", "worker-two")[1:] == (
        "completed",
        {"ok": True},
    )


def test_owner_scoped_sse_resumes_from_sequence(client):
    created = client.post("/v1/runs", json={"goal": "Resume test"})
    assert created.status_code == 201, created.text
    view = created.json()
    store = client.app.state.run_store
    store.append(view["ownerId"], view["runId"], "step.finished", {"done": True})
    response = client.get(
        f"/v1/runs/{view['runId']}/events?follow=false", headers={"Last-Event-ID": "1"}
    )
    assert response.status_code == 200
    assert "id: 2" in response.text and "id: 1" not in response.text
    assert "[DONE]" in response.text
    denied = client.get(
        f"/v1/runs/{view['runId']}/events?follow=false",
        headers={"X-HINAA-Dev-User": "another-user"},
    )
    assert denied.status_code == 404


def test_autopilot_api_links_to_owned_canonical_run(client, tmp_path, monkeypatch):
    from hinaa_api.autopilot.service import AutopilotService

    service = AutopilotService(str(tmp_path / "autopilot.db"), run_store=client.app.state.run_store)
    monkeypatch.setattr(client.app.state, "autopilot_service", service)
    response = client.post("/api/autopilot/jobs", json={"goal": "Inspect offline checkpoint"})
    assert response.status_code == 200, response.text
    job = response.json()["job"]
    assert job["run_id"] == job["job_id"]
    run = client.get("/v1/runs/" + job["run_id"])
    assert run.status_code == 200, run.text
    assert run.json()["status"] == "queued"


@pytest.mark.asyncio
async def test_write_fault_injection_is_off_by_default(tmp_path, monkeypatch):
    from hinaa_api.runs.effects import _test_write_barrier

    marker = tmp_path / "barrier"
    monkeypatch.delenv("HINAA_RUN_TESTING", raising=False)
    monkeypatch.setenv("HINAA_RUN_TEST_WRITE_BARRIER", str(marker))
    await _test_write_barrier()
    assert not marker.exists()


def test_legacy_durable_import_keeps_source_and_is_idempotent(tmp_path):
    from hinaa_api.runs.durable_adapter import DurableRuntime, DurableEvent, WorkflowCheckpoint
    import hashlib, json

    events = tmp_path / "events"
    events.mkdir()
    timestamp = 1234567890.0
    payload = {"workflow_id": "old-workflow"}
    digest = hashlib.sha256(
        f"GENESIS:workflow_started:{json.dumps(payload, sort_keys=True)}:{timestamp}".encode()
    ).hexdigest()
    event = DurableEvent(
        event_id="legacy-event",
        run_id="original-run",
        sequence=0,
        event_type="workflow_started",
        payload=payload,
        pre_state_hash="GENESIS",
        post_state_hash=digest,
        timestamp=timestamp,
    )
    source = events / "00000.json"
    source.write_text(event.model_dump_json(), encoding="utf8")
    checkpoint = WorkflowCheckpoint(
        checkpoint_id="chk_old",
        workflow_id="old-workflow",
        run_id="original-run",
        completed_step_index=0,
        state_variables={"saved": True},
        last_event_hash=digest,
    )
    checkpoint_path = tmp_path / "chk_old.json"
    checkpoint_path.write_text(checkpoint.model_dump_json(), encoding="utf8")
    for _ in range(2):
        runtime = DurableRuntime(tmp_path)
        assert runtime.load_latest_checkpoint("old-workflow").run_id == "original-run"
        rows = runtime.store.events(runtime.owner, "original-run")
        assert len(rows) == 1 and rows[0].id == "legacy-event" and rows[0].type == "run.started"
        assert runtime.store.verify_chain(runtime.owner, "original-run")
    assert source.exists() and checkpoint_path.exists()


def test_terminal_run_cannot_start_a_new_effect(store):
    run = store.create("alice", "Cancelled")
    store.set_status("alice", run, "cancelled")
    with pytest.raises(HinaaError) as error:
        store.reserve_effect("alice", run, "test", {}, "new", "worker")
    assert error.value.code == "RUN_TERMINAL"


def test_concurrent_effect_completion_emits_one_receipt(store):
    run = store.create("alice", "Complete once")
    key, _, _ = store.reserve_effect("alice", run, "test", {}, "key", "worker")
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: store.complete_effect("alice", key, {"ok": True}), range(4)))
    receipts = [event for event in store.events("alice", run) if event.type == "tool.result"]
    assert len(receipts) == 1
    assert store.verify_chain("alice", run)
