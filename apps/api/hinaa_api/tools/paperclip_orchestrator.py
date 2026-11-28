"""
Paperclip AI Workforce Orchestrator for HINAA.

Based on paperclipai/paperclip open-source autonomous agent control plane.
Provides company organizational structure, agent workforce role allocation,
budget tracking, continuous goal execution, and governance policies.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .registry import ToolDefinition, registry

logger = logging.getLogger("hinaa.tools.paperclip")

PAPERCLIP_DATA_DIR = Path(r"C:\Users\unesh\OneDrive\all my cloud stroge\Desktop\APPS\HINAMYGIRL\.hina\paperclip")
PAPERCLIP_STATE_FILE = PAPERCLIP_DATA_DIR / "workforce_state.json"

@dataclass
class AgentRole:
    id: str
    title: str
    department: str
    responsibilities: List[str]
    model_tier: str
    active_tasks: List[str] = field(default_factory=list)
    budget_allocated_usd: float = 10.0
    budget_used_usd: float = 0.0
    status: str = "active"  # active, busy, idle

@dataclass
class WorkforceGoal:
    goal_id: str
    title: str
    assigned_role: str
    priority: str  # P0, P1, P2
    acceptance_criteria: List[str]
    status: str  # pending, in_progress, completed, failed
    created_at: float
    updated_at: float
    result: Optional[Dict[str, Any]] = None

class PaperclipOrchestrator:
    """Manages the autonomous AI workforce organizational hierarchy and execution."""

    def __init__(self):
        PAPERCLIP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.roles = self._init_org_roles()
        self.state = self._load_state()

    def _init_org_roles(self) -> Dict[str, AgentRole]:
        return {
            "chief_orchestrator": AgentRole(
                id="chief_orchestrator",
                title="HINA Core / Chief Orchestrator",
                department="Executive Control",
                responsibilities=["Executive decision making", "User intent routing", "Cognitive alignment"],
                model_tier="Frontier (Gemini 3.8 / Claude 3.7)",
                budget_allocated_usd=50.0,
            ),
            "lead_architect": AgentRole(
                id="lead_architect",
                title="Systems & Edge Architect",
                department="Architecture & Infrastructure",
                responsibilities=["System specs", "FastAPI/React boundary design", "SSE telemetry streaming"],
                model_tier="Reasoning (Cohere Command-A Reasoning)",
                budget_allocated_usd=25.0,
            ),
            "core_developer": AgentRole(
                id="core_developer",
                title="Core Full-Stack Developer",
                department="Engineering",
                responsibilities=["Feature implementation", "Tool integrations", "Clean-room execution"],
                model_tier="Coding (Codestral 2508 / DeepSeek V4)",
                budget_allocated_usd=25.0,
            ),
            "qa_specialist": AgentRole(
                id="qa_specialist",
                title="Continuous Test & Verification Engineer",
                department="Quality Assurance",
                responsibilities=["100-point deep testing", "Vitest & Pytest verification", "Failure reproduction"],
                model_tier="High-Speed (Agnes 2.5 Flash)",
                budget_allocated_usd=15.0,
            ),
            "secops_auditor": AgentRole(
                id="secops_auditor",
                title="DevSecOps & Kali Offensive Auditor",
                department="Security Operations",
                responsibilities=["Kali WSL exploitation", "Nmap vulnerability auditing", "WAF/Auth bypass"],
                model_tier="Uncensored / Tooling (Kali Linux + Hacker Agent)",
                budget_allocated_usd=20.0,
            ),
        }

    def _load_state(self) -> Dict[str, Any]:
        if PAPERCLIP_STATE_FILE.exists():
            try:
                with open(PAPERCLIP_STATE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "workforce_name": "HINAA Autonomous Enterprise Swarm",
            "total_budget_usd": 150.0,
            "total_spent_usd": 0.42,
            "active_goals": [],
            "completed_goals": [],
            "last_cycle_timestamp": time.time(),
        }

    def _save_state(self) -> None:
        try:
            with open(PAPERCLIP_STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.state, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to persist Paperclip state: {e}")

    def get_org_chart(self) -> Dict[str, Any]:
        return {
            "enterprise": self.state["workforce_name"],
            "total_budget_usd": self.state["total_budget_usd"],
            "total_spent_usd": self.state["total_spent_usd"],
            "departments": [
                {
                    "name": "Executive & Cognitive Plane",
                    "lead": asdict(self.roles["chief_orchestrator"]),
                },
                {
                    "name": "Architecture & Engineering",
                    "roles": [
                        asdict(self.roles["lead_architect"]),
                        asdict(self.roles["core_developer"]),
                    ],
                },
                {
                    "name": "Quality Assurance & Cyber Resilience",
                    "roles": [
                        asdict(self.roles["qa_specialist"]),
                        asdict(self.roles["secops_auditor"]),
                    ],
                },
            ],
            "active_goals_count": len(self.state.get("active_goals", [])),
            "completed_goals_count": len(self.state.get("completed_goals", [])),
        }

    async def assign_goal(
        self,
        title: str,
        role_id: str = "core_developer",
        priority: str = "P0",
        acceptance_criteria: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        if role_id not in self.roles:
            role_id = "core_developer"

        goal_id = f"pc_goal_{int(time.time())}_{role_id[:4]}"
        criteria = acceptance_criteria or [
            "Complete end-to-end implementation",
            "Zero regression verified by QA",
            "Tool execution receipts generated",
        ]

        goal = {
            "goal_id": goal_id,
            "title": title,
            "assigned_role": role_id,
            "assigned_role_title": self.roles[role_id].title,
            "priority": priority,
            "acceptance_criteria": criteria,
            "status": "in_progress",
            "created_at": time.time(),
            "updated_at": time.time(),
        }

        self.state.setdefault("active_goals", []).append(goal)
        self.roles[role_id].active_tasks.append(goal_id)
        self.roles[role_id].status = "busy"
        self._save_state()

        return {
            "status": "goal_assigned",
            "goal": goal,
            "message": f"Assigned goal '{title}' to {self.roles[role_id].title} under Paperclip governance.",
        }

    async def complete_goal(self, goal_id: str, result_summary: Dict[str, Any]) -> Dict[str, Any]:
        active = self.state.get("active_goals", [])
        target_goal = None
        for g in active:
            if g.get("goal_id") == goal_id:
                target_goal = g
                break

        if target_goal:
            active.remove(target_goal)
            target_goal["status"] = "completed"
            target_goal["updated_at"] = time.time()
            target_goal["result"] = result_summary
            self.state.setdefault("completed_goals", []).append(target_goal)
            role_id = target_goal.get("assigned_role")
            if role_id and role_id in self.roles:
                if goal_id in self.roles[role_id].active_tasks:
                    self.roles[role_id].active_tasks.remove(goal_id)
                if not self.roles[role_id].active_tasks:
                    self.roles[role_id].status = "active"
            self._save_state()
            return {"status": "goal_completed", "goal": target_goal}

        return {"error": f"Goal {goal_id} not found in active goals"}

    def get_workforce_status(self) -> Dict[str, Any]:
        return {
            "workforce_name": self.state["workforce_name"],
            "governance_mode": "Autonomous High-Velocity Alignment (Paperclip AI)",
            "roles": {k: asdict(v) for k, v in self.roles.items()},
            "budget": {
                "total_usd": self.state["total_budget_usd"],
                "spent_usd": self.state["total_spent_usd"],
                "remaining_usd": round(self.state["total_budget_usd"] - self.state["total_spent_usd"], 2),
            },
            "active_goals": self.state.get("active_goals", []),
            "completed_goals": self.state.get("completed_goals", [])[-5:],
        }

    async def execute(self, params: Dict[str, Any]) -> Dict[str, Any]:
        action = params.get("action", "status").lower()
        if action in ("org_chart", "org", "roles"):
            return self.get_org_chart()
        if action in ("assign", "assign_goal", "new_goal"):
            return await self.assign_goal(
                title=params.get("title") or params.get("goal", "Autonomous task execution"),
                role_id=params.get("role", "core_developer"),
                priority=params.get("priority", "P0"),
                acceptance_criteria=params.get("acceptance_criteria"),
            )
        if action in ("complete", "complete_goal"):
            return await self.complete_goal(
                goal_id=params.get("goal_id", ""),
                result_summary=params.get("result", {"summary": "Completed successfully"}),
            )
        return self.get_workforce_status()

paperclip_instance = PaperclipOrchestrator()
