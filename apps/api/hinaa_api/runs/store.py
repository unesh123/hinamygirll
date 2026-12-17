from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import threading
import weakref
import time
from uuid import uuid4
from sqlalchemy import select, text, func
from ..errors import HinaaError
from ..persistence.orm import AgentRunRecord, AgentPlanRecord, AgentStepRecord
from .contracts import Budget, LEGACY_TO_STATUS, STATUS_TO_LEGACY, RunEvent, RunStatus, event_type
from .models import RunHead, EventRow, RunValue, EffectRow

_LOCKS = weakref.WeakKeyDictionary()
_LOCKS_GUARD = threading.Lock()


def encode(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def digest_event(event):
    data = event.model_dump(exclude={"hash"})
    return hashlib.sha256(encode(data).encode("utf8")).hexdigest()


class RunStore:
    """SQL run state uses existing agent IDs/rows, plus one canonical event stream."""

    def __init__(self, factory):
        self.factory = factory
        self.engine = factory.kw["bind"]
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(self.engine, threading.RLock())

    @contextmanager
    def transaction(self):
        with self._lock, self.factory() as session:
            if self.engine.dialect.name == "sqlite":
                session.execute(text("BEGIN IMMEDIATE"))
            try:
                yield session
                session.commit()
            except BaseException:
                session.rollback()
                raise

    def lock_identity(self, session, run_id):
        if self.engine.dialect.name == "postgresql":
            key = int.from_bytes(hashlib.sha256(run_id.encode()).digest()[:8], "big", signed=True)
            session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    def _run(self, session, run_id, owner=None, lock=False):
        query = select(AgentRunRecord).where(AgentRunRecord.run_id == run_id)
        if lock:
            query = query.with_for_update()
        run = session.scalar(query)
        if run is None or (owner is not None and run.user_id != owner):
            raise HinaaError("RUN_NOT_FOUND", "Run not found.", 404)
        return run

    def _head(self, session, run):
        head = session.get(RunHead, run.run_id)
        if head is None:
            head = RunHead(
                run_id=run.run_id,
                budget_json=encode(Budget(maxSteps=run.maximum_steps or 100).model_dump()),
            )
            session.add(head)
            session.flush()
        return head

    def create(self, owner, goal, *, run_id=None, budget=None, parent=None):
        run_id = run_id or "run_" + uuid4().hex[:24]
        budget = budget or Budget()
        with self.transaction() as session:
            self.lock_identity(session, run_id)
            existing = session.get(AgentRunRecord, run_id)
            if existing is not None:
                if existing.user_id != owner:
                    raise HinaaError("RUN_OWNER_CONFLICT", "Run ID belongs to another owner.", 409)
                return run_id
            if parent:
                p = self._run(session, parent, owner, lock=True)
                depth = 1
                h = self._head(session, p)
                depth_limit = Budget.model_validate_json(h.budget_json).maxDepth
                while h.parent_run_id:
                    depth += 1
                    h = self._head(session, self._run(session, h.parent_run_id, owner))
                    depth_limit = min(
                        depth_limit, Budget.model_validate_json(h.budget_json).maxDepth
                    )
                if depth > min(budget.maxDepth, depth_limit):
                    raise HinaaError("RUN_DEPTH_EXCEEDED", "Run depth budget exceeded.", 409)
            run = AgentRunRecord(
                run_id=run_id,
                user_id=owner,
                goal=goal,
                status="queued",
                maximum_steps=budget.maxSteps,
                maximum_replans=2,
                replan_count=0,
                metadata_json="{}",
                created_at=datetime.now(timezone.utc),
            )
            session.add(run)
            session.flush()
            head = self._head(session, run)
            head.budget_json = encode(budget.model_dump())
            head.parent_run_id = parent
        return run_id

    def get(self, owner, run_id):
        with self.factory() as session:
            run = self._run(session, run_id, owner)
            head = session.get(RunHead, run_id)
            status = (
                RunStatus.BUDGET_EXHAUSTED
                if run.failure_code == "BUDGET_EXHAUSTED"
                else LEGACY_TO_STATUS[run.status]
            )
            return {
                "id": run_id,
                "runId": run_id,
                "ownerId": run.user_id,
                "goal": run.goal,
                "status": status.value,
                "parentRunId": head.parent_run_id if head else None,
                "lastSeq": head.seq if head else 0,
                "budget": json.loads(head.budget_json)
                if head
                else Budget(maxSteps=run.maximum_steps or 100).model_dump(),
                "stepsUsed": head.steps_used if head else 0,
                "reservedCostMicrousd": head.cost_microusd if head else 0,
                "costAccounting": "configured_upper_bound",
            }

    def set_status(self, owner, run_id, status):
        status = RunStatus(status)
        with self.transaction() as session:
            run = self._run(session, run_id, owner, lock=True)
            run.status = STATUS_TO_LEGACY[status]
            if status == RunStatus.BUDGET_EXHAUSTED:
                run.failure_code = "BUDGET_EXHAUSTED"
            if status in {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED}:
                run.completed_at = datetime.now(timezone.utc)

    def _append(self, session, run, kind, payload, *, event_id=None, ts=None, role=None):
        head = self._head(session, run)
        if event_id:
            prior = session.get(EventRow, event_id)
            if prior:
                event = RunEvent.model_validate_json(prior.data_json)
                if (
                    prior.run_id != run.run_id
                    or event.payload != payload
                    or event.type != event_type(kind)
                ):
                    raise HinaaError("EVENT_ID_CONFLICT", "Event ID has different content.", 409)
                return event
        event = RunEvent(
            id=event_id or str(uuid4()),
            runId=run.run_id,
            parentRunId=head.parent_run_id,
            seq=head.seq + 1,
            type=event_type(kind),
            payload=payload,
            previousHash=head.last_hash,
            **({"ts": ts} if ts else {}),
            role=role,
        )
        event.hash = digest_event(event)
        session.add(
            EventRow(
                id=event.id, run_id=run.run_id, seq=event.seq, data_json=event.model_dump_json()
            )
        )
        head.seq = event.seq
        head.last_hash = event.hash
        session.flush()
        return event

    def append(self, owner, run_id, kind, payload, **kwargs):
        with self.transaction() as session:
            run = self._run(session, run_id, owner, lock=True)
            return self._append(session, run, kind, payload, **kwargs)

    def events(self, owner, run_id, after=0, limit=1000):
        with self.factory() as session:
            self._run(session, run_id, owner)
            rows = session.scalars(
                select(EventRow)
                .where(EventRow.run_id == run_id, EventRow.seq > after)
                .order_by(EventRow.seq)
                .limit(limit)
            ).all()
            return [RunEvent.model_validate_json(row.data_json) for row in rows]

    def verify_chain(self, owner, run_id):
        previous = "GENESIS"
        sequence = 0
        with self.transaction() as session:
            self._run(session, run_id, owner, lock=True)
            rows = session.scalars(
                select(EventRow).where(EventRow.run_id == run_id).order_by(EventRow.seq)
            ).all()
            try:
                for row in rows:
                    event = RunEvent.model_validate_json(row.data_json)
                    if (
                        event.seq != sequence + 1
                        or event.previousHash != previous
                        or event.hash != digest_event(event)
                    ):
                        return False
                    previous = event.hash
                    sequence = event.seq
            except ValueError, TypeError:
                return False
            head = session.get(RunHead, run_id)
            return not head or (head.seq == sequence and head.last_hash == previous)

    def get_value(self, namespace, key):
        with self.factory() as session:
            row = session.get(RunValue, namespace + ":" + key)
            return json.loads(row.data_json) if row else None

    def put_value(self, namespace, key, data, run_id=None):
        with self.transaction() as session:
            self._put_value(session, namespace, key, data, run_id)

    def _put_value(self, session, namespace, key, data, run_id=None):
        row = session.get(RunValue, namespace + ":" + key)
        if row is None:
            row = RunValue(
                id=namespace + ":" + key,
                namespace=namespace,
                key=key,
                run_id=run_id,
                data_json=encode(data),
            )
            session.add(row)
        else:
            row.data_json = encode(data)
            if run_id:
                row.run_id = run_id

    def has_effect(self, owner, run_id, key):
        effect_key = hashlib.sha256((owner + ":" + key).encode()).hexdigest()
        with self.factory() as session:
            self._run(session, run_id, owner)
            row = session.get(EffectRow, effect_key)
            return row is not None and row.run_id == run_id

    def reserve_effect(self, owner, run_id, tool, arguments, key, worker):
        request_hash = hashlib.sha256(
            encode({"tool": tool, "args": arguments}).encode()
        ).hexdigest()
        effect_key = hashlib.sha256((owner + ":" + key).encode()).hexdigest()
        exhausted = False
        with self.transaction() as session:
            run = self._run(session, run_id, owner, lock=True)
            row = session.get(EffectRow, effect_key)
            if row:
                if row.digest != request_hash or row.run_id != run_id:
                    raise HinaaError(
                        "IDEMPOTENCY_CONFLICT", "Action key has different arguments.", 409
                    )
                return (
                    effect_key,
                    row.status,
                    json.loads(row.result_json) if row.result_json else None,
                )
            if run.status in {"completed", "failed", "cancelled"}:
                raise HinaaError("RUN_TERMINAL", "A terminal run cannot start another effect.", 409)
            head = self._head(session, run)
            budget = Budget.model_validate_json(head.budget_json)
            now = int(time.time() * 1000)
            if head.steps_used >= budget.maxSteps or (
                head.started_ms is not None and now - head.started_ms > budget.maxWallMs
            ):
                run.status = "failed"
                run.failure_code = "BUDGET_EXHAUSTED"
                self._append(session, run, "run.finished", {"status": "budget_exhausted"})
                exhausted = True
            else:
                running = session.scalar(
                    select(func.count())
                    .select_from(EffectRow)
                    .where(EffectRow.run_id == run_id, EffectRow.status == "running")
                )
                if running >= budget.maxParallel:
                    raise HinaaError(
                        "RUN_PARALLEL_LIMIT", "Run parallel-effect budget exceeded.", 409
                    )
                head.started_ms = head.started_ms or now
                head.steps_used += 1
                row = EffectRow(
                    key=effect_key,
                    run_id=run_id,
                    digest=request_hash,
                    tool=tool,
                    arguments_json=encode(arguments),
                    status="running",
                    worker=worker,
                )
                session.add(row)
                self._append(session, run, "tool.call", {"tool": tool, "idempotencyKey": key})
        if exhausted:
            raise HinaaError("BUDGET_EXHAUSTED", "Run step or wall-time budget exhausted.", 409)
        return effect_key, "claimed", None

    def check_budget(self, owner, run_id, *, model_step=False):
        exhausted = False
        with self.transaction() as session:
            run = self._run(session, run_id, owner, lock=True)
            head = self._head(session, run)
            budget = Budget.model_validate_json(head.budget_json)
            now = int(time.time() * 1000)
            head.started_ms = head.started_ms or now
            exhausted = now - head.started_ms >= budget.maxWallMs or (
                model_step and head.steps_used >= budget.maxSteps
            )
            if exhausted:
                run.status = "failed"
                run.failure_code = "BUDGET_EXHAUSTED"
                self._append(session, run, "run.finished", {"status": "budget_exhausted"})
            else:
                self._append(
                    session,
                    run,
                    "budget.update",
                    {
                        "stepsUsed": head.steps_used,
                        "maxSteps": budget.maxSteps,
                        "elapsedMs": now - head.started_ms,
                        "maxWallMs": budget.maxWallMs,
                        "costMicrousd": head.cost_microusd,
                        "maxCostUsd": budget.maxCostUsd,
                        "costAccounting": "configured_upper_bound",
                        "actualProviderCostUsd": None,
                    },
                )
            remaining = max(0, budget.maxWallMs - (now - head.started_ms))
        if exhausted:
            raise HinaaError("BUDGET_EXHAUSTED", "Run step or wall budget exhausted.", 409)
        return remaining / 1000

    def charge(self, owner, run_id, cost_usd):
        from decimal import Decimal, ROUND_CEILING

        amount = int((Decimal(str(cost_usd)) * 1000000).to_integral_value(rounding=ROUND_CEILING))
        if amount < 0:
            raise ValueError("Negative usage is not allowed")
        exhausted = False
        with self.transaction() as session:
            run = self._run(session, run_id, owner, lock=True)
            head = self._head(session, run)
            maximum = int(
                Decimal(str(Budget.model_validate_json(head.budget_json).maxCostUsd)) * 1000000
            )
            if head.cost_microusd + amount > maximum:
                run.status = "failed"
                run.failure_code = "BUDGET_EXHAUSTED"
                exhausted = True
                self._append(session, run, "run.finished", {"status": "budget_exhausted"})
            else:
                head.cost_microusd += amount
                self._append(session, run, "budget.update", {"costMicrousd": head.cost_microusd})
        if exhausted:
            raise HinaaError("BUDGET_EXHAUSTED", "Run cost budget exceeded.", 409)

    def complete_effect(self, owner, key, result, *, recovered=False):
        with self.transaction() as session:
            run_id = session.scalar(select(EffectRow.run_id).where(EffectRow.key == key))
            if run_id is None:
                raise HinaaError("EFFECT_NOT_FOUND", "Effect not found.", 404)
            run = self._run(session, run_id, owner, lock=True)
            effect = session.get(EffectRow, key, populate_existing=True)
            if effect.status == "completed":
                return
            effect.status = "completed"
            effect.result_json = encode(result)
            self._append(
                session,
                run,
                "tool.result",
                {"tool": effect.tool, "result": result, "reconciled": recovered},
            )
            if recovered and run.status != "cancelled":
                plans = session.scalars(
                    select(AgentPlanRecord).where(AgentPlanRecord.run_id == run.run_id)
                ).all()
                steps = [
                    step
                    for plan in plans
                    for step in session.scalars(
                        select(AgentStepRecord).where(AgentStepRecord.plan_id == plan.plan_id)
                    )
                ]
                pending = session.scalar(
                    select(func.count())
                    .select_from(EffectRow)
                    .where(EffectRow.run_id == run.run_id, EffectRow.status == "running")
                )
                if pending or len(steps) > 1 or session.get(RunValue, "chat-loop:" + run.run_id):
                    run.status = "interrupted"
                    self._append(
                        session, run, "step.finished", {"reconciled": True, "requiresResume": True}
                    )
                    return
                run.status = "completed"
                run.completed_at = datetime.now(timezone.utc)
                plans = session.scalars(
                    select(AgentPlanRecord).where(AgentPlanRecord.run_id == run.run_id)
                ).all()
                for plan in plans:
                    for step in session.scalars(
                        select(AgentStepRecord).where(AgentStepRecord.plan_id == plan.plan_id)
                    ):
                        step.state = "completed"
                        step.completed_at = run.completed_at
                        payload = json.loads(step.parameters_json or "{}")
                        if "__hinaa_step_v2" in payload:
                            payload["__hinaa_step_v2"].update(status="completed", result=result)
                            step.parameters_json = encode(payload)
                self._append(
                    session, run, "run.finished", {"status": "succeeded", "reconciled": True}
                )

    def recover_file_effects(self):
        with self.factory() as session:
            rows = session.scalars(select(EffectRow).where(EffectRow.status == "running")).all()
            work = [(r.key, r.run_id, r.tool, json.loads(r.arguments_json)) for r in rows]
        recovered = 0
        for key, run_id, tool, args in work:
            if tool != "file_write":
                continue
            from pathlib import Path

            path = Path(args["file_path"])
            expected = hashlib.sha256(args["content"].encode("utf8")).hexdigest()
            if (
                not path.is_symlink()
                and path.is_file()
                and hashlib.sha256(path.read_bytes()).hexdigest() == expected
            ):
                with self.factory() as session:
                    owner = self._run(session, run_id).user_id
                self.complete_effect(
                    owner,
                    key,
                    {
                        "status": "success",
                        "reconciled": True,
                        "path": str(path),
                        "sha256": expected,
                    },
                    recovered=True,
                )
                recovered += 1
        return recovered


def default_store():
    from ..config import get_settings
    from ..persistence.db import get_session_factory

    return RunStore(get_session_factory(get_settings()))
