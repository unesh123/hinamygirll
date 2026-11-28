from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Set

logger = logging.getLogger("hinaa.cognitive.structured_planning")

PlanStatus = Literal["pending", "in_progress", "completed", "blocked", "failed"]
StepExecutionStatus = Literal["pending", "running", "completed", "failed", "skipped", "blocked"]


@dataclass
class StructuredStep:
    step_id: str
    title: str
    skill_id: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    depends_on: List[str] = field(default_factory=list)
    status: StepExecutionStatus = "pending"
    risk_tier: int = 0
    acceptance_criteria: List[str] = field(default_factory=list)
    output: Optional[Any] = None
    error: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    duration_ms: Optional[int] = None


@dataclass
class StructuredPlan:
    id: str
    goal: str
    steps: List[StructuredStep] = field(default_factory=list)
    status: PlanStatus = "pending"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def get_step(self, step_id: str) -> Optional[StructuredStep]:
        for s in self.steps:
            if s.step_id == step_id:
                return s
        return None

    def get_ready_steps(self) -> List[StructuredStep]:
        """Return all pending steps whose prerequisite dependencies are completed."""
        completed_ids = {s.step_id for s in self.steps if s.status == "completed"}
        ready: List[StructuredStep] = []
        for s in self.steps:
            if s.status == "pending":
                if all(dep in completed_ids for dep in s.depends_on):
                    ready.append(s)
        return ready

    def has_circular_dependencies(self) -> bool:
        """Detect circular dependencies using depth-first search."""
        graph: Dict[str, List[str]] = {s.step_id: list(s.depends_on) for s in self.steps}
        visited: Set[str] = set()
        rec_stack: Set[str] = set()

        def dfs(node: str) -> bool:
            visited.add(node)
            rec_stack.add(node)
            for neighbor in graph.get(node, []):
                if neighbor not in visited:
                    if dfs(neighbor):
                        return True
                elif neighbor in rec_stack:
                    return True
            rec_stack.remove(node)
            return False

        for node in graph:
            if node not in visited:
                if dfs(node):
                    return True
        return False

    def update_step_status(
        self,
        step_id: str,
        status: StepExecutionStatus,
        output: Optional[Any] = None,
        error: Optional[str] = None,
        duration_ms: Optional[int] = None,
    ) -> bool:
        step = self.get_step(step_id)
        if not step:
            return False

        step.status = status
        if output is not None:
            step.output = output
        if error is not None:
            step.error = error
        if duration_ms is not None:
            step.duration_ms = duration_ms

        now_iso = datetime.now(timezone.utc).isoformat()
        if status == "running" and not step.started_at:
            step.started_at = now_iso
        elif status in ("completed", "failed", "blocked"):
            step.completed_at = now_iso

        self._refresh_plan_status()
        self.updated_at = now_iso
        return True

    def _refresh_plan_status(self) -> None:
        """Recalculate overall plan status from step statuses."""
        statuses = [s.status for s in self.steps]
        if not statuses:
            self.status = "pending"
            return

        if any(st == "failed" for st in statuses):
            self.status = "failed"
        elif any(st == "blocked" for st in statuses):
            self.status = "blocked"
        elif all(st == "completed" for st in statuses):
            self.status = "completed"
        elif any(st in ("running", "completed") for st in statuses):
            self.status = "in_progress"
        else:
            self.status = "pending"


class StructuredPlanningEngine:
    """Orchestrates structured plan generation, dependency resolution, and execution tracking."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._plans: Dict[str, StructuredPlan] = {}

    def create_plan_from_goal(self, goal: str, context: Optional[Dict[str, Any]] = None) -> StructuredPlan:
        """Decompose a high-level goal into structured steps with dependency DAG."""
        with self._lock:
            plan_id = f"plan_{uuid.uuid4().hex[:10]}"
            text = goal.strip().lower()
            steps: List[StructuredStep] = []

            if any(kw in text for kw in ("build", "create", "website", "app", "scaffold")):
                s1 = StructuredStep(
                    step_id="step_scaffold",
                    title="Scaffold project workspace and dependencies",
                    skill_id="scaffold_software_project",
                    parameters={"goal": goal},
                    depends_on=[],
                    acceptance_criteria=["Directory created", "package.json / pyproject.toml present"],
                )
                s2 = StructuredStep(
                    step_id="step_code",
                    title="Implement core components and business logic",
                    skill_id="code_generator",
                    parameters={"goal": goal},
                    depends_on=[s1.step_id],
                    acceptance_criteria=["Components written", "Routes registered"],
                )
                s3 = StructuredStep(
                    step_id="step_test",
                    title="Execute test suite and verify build",
                    skill_id="run_tests",
                    parameters={"goal": goal},
                    depends_on=[s2.step_id],
                    acceptance_criteria=["Tests passing with 0 failures", "Build compiles cleanly"],
                )
                steps = [s1, s2, s3]
            elif any(kw in text for kw in ("audit", "security", "scan", "vulnerability")):
                s1 = StructuredStep(
                    step_id="step_inspect",
                    title="Audit codebase entrypoints and authentication routes",
                    skill_id="security_auditor",
                    parameters={"goal": goal},
                    depends_on=[],
                    acceptance_criteria=["All endpoints mapped", "Auth coverage verified"],
                )
                s2 = StructuredStep(
                    step_id="step_remediate",
                    title="Apply sandbox boundaries and input sanitization",
                    skill_id="code_remediation",
                    parameters={"goal": goal},
                    depends_on=[s1.step_id],
                    acceptance_criteria=["Sandbox invariants enforced", "No path traversal vulnerabilities"],
                )
                steps = [s1, s2]
            else:
                s1 = StructuredStep(
                    step_id="step_research",
                    title="Research task context and verify requirements",
                    skill_id="research_agent",
                    parameters={"goal": goal},
                    depends_on=[],
                    acceptance_criteria=["Relevant documentation gathered", "Target scope confirmed"],
                )
                s2 = StructuredStep(
                    step_id="step_execute",
                    title="Execute targeted changes",
                    skill_id="task_actuator",
                    parameters={"goal": goal},
                    depends_on=[s1.step_id],
                    acceptance_criteria=["Requested action completed successfully"],
                )
                steps = [s1, s2]

            plan = StructuredPlan(id=plan_id, goal=goal, steps=steps)
            self._plans[plan.id] = plan
            logger.info("Created structured plan %s with %d steps for goal: %s", plan.id, len(steps), goal[:50])
            return plan

    def get_plan(self, plan_id: str) -> Optional[StructuredPlan]:
        with self._lock:
            return self._plans.get(plan_id)

    def list_plans(self) -> List[StructuredPlan]:
        with self._lock:
            return list(self._plans.values())

    def update_step(
        self,
        plan_id: str,
        step_id: str,
        status: StepExecutionStatus,
        output: Optional[Any] = None,
        error: Optional[str] = None,
        duration_ms: Optional[int] = None,
    ) -> Optional[StructuredPlan]:
        with self._lock:
            plan = self._plans.get(plan_id)
            if not plan:
                return None
            success = plan.update_step_status(step_id, status, output, error, duration_ms)
            if not success:
                return None
            return plan


# Global singleton
_GLOBAL_PLANNING_ENGINE: Optional[StructuredPlanningEngine] = None
_GLOBAL_PLANNING_LOCK = threading.RLock()


def get_planning_engine() -> StructuredPlanningEngine:
    global _GLOBAL_PLANNING_ENGINE
    if _GLOBAL_PLANNING_ENGINE is None:
        with _GLOBAL_PLANNING_LOCK:
            if _GLOBAL_PLANNING_ENGINE is None:
                _GLOBAL_PLANNING_ENGINE = StructuredPlanningEngine()
    return _GLOBAL_PLANNING_ENGINE
