"""Shared bindings formerly captured by create_app's nested route closures."""

from __future__ import annotations


class RouteContext:
    """Keep late-bound route/helper references and per-application service identity."""

    _names = frozenset(
        [
            "AgentEvent",
            "AgentPlan",
            "AgentRun",
            "OperationType",
            "PlanStep",
            "RunStatus",
            "WorldModel",
            "_agent_user_ids",
            "_creative_estimate",
            "_execute_registered_tool",
            "_resolve_user_id",
            "_resolved_tool_owner",
            "_runtime_event_payload",
            "_schedule_project_run",
            "_wait_image_job",
            "_workspace_user_id",
            "active_settings",
            "agent_runtime",
            "app",
            "asset_store",
            "astra_runtime",
            "avatar_assets",
            "chat_loop",
            "cognitive_kernel",
            "conversation_auth",
            "creative_budget",
            "durable_task_bridge",
            "get_data_lake",
            "get_policy_engine",
            "get_resilient_router",
            "memory_service",
            "org_gate",
            "project_tasks",
            "readiness",
            "realtime",
            "require_auth",
            "run_approvals",
            "run_store",
            "service",
            "session_bridge",
            "session_factory",
            "task_service",
            "tool_run_id",
            "tool_tasks",
            "workspace_service",
        ]
    )

    def bind(self, values):
        for name in self._names:
            if name in values:
                setattr(self, name, values[name])
