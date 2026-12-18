"""Durable chat continuation driven by model proposals and AgentRuntime effects."""

from __future__ import annotations
import asyncio
import hashlib
import json
import logging
import os
import time
from datetime import datetime, timezone
from uuid import uuid4
from ..errors import HinaaError
from ..models import TurnRequest, AssistantTurnPlan
from ..runs.contracts import Budget, TERMINAL, RunStatus as CanonicalStatus
from ..tools import policy
from .contracts import AgentPlan, PlanStep, OperationType, StepState, RunStatus
from .tool_execution import classify, invoke_registered
from .chat_planner import ChatPlanner

logger = logging.getLogger(__name__)


class ChatLoop:
    def __init__(self, runtime, service, store, approvals, settings):
        self.runtime = runtime
        self.service = service
        self.store = store
        self.approvals = approvals
        self.settings = settings
        self.planner = ChatPlanner(service)
        self.tasks = {}

    def state(self, run_id, owner):
        self.store.get(owner, run_id)
        value = self.store.get_value("chat-loop", run_id)
        if not value:
            raise HinaaError("NOT_CHAT_RUN", "Run is not an autonomous chat task.", 409)
        return value

    def save(self, run_id, state):
        self.store.put_value("chat-loop", run_id, state, run_id)

    @staticmethod
    def request_run_id(owner, request_id):
        raw = json.dumps([owner, request_id], separators=(",", ":")).encode()
        return "run_chat_" + hashlib.sha256(raw).hexdigest()[:24]

    def cancel_request(self, owner, request_id):
        run_id = self.request_run_id(owner, request_id)
        self.store.put_value("cancelled-turn", run_id, {"cancelled": True}, run_id)
        if self.store.get_value("chat-loop", run_id):
            return self.cancel(run_id, owner)
        return {"runId": run_id, "status": "cancel_requested"}

    def start(self, request, owner, host, budget):
        requested_id = (
            self.request_run_id(owner, request.clientRequestId)
            if request.clientRequestId
            else "run_chat_" + uuid4().hex[:20]
        )
        existing = self.store.get_value("chat-loop", requested_id)
        if existing:
            if existing["owner"] != owner or existing["request"] != request.model_dump(mode="json"):
                raise HinaaError(
                    "IDEMPOTENCY_CONFLICT", "Client request ID has different task content.", 409
                )
            return requested_id
        run_id = self.store.create(owner, request.text, budget=budget, run_id=requested_id)
        run = self.runtime.create_run(
            request.text,
            owner,
            conversation_id=request.conversationId or request.sessionId,
            run_id=run_id,
        )
        plan = AgentPlan(run_id=run_id, goal=request.text)
        self.runtime.plans[plan.plan_id] = plan
        self.runtime.persistence.save_plan(plan)
        state = {
            "request": request.model_dump(mode="json"),
            "owner": owner,
            "host": host,
            "observations": [],
            "pending": [],
            "modelCalls": 0,
            "phase": "model",
            "finalPlan": None,
        }
        self.save(run_id, state)
        self.store.append(owner, run_id, "run.started", {"mode": "agent", "status": "running"})
        if self.store.get_value("cancelled-turn", run_id):
            self.cancel(run_id, owner)
        else:
            self.launch(run_id, owner)
        return run_id

    def launch(self, run_id, owner):
        if CanonicalStatus(self.store.get(owner, run_id)["status"]) in TERMINAL:
            raise HinaaError("RUN_TERMINAL", "A terminal run cannot be resumed.", 409)
        task = self.tasks.get(run_id)
        if task and not task.done():
            return
        task = asyncio.create_task(self.run(run_id, owner))
        self.tasks[run_id] = task

        def finished(done):
            if self.tasks.get(run_id) is done:
                self.tasks.pop(run_id, None)
            if not done.cancelled() and done.exception():
                logger.error("Chat task failed: %s", type(done.exception()).__name__)

        task.add_done_callback(finished)

    async def restore(self):
        from sqlalchemy import select
        from ..runs.models import RunValue

        with self.store.factory() as session:
            rows = session.scalars(select(RunValue).where(RunValue.namespace == "chat-loop")).all()
            states = [(row.key, json.loads(row.data_json)) for row in rows]
        for run_id, state in states:
            snapshot = self.store.get(state["owner"], run_id)
            if snapshot["status"] in {"queued", "running", "paused"}:
                self.runtime.runs.pop(run_id, None)
                self.runtime.plans.clear()
                self.launch(run_id, state["owner"])

    async def close(self):
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def cancel(self, run_id, owner):
        self.state(run_id, owner)
        snapshot = self.store.get(owner, run_id)
        if CanonicalStatus(snapshot["status"]) in TERMINAL:
            return snapshot
        self.runtime.cancel(run_id, owner)
        self.store.set_status(owner, run_id, "cancelled")
        self.store.append(owner, run_id, "run.finished", {"status": "cancelled"})
        return self.store.get(owner, run_id)

    def approve(self, run_id, owner, approval_id):
        if self.store.get(owner, run_id)["status"] != "waiting_approval":
            raise HinaaError("RUN_NOT_WAITING_APPROVAL", "Run is not waiting for approval.", 409)
        state = self.state(run_id, owner)
        pending = state["pending"][0] if state["pending"] else None
        if not pending or pending.get("approvalId") != approval_id:
            raise HinaaError("APPROVAL_MISMATCH", "Approval does not match the pending step.", 409)
        ok, reason, _ = self.approvals.approve(token=approval_id, user_id=owner)
        if not ok:
            raise HinaaError("APPROVAL_DENIED", reason, 403)
        pending["approved"] = True
        self.save(run_id, state)
        self.launch(run_id, owner)
        return {"runId": run_id, "status": "resuming"}

    async def events(self, run_id, owner, after=0):
        cursor = after
        while True:
            rows = self.store.events(owner, run_id, cursor)
            for event in rows:
                cursor = event.seq
                yield event
            status = self.store.get(owner, run_id)["status"]
            if status in {s.value for s in TERMINAL} or status == "waiting_approval":
                if len(rows) == 1000:
                    continue
                return
            await asyncio.sleep(0.05)

    async def run(self, run_id, owner):
        state = self.state(run_id, owner)
        if CanonicalStatus(self.store.get(owner, run_id)["status"]) in TERMINAL:
            return
        request = TurnRequest.model_validate(state["request"])
        run = self.runtime.get_run(run_id, owner)
        plan = self.runtime.get_plan(run_id)
        if not run or not plan:
            raise HinaaError("RUN_NOT_FOUND", "Saved chat plan missing.", 404)
        host_token = policy.set_request_host(state["host"])
        owner_token = policy.set_run_owner(owner)
        task = asyncio.current_task()
        self.runtime.register_active_task(run_id, task)
        try:
            self.store.set_status(owner, run_id, "running")
            run.status = RunStatus.EXECUTING
            run.started_at = run.started_at or datetime.now(timezone.utc)
            self.runtime.persistence.save_run(run)
            run.cancellation_requested = False
            while True:
                snapshot = self.store.get(owner, run_id)
                if snapshot["status"] == "cancelled" or run.cancellation_requested:
                    return
                remaining = self.store.check_budget(owner, run_id)
                budget = Budget.model_validate(snapshot["budget"])
                if not state["pending"]:
                    if state["modelCalls"] >= budget.maxSteps + 1:
                        raise HinaaError(
                            "BUDGET_EXHAUSTED", "Model continuation limit reached.", 409
                        )
                    # A configured bound is reserved before each remote call. It is not claimed as actual provider billing.
                    if request.providerMode not in {"mock", "local"}:
                        bound = self.settings.agent_model_call_cost_bound_usd
                        if bound <= 0:
                            raise HinaaError(
                                "MODEL_COST_BOUND_REQUIRED",
                                "Configure a trusted per-call cost bound before autonomous remote model calls.",
                                409,
                            )
                        self.store.charge(owner, run_id, bound)
                        self.store.append(
                            owner,
                            run_id,
                            "budget.update",
                            {"reservedModelCostUsd": bound, "actualProviderCostUsd": None},
                        )
                    state["modelCalls"] += 1
                    self.save(run_id, state)
                    response = await asyncio.wait_for(
                        self.planner.propose(request, owner, state["observations"]),
                        timeout=remaining,
                    )
                    self.store.check_budget(owner, run_id)
                    self.store.append(
                        owner,
                        run_id,
                        "plan.created",
                        {
                            "modelCall": state["modelCalls"],
                            "toolCount": len(response.toolRequests),
                            "model": response.resolvedModel,
                        },
                    )
                    if not response.toolRequests:
                        response.runId = run_id
                        self.service._prepare_memory_update(response, request, owner)
                        for change in response.memoryChanges:
                            self.store.append(owner, run_id, "memory.created", change)
                        state["finalPlan"] = response.model_dump(mode="json")
                        self.save(run_id, state)
                        self.store.append(
                            owner, run_id, "text.delta", {"delta": response.displayText}
                        )
                        run.status = RunStatus.COMPLETED
                        run.completed_at = datetime.now(timezone.utc)
                        self.runtime.persistence.save_run(run)
                        self.store.set_status(owner, run_id, "succeeded")
                        self.store.append(owner, run_id, "run.finished", {"status": "succeeded"})
                        # One completed user turn, not a new conversation for each internal call.
                        self.service._persist_instant_turn(request, response, user_id=owner)
                        return
                    state["pending"] = [
                        {
                            "stepId": "step_" + uuid4().hex[:16],
                            "tool": call.toolName,
                            "arguments": call.parameters,
                        }
                        for call in response.toolRequests
                    ]
                    state["phase"] = "tools"
                    self.save(run_id, state)
                while state["pending"]:
                    remaining = self.store.check_budget(owner, run_id)
                    pending = state["pending"][0]
                    tier, arguments = classify(pending["tool"], pending["arguments"], self.settings)
                    verdict = policy.decide(pending["tool"], self.settings, state["host"])
                    if not verdict.permitted:
                        raise HinaaError(verdict.code, verdict.message, 403)
                    policy.check_arguments(pending["tool"], arguments)
                    step = next((s for s in plan.steps if s.step_id == pending["stepId"]), None)
                    if step is None:
                        step = PlanStep(
                            step_id=pending["stepId"],
                            plan_id=plan.plan_id,
                            sequence=len(plan.steps),
                            title=pending["tool"],
                            operation_type=OperationType.TOOL,
                            tool_name=pending["tool"],
                            tool_parameters=arguments,
                            maximum_attempts=1,
                        )
                        plan.steps.append(step)
                        self.runtime.persistence.save_plan(plan)
                    if tier not in {"read", "write_local"}:
                        if not pending.get("approvalId"):
                            challenge = self.approvals.issue(
                                user_id=owner,
                                tool_name=pending["tool"],
                                parameters={
                                    "runId": run_id,
                                    "stepId": step.step_id,
                                    "arguments": arguments,
                                },
                                run_id=run_id,
                            )
                            pending["approvalId"] = challenge.token
                            self.save(run_id, state)
                            step.status = StepState.AWAITING_CONFIRMATION
                            self.runtime.persistence.save_step(step)
                            self.store.append(
                                owner,
                                run_id,
                                "approval.requested",
                                {
                                    "approvalId": challenge.token,
                                    "stepId": step.step_id,
                                    "tool": step.tool_name,
                                    "arguments": arguments,
                                    "tier": tier,
                                    "expiresAt": challenge.expires_at,
                                },
                            )
                            return
                        if not pending.get("approved"):
                            self.store.set_status(owner, run_id, "waiting_approval")
                            return
                        if not pending.get("redeemed"):
                            ok, reason = self.approvals.redeem(
                                token=pending["approvalId"],
                                user_id=owner,
                                tool_name=pending["tool"],
                                parameters={
                                    "runId": run_id,
                                    "stepId": step.step_id,
                                    "arguments": arguments,
                                },
                            )
                            if not ok:
                                raise HinaaError("APPROVAL_DENIED", reason, 403)
                            pending["redeemed"] = True
                            self.save(run_id, state)
                    if tier not in {"read", "write_local"}:
                        self.runtime.tool_guard.permit(run, step, "chat")
                    step.status = StepState.RUNNING
                    step.started_at = datetime.now(timezone.utc)
                    self.runtime.persistence.save_step(step)
                    self.store.append(
                        owner,
                        run_id,
                        "step.started",
                        {
                            "stepId": step.step_id,
                            "tool": step.tool_name,
                            "arguments": arguments,
                            "tier": tier,
                        },
                    )

                    async def invoke():
                        return await invoke_registered(step.tool_name, step.tool_parameters)

                    result = await asyncio.wait_for(
                        self.runtime.execute_tool_step(run, step, invoke),
                        timeout=min(remaining, step.timeout_seconds),
                    )
                    step.result = result
                    step.status = StepState.COMPLETED
                    step.completed_at = datetime.now(timezone.utc)
                    self.runtime.persistence.save_step(step)
                    self.store.append(
                        owner,
                        run_id,
                        "step.finished",
                        {"stepId": step.step_id, "tool": step.tool_name, "result": result},
                    )
                    state["observations"].append(
                        {"stepId": step.step_id, "tool": step.tool_name, "result": result}
                    )
                    state["pending"].pop(0)
                    self.save(run_id, state)
                    # A real crash between completed step receipt and the following step.
                    if os.environ.get("HINAA_RUN_TESTING") == "1" and os.environ.get(
                        "HINAA_AGENT_TEST_BETWEEN_STEPS"
                    ):
                        from pathlib import Path

                        marker = Path(os.environ["HINAA_AGENT_TEST_BETWEEN_STEPS"])
                        temporary_marker = marker.with_suffix(marker.suffix + ".tmp")
                        temporary_marker.write_text(run_id, encoding="utf8")
                        temporary_marker.replace(marker)
                        await asyncio.Event().wait()
                state["phase"] = "model"
                self.save(run_id, state)
        except asyncio.CancelledError:
            snapshot = self.store.get(owner, run_id)
            if snapshot["status"] != "cancelled":
                self.store.set_status(owner, run_id, "paused")
                self.store.append(
                    owner,
                    run_id,
                    "step.finished",
                    {"status": "paused", "reason": "execution_interrupted"},
                )
            raise
        except Exception as error:
            code = getattr(error, "code", "AGENT_EXECUTION_FAILED")
            if isinstance(error, TimeoutError):
                code = "BUDGET_EXHAUSTED"
            status = "budget_exhausted" if code == "BUDGET_EXHAUSTED" else "failed"
            run.status = RunStatus.FAILED
            run.failure_code = code
            run.failure_message = getattr(error, "message", str(error))
            run.completed_at = datetime.now(timezone.utc)
            self.runtime.persistence.save_run(run)
            self.store.set_status(owner, run_id, status)
            self.store.append(
                owner,
                run_id,
                "error",
                {"code": code, "message": getattr(error, "message", str(error))},
            )
            self.store.append(owner, run_id, "run.finished", {"status": status})
        finally:
            policy.reset_run_owner(owner_token)
            policy.reset_request_host(host_token)
            self.runtime.unregister_active_task(run_id, task)
