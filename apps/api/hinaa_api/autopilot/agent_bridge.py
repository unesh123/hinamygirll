"""Run a scheduled goal through Hina's real chat agent loop.

Before this, AutopilotService was built without an executor, so every generic
schedule ("every morning, check my repo and summarise it") failed with
AUTOPILOT_EXECUTOR_NOT_CONNECTED. This bridge hands the goal to the same
ChatLoop that serves autonomous chat, so a scheduled run gets the same tool
policy, approval gate, budget, cancellation, crash recovery and receipts as a
run the owner starts by hand. Nothing here bypasses an approval: a step that
needs one parks the job in WAITING_APPROVAL with the chat run id attached.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

from ..models import TurnRequest
from ..runs.contracts import Budget

TERMINAL_STATUSES = {"succeeded", "failed", "cancelled", "budget_exhausted"}
_SAFE_ID = re.compile(r"[^A-Za-z0-9_-]")


def _safe_id(value: str, limit: int = 80) -> str:
    return _SAFE_ID.sub("-", value)[:limit] or "autopilot"


class ChatLoopGoalRunner:
    """Start a chat-loop run for a job's goal and wait for its outcome."""

    def __init__(self, chat_loop: Any, settings: Any, *, poll_seconds: float = 0.5,
                 timeout_seconds: float | None = None):
        self.chat_loop = chat_loop
        self.settings = settings
        self.poll_seconds = poll_seconds
        self.timeout_seconds = timeout_seconds

    def _budget(self) -> Budget:
        s = self.settings
        return Budget(
            maxSteps=int(getattr(s, "agent_max_steps", 12)),
            maxWallMs=int(float(getattr(s, "agent_run_timeout_seconds", 300)) * 1000),
            maxCostUsd=float(getattr(s, "agent_default_max_cost_usd", 0) or 0),
        )

    def _request(self, job: Any, goal: str) -> TurnRequest:
        session = _safe_id("autopilot-" + (job.schedule_id or job.job_id))
        return TurnRequest(
            sessionId=session,
            text=goal,
            agentMode=True,
            responseMode="automation",
            providerMode=getattr(self.settings, "provider_mode", "mock"),
            # The job id keeps a retried attempt on the same run instead of
            # starting a second one for the same fire.
            clientRequestId=_safe_id("ap-" + job.job_id),
            userId=job.owner_user_id,
        )

    def _summary(self, run_id: str, owner: str) -> str | None:
        try:
            plan = (self.chat_loop.state(run_id, owner) or {}).get("finalPlan") or {}
        except Exception:
            return None
        for key in ("text", "displayText", "spokenText", "summary"):
            value = plan.get(key) if isinstance(plan, dict) else None
            if isinstance(value, str) and value.strip():
                return value.strip()[:2000]
        return None

    async def run_goal(self, job: Any) -> dict[str, Any]:
        goal = str((job.metadata or {}).get("goal") or "").strip()
        if not goal:
            return {"status": "FAILED", "error": "AUTOPILOT_GOAL_MISSING: the schedule has no goal text"}
        owner = job.owner_user_id
        if not owner:
            return {"status": "FAILED", "error": "AUTOPILOT_OWNER_MISSING: a scheduled run needs an owner"}

        run_id = self.chat_loop.start(self._request(job, goal), owner, None, self._budget())
        limit = self.timeout_seconds
        if limit is None:
            limit = float(getattr(self.settings, "agent_run_timeout_seconds", 300)) + 30
        deadline = time.monotonic() + limit

        while True:
            status = str(self.chat_loop.store.get(owner, run_id)["status"])
            if status == "succeeded":
                return {"status": "COMPLETED", "runId": run_id, "summary": self._summary(run_id, owner)}
            if status == "waiting_approval":
                return {"status": "WAITING_APPROVAL", "runId": run_id}
            if status in TERMINAL_STATUSES:
                return {"status": "FAILED", "runId": run_id, "error": f"AUTOPILOT_RUN_{status.upper()}"}
            if time.monotonic() >= deadline:
                try:
                    self.chat_loop.cancel(run_id, owner)
                except Exception:
                    pass
                return {"status": "FAILED", "runId": run_id, "error": "AUTOPILOT_RUN_TIMEOUT"}
            await asyncio.sleep(self.poll_seconds)
