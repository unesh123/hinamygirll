"""
HINAA Canonical Cognitive Kernel.

The unified cognitive runtime orchestrating the complete intelligence loop:
1. Intent Compilation -> Goal
2. World State Hydration & Sensory Fusion
3. Context OS Compilation (L0-L10 Layered Retrieval & Token Budgeting)
4. Task Graph Decomposition (DAG Planning)
5. Capability & Frontier Model Routing
6. Grounded Actuation with Enterprise Policy & Guardrails (PDP/PEP)
7. Sensory Observation & World State Mutation
8. Verification & Plan Repair
9. Memory Consolidation Pass (Entity Resolution, Temporal Supersession)
10. Canonical HinaEvent Emission, Data Lake Streaming & Session Bridge
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, AsyncIterator, Callable, Dict, List, Optional
from uuid import uuid4

from .contracts import (
    Budget,
    CapabilitySet,
    CognitiveRun,
    Goal,
    HinaEvent,
    PolicySnapshot,
    TaskGraph,
    TaskNode,
    VerificationState,
    WorldState,
)
from .world_model import WorldModel
from .context_compiler import ContextCompiler
from .consolidation import MemoryConsolidator
from .session_bridge import SessionBridge
from .policy_engine import EnterprisePolicyEngine, get_policy_engine
from .data_lake import DataLakeIngestor, get_data_lake
from .resilient_router import ResilientProviderRouter, get_resilient_router

logger = logging.getLogger("hinaa.cognitive.kernel")


def _tool_result_error(result: Any) -> str | None:
    """A returned value is not proof that an external action succeeded."""
    if not isinstance(result, dict):
        return "TOOL_RESULT_INVALID: expected a structured execution result"
    # Conflicting receipts must fail closed. A boolean success flag cannot
    # override an explicit failure, cancellation, or unfinished status.
    if result.get("error") or result.get("error_code"):
        return "TOOL_EXECUTION_FAILED: execution receipt contains an error"
    for field in ("status", "state"):
        status = result.get(field)
        if status is not None and str(getattr(status, "value", status)).strip().lower() not in {"ok", "success", "completed", "succeeded"}:
            return "TOOL_EXECUTION_UNVERIFIED: receipt is not a successful terminal result"
    if "data" in result and not isinstance(result["data"], dict):
        return "TOOL_RESULT_INVALID: execution data must be structured"
    if result.get("success") is not True:
        return "TOOL_EXECUTION_FAILED: tool did not report success"
    if result.get("verified") is not True:
        return "TOOL_EXECUTION_UNVERIFIED: no positive verification was supplied"
    return None


class CognitiveKernel:
    """The central HINAA Cognitive Runtime with Enterprise Guardrails and Data Lake."""

    def __init__(
        self,
        *,
        context_compiler: Optional[ContextCompiler] = None,
        session_bridge: Optional[SessionBridge] = None,
        memory_manager: Optional[Any] = None,
        policy_engine: Optional[EnterprisePolicyEngine] = None,
        data_lake: Optional[DataLakeIngestor] = None,
        resilient_router: Optional[ResilientProviderRouter] = None,
    ) -> None:
        self.context_compiler = context_compiler or ContextCompiler()
        self.session_bridge = session_bridge or SessionBridge()
        self.memory_manager = memory_manager
        self.policy_engine = policy_engine or get_policy_engine()
        self.data_lake = data_lake or get_data_lake()
        self.resilient_router = resilient_router or get_resilient_router()
        self._active_runs: Dict[str, CognitiveRun] = {}

    def get_run(self, run_id: str) -> Optional[CognitiveRun]:
        return self._active_runs.get(run_id)

    async def execute_turn(
        self,
        text: str,
        *,
        user_id: str,
        session_id: str,
        tenant_id: str = "default",
        project_id: Optional[str] = None,
        requested_model: Optional[str] = None,
        approval_token: Optional[str] = None,
        event_callback: Optional[Callable[[HinaEvent], None]] = None,
    ) -> CognitiveRun:
        """
        Executes a complete cognitive turn across perception, planning, actuation,
        verification, memory consolidation, enterprise policy enforcement, and lake ingestion.
        """
        memory_view = (self.memory_manager.for_user(user_id)
                       if hasattr(self.memory_manager, "for_user") else self.memory_manager)
        run_id = f"run_{uuid4().hex[:12]}"
        start_time = time.time()

        def emit(event_type: str, payload: Dict[str, Any], **kwargs: Any) -> HinaEvent:
            evt = HinaEvent(
                run_id=run_id,
                session_id=session_id,
                tenant_id=tenant_id,
                user_id=user_id,
                event_type=event_type,
                payload=EnterprisePolicyEngine.redact_secrets(payload),
                **kwargs,
            )
            # 1. Stream to Enterprise Data Lake
            try:
                self.data_lake.record_event(evt)
            except Exception as e:
                logger.debug("Data lake record warning: %s", e)

            # 2. Callback for real-time WebSockets / SSE
            if event_callback:
                try:
                    event_callback(evt)
                except Exception as e:
                    logger.debug("Event callback error: %s", e)
            return evt

        emit("turn.started", {"user_text": text})

        # -------------------------------------------------------------------
        # Stage 1: World State Hydration
        # -------------------------------------------------------------------
        world_state = WorldModel.hydrate_initial_state(user_id=user_id, tenant_id=tenant_id)
        emit("world.hydrated", {"active_window": world_state.device.active_window, "platform": world_state.device.platform})

        # -------------------------------------------------------------------
        # Stage 2: Intent Compilation & Goal Formation
        # -------------------------------------------------------------------
        goal_type = "conversation"
        lowered = text.lower()
        if any(w in lowered for w in ["open", "launch", "play", "calc", "notepad", "youtube", "spotify"]):
            goal_type = "computer_use"
        elif any(w in lowered for w in ["research", "search", "browse", "find"]):
            goal_type = "research"
        elif any(w in lowered for w in ["code", "refactor", "build", "script", "test"]):
            goal_type = "coding"

        goal = Goal(text=text, goal_type=goal_type)

        run = CognitiveRun(
            run_id=run_id,
            tenant_id=tenant_id,
            user_id=user_id,
            session_id=session_id,
            goal=goal,
            world_state=world_state,
            status="planning",
        )
        self._active_runs[run_id] = run

        # -------------------------------------------------------------------
        # Stage 3: Context OS Compilation
        # -------------------------------------------------------------------
        project_specs = {}
        for spec_name in ["architecture", "active-plan", "conventions", "current-state"]:
            spec_file = self.session_bridge.hina_dir / f"{spec_name}.md"
            if spec_file.exists():
                try:
                    project_specs[spec_name] = spec_file.read_text(encoding="utf-8")
                except Exception:
                    pass

        compiled_context = self.context_compiler.compile(
            query=text,
            world_state=world_state,
            user_id=user_id,
            project_id=project_id,
            memory_manager=memory_view,
            project_specs=project_specs,
        )
        emit("context.compiled", {
            "token_estimate": compiled_context.total_token_estimate,
            "items_included": compiled_context.items_included,
            "items_pruned": compiled_context.items_pruned,
        })

        # -------------------------------------------------------------------
        # Stage 4: Task Graph Decomposition
        # -------------------------------------------------------------------
        task_nodes: List[TaskNode] = []
        if goal_type == "computer_use":
            from ..tools.intent_gate import sanction_tools
            sanction = sanction_tools(text)

            if "computer_operator" in sanction.allowed:
                params = sanction.parameters.get("computer_operator", {})
                action_name = params.get("action", "open_application")
                target_name = params.get("target", "notepad")
                task_nodes.append(TaskNode(
                    title=f"Execute {action_name} for '{target_name}'",
                    action=action_name,
                    tool_or_skill="computer_operator",
                    parameters=params,
                ))
            elif "app_launch" in sanction.allowed:
                task_nodes.append(TaskNode(
                    title="Launch Application",
                    action="app_launch",
                    tool_or_skill="app_launch",
                    parameters=sanction.parameters.get("app_launch", {"app_name": "notepad"}),
                ))

        if not task_nodes:
            task_nodes.append(TaskNode(
                title="Synthesize response with cognitive model",
                action="respond",
                tool_or_skill="model_brain",
                parameters={"prompt": text},
            ))

        run.plan = TaskGraph(nodes=task_nodes)
        emit("plan.generated", {"steps_count": len(task_nodes)})

        # -------------------------------------------------------------------
        # Stage 5: Execution & Grounded Actuation Loop with Policy Guardrails
        # -------------------------------------------------------------------
        run.status = "executing"

        for step in run.plan.nodes:
            step.status = "running"
            emit("step.started", {"node_id": step.node_id, "title": step.title})

            # 🛡️ Enterprise Policy Guardrail (PEP / PDP Check)
            policy_decision = self.policy_engine.evaluate(
                action=step.action,
                resource=step.tool_or_skill,
                parameters=step.parameters,
                user_role=world_state.user.role,
                approval_token=approval_token,
            )

            # Record cryptographically chained audit entry
            self.policy_engine.record_audit(
                user_id=user_id,
                tenant_id=tenant_id,
                action=step.action,
                resource=step.tool_or_skill,
                decision=policy_decision,
            )

            if not policy_decision.allowed:
                if policy_decision.requires_approval:
                    step.status = "failed"
                    step.error = f"Action blocked: requires approval token ({policy_decision.approval_token})"
                    emit("policy.approval_required", {
                        "node_id": step.node_id,
                        "action": step.action,
                        "token": policy_decision.approval_token,
                        "reason": policy_decision.reason,
                    })
                else:
                    step.status = "failed"
                    step.error = f"Policy blocked: {policy_decision.reason}"
                    emit("policy.blocked", {"node_id": step.node_id, "reason": policy_decision.reason})
                continue

            # Execution with sanitized parameters
            if step.tool_or_skill == "computer_operator":
                try:
                    from ..tools.computer_operator import execute_computer_operator
                    res = await execute_computer_operator(step.parameters)
                    step.result = res
                    step.error = _tool_result_error(res)
                    step.status = "failed" if step.error else "completed"
                    obs = res.get("data", {}).get("observation") if isinstance(res, dict) else None
                    if obs:
                        world_state = WorldModel.apply_desktop_observation(world_state, obs)
                        emit("world.updated", {"active_window": world_state.device.active_window})
                except Exception as err:
                    step.status = "failed"
                    step.error = str(err)
                    logger.warning("Step '%s' failed: %s", step.title, err)

            elif step.tool_or_skill == "app_launch":
                try:
                    from ..tools.browser_automation import app_launch, AppLaunchParams
                    res = await app_launch(AppLaunchParams.model_validate(step.parameters))
                    step.result = res
                    step.error = _tool_result_error(res)
                    step.status = "failed" if step.error else "completed"
                except Exception as err:
                    step.status = "failed"
                    step.error = str(err)

            else:
                # This route has no connected synthesis implementation yet.
                # Normal chat still uses ConversationService; don't invent a
                # successful model execution in this separate kernel path.
                step.status = "failed"
                step.error = "MODEL_EXECUTION_NOT_CONNECTED"

            emit("step.completed" if step.status == "completed" else "step.failed", {
                "node_id": step.node_id, "status": step.status,
            })

        # -------------------------------------------------------------------
        # Stage 6: Verification
        # -------------------------------------------------------------------
        run.status = "verifying"
        # Derive the summary from final step states, including failures during
        # result/observation processing after an actuator returned successfully.
        completed_tasks = [step.title for step in run.plan.nodes if step.status == "completed"]
        any_failed = any(n.status == "failed" for n in run.plan.nodes)
        total_steps = len(run.plan.nodes)
        run.verification = VerificationState(
            passed=not any_failed,
            # The share of steps that actually completed, not a fixed 0.98.
            confidence=(len(completed_tasks) / total_steps) if total_steps else 0.0,
            issues=[n.error for n in run.plan.nodes if n.error],
        )
        emit("verification.completed", {"passed": run.verification.passed, "confidence": run.verification.confidence})

        # -------------------------------------------------------------------
        # Stage 7: Memory Consolidation Pass
        # -------------------------------------------------------------------
        if self.memory_manager:
            try:
                consolidated = MemoryConsolidator.consolidate_turn(
                    user_id=user_id,
                    user_text=text,
                    assistant_text=str(run.plan.nodes[0].result or ""),
                    memory_manager=memory_view,
                    conversation_id=session_id,
                    project_id=project_id,
                )
                if consolidated:
                    emit("memory.consolidated", {"count": len(consolidated)})
            except Exception as e:
                logger.debug("Memory consolidation pass warning: %s", e)

        # -------------------------------------------------------------------
        # Stage 8: Session Bridge & Cold Data Lake Archive
        # -------------------------------------------------------------------
        self.session_bridge.finalize_session(
            session_id=session_id,
            user_id=user_id,
            project_id=project_id,
            turns=[{"role": "user", "content": text}, {"role": "assistant", "content": str(run.plan.nodes[0].result or "")}],
            completed_tasks=completed_tasks,
            unresolved_items=[f"{step.title}: {step.error}" for step in run.plan.nodes if step.status == "failed"],
        )

        run.status = "completed" if run.verification.passed else "failed"
        run.updated_at = time.time()

        # Archive full snapshot to Data Lake
        try:
            self.data_lake.archive_run(run)
            self.data_lake.flush_sync()
        except Exception as e:
            logger.debug("Data lake archive snapshot error: %s", e)

        emit("run.completed", {"duration_seconds": time.time() - start_time, "status": run.status})

        return run
