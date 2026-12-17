from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from sqlalchemy.orm import Session, sessionmaker

from ..agent.contracts import (
    AgentEvent,
    AgentPlan,
    AgentRun,
    OperationType,
    PlanStep,
    RunStatus,
    StepState,
)
from ..persistence.orm import (
    AgentRunRecord,
    AgentPlanRecord,
    AgentStepRecord,
    AgentEventRecord,
)


class AgentPersistenceService:
    """Durable relational persistence backing store for the Agent Runtime.

    Ensures that runs, plans, steps, and event histories survive server/process restarts.
    """

    def __init__(self, session_factory: sessionmaker[Session]):
        self._factory = session_factory
        from .store import RunStore

        self.store = RunStore(session_factory)

    def save_run(self, run: AgentRun) -> None:
        with self.store.transaction() as session:
            self.store.lock_identity(session, run.run_id)
            rec = session.query(AgentRunRecord).filter_by(run_id=run.run_id).first()
            if rec is None:
                rec = AgentRunRecord(
                    run_id=run.run_id,
                    user_id=run.user_id,
                    conversation_id=run.conversation_id,
                    project_id=run.project_id,
                    goal=run.goal,
                    status=run.status.value,
                    failure_code=run.failure_code,
                    failure_reason=run.failure_message,
                    maximum_steps=run.maximum_steps,
                    maximum_replans=run.maximum_replans,
                    replan_count=run.replan_count,
                    created_at=run.created_at,
                    started_at=run.started_at,
                    completed_at=run.completed_at,
                    cancelled_at=datetime.now(timezone.utc) if run.cancellation_requested else None,
                    metadata_json=json.dumps(
                        {"cancellation_requested": run.cancellation_requested}
                    ),
                )
                session.add(rec)
            else:
                if rec.user_id != run.user_id:
                    from ..errors import HinaaError

                    raise HinaaError("RUN_OWNER_CONFLICT", "Run ID belongs to another owner.", 409)
                rec.status = run.status.value
                rec.failure_code = run.failure_code
                rec.failure_reason = run.failure_message
                rec.replan_count = run.replan_count
                rec.started_at = run.started_at
                rec.completed_at = run.completed_at
                if run.cancellation_requested and not rec.cancelled_at:
                    rec.cancelled_at = datetime.now(timezone.utc)
                rec.metadata_json = json.dumps(
                    {"cancellation_requested": run.cancellation_requested}
                )

    def get_run(self, run_id: str) -> AgentRun | None:
        with self._factory() as session:
            rec = session.query(AgentRunRecord).filter_by(run_id=run_id).first()
            if not rec:
                return None
            return AgentRun(
                run_id=rec.run_id,
                user_id=rec.user_id,
                conversation_id=rec.conversation_id,
                project_id=rec.project_id,
                goal=rec.goal,
                status=RunStatus(rec.status),
                failure_code=rec.failure_code,
                failure_message=rec.failure_reason,
                maximum_steps=rec.maximum_steps,
                maximum_replans=rec.maximum_replans,
                replan_count=rec.replan_count,
                created_at=rec.created_at,
                started_at=rec.started_at,
                completed_at=rec.completed_at,
                cancellation_requested=(
                    RunStatus(rec.status) == RunStatus.CANCELLED or rec.cancelled_at is not None
                ),
            )

    def save_plan(self, plan: AgentPlan) -> None:
        with self.store.transaction() as session:
            rec = session.query(AgentPlanRecord).filter_by(plan_id=plan.plan_id).first()
            if rec is None:
                rec = AgentPlanRecord(
                    plan_id=plan.plan_id,
                    run_id=plan.run_id,
                    goal=plan.goal,
                    version=plan.version,
                    created_at=plan.created_at,
                )
                session.add(rec)
                session.flush()
            elif rec.run_id != plan.run_id:
                raise ValueError("Plan cannot move between runs")
            else:
                rec.goal = plan.goal
                rec.version = plan.version
            for step in plan.steps:
                self._put_step(session, step)

    def get_plan(self, plan_id: str) -> AgentPlan | None:
        with self._factory() as session:
            rec = session.query(AgentPlanRecord).filter_by(plan_id=plan_id).first()
            if not rec:
                return None
            steps = self.get_steps_for_plan(plan_id)
            return AgentPlan(
                plan_id=rec.plan_id,
                run_id=rec.run_id,
                goal=rec.goal,
                version=rec.version,
                created_at=rec.created_at,
                steps=steps,
            )

    def get_plan_by_run(self, run_id: str) -> AgentPlan | None:
        with self._factory() as session:
            rec = (
                session.query(AgentPlanRecord)
                .filter_by(run_id=run_id)
                .order_by(AgentPlanRecord.version.desc())
                .first()
            )
            if not rec:
                return None
            steps = self.get_steps_for_plan(rec.plan_id)
            return AgentPlan(
                plan_id=rec.plan_id,
                run_id=rec.run_id,
                goal=rec.goal,
                version=rec.version,
                created_at=rec.created_at,
                steps=steps,
            )

    def _put_step(self, session, step):
        rec = session.query(AgentStepRecord).filter_by(step_id=step.step_id).first()
        if rec is None:
            rec = AgentStepRecord(
                step_id=step.step_id,
                plan_id=step.plan_id,
                sequence=step.sequence,
                title=step.title,
                operation_type=step.operation_type.value,
                tool_name=step.tool_name,
                parameters_json="{}",
                state=step.status.value,
                requires_confirmation=step.requires_confirmation,
                confirmed_by_user=False,
                attempt_count=step.attempt_count,
                max_attempts=step.maximum_attempts,
                dependencies_json=json.dumps(step.dependencies or []),
                created_at=datetime.now(timezone.utc),
            )
            session.add(rec)
        elif rec.plan_id != step.plan_id:
            raise ValueError("Step cannot move between plans")
        rec.state = step.status.value
        rec.attempt_count = step.attempt_count
        rec.error_message = step.error_message
        rec.completed_at = step.completed_at
        rec.parameters_json = json.dumps({"__hinaa_step_v2": step.model_dump(mode="json")})

    def save_step(self, step: PlanStep) -> None:
        with self.store.transaction() as session:
            self._put_step(session, step)

    def get_step(self, step_id: str) -> PlanStep | None:
        with self._factory() as session:
            r = session.query(AgentStepRecord).filter_by(step_id=step_id).first()
            if not r:
                return None
            params = {}
            deps = []
            try:
                raw_json = json.loads(r.parameters_json or "{}")
                if isinstance(raw_json, dict) and "__hinaa_step_v2" in raw_json:
                    return PlanStep.model_validate(raw_json["__hinaa_step_v2"])
                params = raw_json
            except Exception:
                pass
            try:
                deps = json.loads(r.dependencies_json or "[]")
            except Exception:
                pass
            return PlanStep(
                step_id=r.step_id,
                plan_id=r.plan_id,
                sequence=r.sequence,
                title=r.title,
                description="",
                operation_type=OperationType(r.operation_type),
                tool_name=r.tool_name,
                tool_parameters=params,
                status=StepState(r.state),
                requires_confirmation=r.requires_confirmation,
                attempt_count=r.attempt_count,
                maximum_attempts=r.max_attempts,
                error_message=r.error_message,
                dependencies=deps,
                completed_at=r.completed_at,
            )

    def get_steps_for_plan(self, plan_id: str) -> list[PlanStep]:
        with self._factory() as session:
            recs = (
                session.query(AgentStepRecord)
                .filter_by(plan_id=plan_id)
                .order_by(AgentStepRecord.sequence.asc())
                .all()
            )
            steps = []
            for r in recs:
                params = {}
                deps = []
                try:
                    params = json.loads(r.parameters_json or "{}")
                except Exception:
                    pass
                if isinstance(params, dict) and isinstance(params.get("__hinaa_step_v2"), dict):
                    saved = params["__hinaa_step_v2"]
                    saved.update(
                        status=r.state, attempt_count=r.attempt_count, error_message=r.error_message
                    )
                    steps.append(PlanStep.model_validate(saved))
                    continue
                try:
                    deps = json.loads(r.dependencies_json or "[]")
                except Exception:
                    pass
                steps.append(
                    PlanStep(
                        step_id=r.step_id,
                        plan_id=r.plan_id,
                        sequence=r.sequence,
                        title=r.title,
                        description="",
                        operation_type=OperationType(r.operation_type),
                        tool_name=r.tool_name,
                        tool_parameters=params,
                        status=StepState(r.state),
                        requires_confirmation=r.requires_confirmation,
                        attempt_count=r.attempt_count,
                        maximum_attempts=r.max_attempts,
                        error_message=r.error_message,
                        dependencies=deps,
                        completed_at=r.completed_at,
                    )
                )
            return steps

    def save_event(
        self,
        run_id: str,
        sequence: int,
        event_type: str,
        step_id: str | None = None,
        payload: dict | None = None,
        event_id: str | None = None,
    ) -> int:
        run = self.get_run(run_id)
        if run is None:
            raise ValueError("Event has no owning run")
        event = self.store.append(
            run.user_id,
            run_id,
            event_type,
            {
                "legacy": {
                    "event_type": event_type,
                    "step_id": step_id,
                    "payload": payload or {},
                    "original_sequence": sequence,
                }
            },
            event_id=event_id,
        )
        return event.seq

    def get_events(self, run_id: str) -> list[AgentEvent]:
        run = self.get_run(run_id)
        if run is None:
            return []
        out = []
        after = 0
        while True:
            events = self.store.events(run.user_id, run_id, after)
            if not events:
                break
            for event in events:
                legacy = event.payload.get("legacy", {})
                out.append(
                    AgentEvent(
                        event_id=event.id,
                        run_id=run_id,
                        sequence=event.seq,
                        event_type=legacy.get("event_type", event.type),
                        step_id=legacy.get("step_id"),
                        payload=legacy.get("payload", event.payload),
                        timestamp=datetime.fromisoformat(event.ts),
                    )
                )
            after = events[-1].seq
        return out

    def list_active_runs(self) -> list[AgentRun]:
        with self._factory() as session:
            active_statuses = [
                RunStatus.QUEUED.value,
                RunStatus.UNDERSTANDING.value,
                RunStatus.PLANNING.value,
                RunStatus.EXECUTING.value,
                RunStatus.VERIFYING.value,
            ]
            recs = (
                session.query(AgentRunRecord)
                .filter(AgentRunRecord.status.in_(active_statuses))
                .all()
            )
            runs = []
            for rec in recs:
                runs.append(
                    AgentRun(
                        run_id=rec.run_id,
                        user_id=rec.user_id,
                        conversation_id=rec.conversation_id,
                        project_id=rec.project_id,
                        goal=rec.goal,
                        status=RunStatus(rec.status),
                        failure_code=rec.failure_code,
                        failure_message=rec.failure_reason,
                        maximum_steps=rec.maximum_steps,
                        maximum_replans=rec.maximum_replans,
                        replan_count=rec.replan_count,
                        created_at=rec.created_at,
                        started_at=rec.started_at,
                        completed_at=rec.completed_at,
                        cancellation_requested=(
                            RunStatus(rec.status) == RunStatus.CANCELLED
                            or rec.cancelled_at is not None
                        ),
                    )
                )
            return runs
