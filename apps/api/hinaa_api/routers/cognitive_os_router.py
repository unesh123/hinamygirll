"""Cognitive OS, Workstreams A-G & P0-P4 FastAPI router."""

from __future__ import annotations

import secrets
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse


async def _require_hina_token(request: Request) -> None:
    """Validate local desktop/CLI bearer or X-HINA-Token on Cognitive OS routes."""
    from ..integrations.desktop_bridge_auth import get_hina_token

    expected_token = get_hina_token(create=True)
    provided_token = request.headers.get("X-HINA-Token") or request.query_params.get("token")
    if not provided_token:
        auth_hdr = (request.headers.get("Authorization") or "").strip()
        if auth_hdr.startswith("Bearer "):
            provided_token = auth_hdr[7:].strip()
        elif auth_hdr:
            provided_token = auth_hdr
    if not provided_token or not secrets.compare_digest(provided_token.strip(), expected_token.strip()):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized: invalid or missing X-HINA-Token",
        )


router = APIRouter(tags=["Cognitive OS"], dependencies=[Depends(_require_hina_token)])


def _ws_root(request: Request) -> str:
    settings = getattr(getattr(request.app, "state", None), "settings", None)
    return str(getattr(settings, "workspace_root", None) or ".")


def _settings(request: Request) -> Any:
    return getattr(getattr(request.app, "state", None), "settings", None)


# ── Router Hierarchy & Selection ─────────────────────────────────────────────


@router.get("/router/hierarchy")
async def get_router_hierarchy(request: Request) -> dict[str, Any]:
    from ..providers.auto_router import AutoRouterLLMProvider

    active_settings = _settings(request)
    router_provider = AutoRouterLLMProvider(settings=active_settings)
    return {
        "mode": getattr(active_settings, "provider_mode", "auto"),
        "active_model": getattr(active_settings, "active_claude_model", "claude-3-7-sonnet-20250219"),
        "hierarchy": router_provider.get_hierarchy_status(),
        "default_hierarchy": [
            {"tier": "primary", "provider": "claude", "model": "claude-3-7-sonnet-20250219", "desc": "Claude via Anthropic API"},
            {"tier": "secondary", "provider": "gemini", "model": "gemini-3.5-flash", "desc": "Gemini via Google GenAI"},
            {"tier": "terminal", "provider": "mock", "model": "mock", "desc": "Deterministic local fallback"},
        ],
    }


@router.get("/router/status")
async def get_router_status(request: Request) -> dict[str, Any]:
    from ..cognitive import get_resilient_router
    from ..providers.auto_router import AutoRouterLLMProvider

    resilient = get_resilient_router()
    router_provider = AutoRouterLLMProvider(settings=_settings(request))
    return {
        "providers": resilient.get_all_statuses(),
        "healthy_chain": resilient.select_healthy_provider_chain(),
        "hierarchy": router_provider.get_hierarchy_status(),
    }


@router.post("/router/select")
async def select_router_model(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    active_settings = _settings(request)
    mode = str(body.get("mode", "auto"))
    model = body.get("model")
    if active_settings is not None:
        for attr, val in (("provider_mode", mode),):
            if hasattr(active_settings, attr):
                try:
                    setattr(active_settings, attr, val)
                except Exception:
                    pass
        if model and mode == "claude" and hasattr(active_settings, "claude_model"):
            active_settings.claude_model = model
        elif model and mode == "gemini" and hasattr(active_settings, "gemini_model"):
            active_settings.gemini_model = model
    return {
        "ok": True,
        "selected_mode": mode,
        "selected_model": model,
        "message": f"Router active mode set to {mode}" + (f" ({model})" if model else ""),
    }


@router.get("/router/models")
async def get_router_models(request: Request) -> dict[str, Any]:
    active_settings = _settings(request)
    return {
        "current_mode": getattr(active_settings, "provider_mode", "auto"),
        "providers": [
            {
                "id": "auto",
                "name": "Auto Router (Hierarchy Cascade)",
                "models": [{"id": "auto", "label": "Auto Hierarchy", "is_default": True}],
            },
            {
                "id": "claude",
                "name": "Anthropic Claude",
                "configured": bool(getattr(active_settings, "claude_configured", False)),
                "models": [
                    {"id": "claude-3-7-sonnet-20250219", "label": "Claude 3.7 Sonnet", "is_default": True},
                    {"id": "claude-3-5-sonnet-20241022", "label": "Claude 3.5 Sonnet"},
                ],
            },
            {
                "id": "gemini",
                "name": "Google Gemini",
                "configured": bool(getattr(active_settings, "gemini_configured", False)),
                "models": [
                    {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash", "is_default": True},
                    {"id": "gemini-3.5-flash", "label": "Gemini 3.5 Flash"},
                    {"id": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash Lite"},
                ],
            },
            {
                "id": "mock",
                "name": "Local Mock Fallback",
                "configured": True,
                "models": [{"id": "mock", "label": "Deterministic Mock", "is_default": True}],
            },
        ],
    }


# ── Model Tiering & Cost Controls ────────────────────────────────────────────


@router.get("/tiers")
async def get_model_tiers() -> dict[str, Any]:
    from ..cognitive.model_tiering import TIER_REGISTRY

    return {
        "tiers": [
            {
                "tier": t.name,
                "description": t.description,
                "claude_model": t.claude_model,
                "gemini_model": t.gemini_model,
                "max_input_tokens": t.max_input_tokens,
                "max_output_tokens": t.max_output_tokens,
                "target_latency_ms": t.target_latency_ms,
                "input_cost_per_million": t.input_cost_per_million,
                "output_cost_per_million": t.output_cost_per_million,
                "supports_extended_reasoning": t.supports_extended_reasoning,
            }
            for t in TIER_REGISTRY.values()
        ]
    }


@router.get("/tiers/cost/summary")
async def get_cost_summary() -> dict[str, Any]:
    from ..cognitive.model_tiering import get_cost_tracker

    return get_cost_tracker().get_summary()


@router.post("/tiers/cost/budget")
async def set_cost_budget(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.model_tiering import get_cost_tracker

    tracker = get_cost_tracker()
    tracker.set_budget(float(body.get("budget_usd", 5.0)))
    return {"ok": True, "session_budget_usd": tracker.session_budget_usd}


@router.post("/tiers/cost/reset")
async def reset_cost_summary() -> dict[str, Any]:
    from ..cognitive.model_tiering import get_cost_tracker

    get_cost_tracker().reset()
    return {"ok": True}


# ── Reasoning & Context Management ───────────────────────────────────────────


@router.get("/reasoning/config")
async def get_reasoning_config() -> dict[str, Any]:
    from ..cognitive.reasoning import get_thinking_manager

    mgr = get_thinking_manager()
    return {
        "default_thinking_budget": mgr.default_budget,
        "max_thinking_budget": mgr.max_budget,
        "effort_budgets": mgr.EFFORT_BUDGETS,
        "tier_budgets": mgr.TIER_BUDGETS,
    }


@router.post("/reasoning/config")
async def set_reasoning_config(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.reasoning import get_thinking_manager

    mgr = get_thinking_manager()
    if "max_thinking_budget" in body:
        mgr.max_budget = max(1024, int(body["max_thinking_budget"]))
    if "default_thinking_budget" in body:
        mgr.default_budget = max(0, min(int(body["default_thinking_budget"]), mgr.max_budget))
    return {"ok": True, "default_thinking_budget": mgr.default_budget, "max_thinking_budget": mgr.max_budget}


@router.get("/conversations/{conversation_id}/context")
async def get_conversation_context(conversation_id: str) -> dict[str, Any]:
    from ..cognitive.context_manager import get_context_window_manager

    return get_context_window_manager().get_telemetry(conversation_id)


@router.post("/conversations/{conversation_id}/compact")
async def compact_conversation_context(conversation_id: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    from ..cognitive.context_manager import get_context_window_manager

    mgr = get_context_window_manager()
    summary = mgr.compact(conversation_id, keep_fresh_turns=int(body.get("keep_turns", 3)), force=bool(body.get("force", True)))
    if summary is None:
        return {"ok": False, "telemetry": mgr.get_telemetry(conversation_id)}
    return {"ok": True, "summary": asdict(summary), "telemetry": mgr.get_telemetry(conversation_id)}


# ── Project Memory ───────────────────────────────────────────────────────────


@router.get("/project/memory")
async def list_project_memories(request: Request, category: str | None = None, tag: str | None = None) -> dict[str, Any]:
    from ..cognitive.project_memory import get_project_memory_store

    items = get_project_memory_store(_ws_root(request)).list_items(category=category, tag=tag)  # type: ignore[arg-type]
    return {"items": [asdict(i) for i in items], "count": len(items)}


@router.post("/project/memory")
async def create_project_memory(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.project_memory import get_project_memory_store

    item = get_project_memory_store(_ws_root(request)).add_item(
        category=body.get("category", "fact"),
        title=body.get("title", "Untitled"),
        content=body.get("content", ""),
        tags=body.get("tags", []),
        pinned=bool(body.get("pinned", False)),
    )
    return {"ok": True, "item": asdict(item)}


@router.get("/project/memory/{item_id}")
async def get_project_memory_item(request: Request, item_id: str) -> dict[str, Any]:
    from ..cognitive.project_memory import get_project_memory_store

    item = get_project_memory_store(_ws_root(request)).get_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Memory item not found")
    return {"item": asdict(item)}


@router.put("/project/memory/{item_id}")
async def update_project_memory_item(request: Request, item_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.project_memory import get_project_memory_store

    item = get_project_memory_store(_ws_root(request)).update_item(
        item_id, title=body.get("title"), content=body.get("content"),
        category=body.get("category"), tags=body.get("tags"), pinned=body.get("pinned"),
    )
    if not item:
        raise HTTPException(status_code=404, detail="Memory item not found")
    return {"ok": True, "item": asdict(item)}


@router.delete("/project/memory/{item_id}")
async def delete_project_memory_item(request: Request, item_id: str) -> dict[str, Any]:
    from ..cognitive.project_memory import get_project_memory_store

    if not get_project_memory_store(_ws_root(request)).delete_item(item_id):
        raise HTTPException(status_code=404, detail="Memory item not found")
    return {"ok": True}


@router.post("/project/memory/search")
async def search_project_memory(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.project_memory import get_project_memory_store

    query = str(body.get("query", ""))
    items = get_project_memory_store(_ws_root(request)).search(query, limit=int(body.get("limit", 10)))
    return {"query": query, "results": [asdict(i) for i in items], "count": len(items)}


# ── Structured Plans & Steering ──────────────────────────────────────────────


@router.post("/plans")
async def create_structured_plan(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.structured_planning import get_planning_engine

    goal = str(body.get("goal", "")).strip()
    if not goal:
        raise HTTPException(status_code=400, detail="Goal cannot be empty")
    plan = get_planning_engine().create_plan_from_goal(goal, context=body.get("context"))
    return {"ok": True, "plan": asdict(plan)}


@router.get("/plans")
async def list_structured_plans() -> dict[str, Any]:
    from ..cognitive.structured_planning import get_planning_engine

    plans = get_planning_engine().list_plans()
    return {"plans": [asdict(p) for p in plans], "count": len(plans)}


@router.get("/plans/{plan_id}")
async def get_structured_plan(plan_id: str) -> dict[str, Any]:
    from ..cognitive.structured_planning import get_planning_engine

    plan = get_planning_engine().get_plan(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")
    return {"plan": asdict(plan), "ready_steps": [asdict(s) for s in plan.get_ready_steps()], "has_cycles": plan.has_circular_dependencies()}


@router.patch("/plans/{plan_id}/steps/{step_id}")
async def update_plan_step_status(plan_id: str, step_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.structured_planning import get_planning_engine

    plan = get_planning_engine().update_step(
        plan_id, step_id, status=body.get("status", "completed"),
        output=body.get("output"), error=body.get("error"), duration_ms=body.get("duration_ms"),
    )
    if not plan:
        raise HTTPException(status_code=404, detail="Plan or step not found")
    return {"ok": True, "plan": asdict(plan)}


@router.post("/steer/interrupt")
async def steer_interrupt(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.steering import get_steering_controller

    sid = str(body.get("session_id", "default"))
    reason = str(body.get("reason", "User requested pause"))
    get_steering_controller().interrupt(sid, reason=reason)
    return {"ok": True, "session_id": sid, "interrupted": True, "reason": reason}


@router.post("/steer/resume")
async def steer_resume(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.steering import get_steering_controller

    sid = str(body.get("session_id", "default"))
    redir = body.get("redirection")
    get_steering_controller().resume(sid, redirection=redir)
    return {"ok": True, "session_id": sid, "resumed": True, "redirection": redir}


@router.post("/steer/clarify")
async def steer_create_clarification(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.steering import get_steering_controller

    sid = str(body.get("session_id", "default"))
    prompt = str(body.get("prompt", "")).strip()
    options = list(body.get("options", []))
    if not prompt or not options:
        raise HTTPException(status_code=400, detail="Prompt and options required")
    q = get_steering_controller().ask_clarification(sid, prompt=prompt, options=options, allow_multiple=bool(body.get("allow_multiple", False)))
    return {"ok": True, "question": asdict(q)}


@router.get("/steer/clarifications/{session_id}")
async def get_session_clarifications(session_id: str) -> dict[str, Any]:
    from ..cognitive.steering import get_steering_controller

    qs = get_steering_controller().get_pending_clarifications(session_id)
    return {"session_id": session_id, "questions": [asdict(q) for q in qs], "count": len(qs)}


@router.post("/steer/clarifications/{question_id}/answer")
async def answer_clarification_card(question_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.steering import get_steering_controller

    ans = body.get("answer") or body.get("answers")
    if not ans:
        raise HTTPException(status_code=400, detail="Answer is required")
    if not get_steering_controller().answer_clarification(question_id, answers=ans):
        raise HTTPException(status_code=404, detail="Question not found")
    return {"ok": True, "question_id": question_id, "answered": True}


# ── Tool Search, Safe Acquisition, Swarm & Diagnostics ───────────────────────


@router.get("/tools/catalog")
async def get_tool_catalog() -> dict[str, Any]:
    from ..cognitive.tool_search import get_tool_search_engine

    catalog = get_tool_search_engine().get_catalog()
    return {"ok": True, "total": len(catalog), "tools": [item.to_dict() for item in catalog]}


@router.post("/tools/search")
async def search_tool_catalog(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.tool_search import get_tool_search_engine

    query = str(body.get("query", ""))
    matches = get_tool_search_engine().search(
        query=query, category=str(body.get("category", "")),
        risk_level=str(body.get("risk_level", "")), only_loaded=bool(body.get("only_loaded", False)),
        limit=int(body.get("limit", 10)),
    )
    return {"ok": True, "query": query, "total_matches": len(matches), "tools": matches}


@router.post("/mcp/load-tool")
async def dynamic_load_mcp_tool(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.tool_search import get_tool_search_engine

    server = body.get("server") or body.get("server_name")
    tool = body.get("tool") or body.get("tool_name")
    if not server or not tool:
        raise HTTPException(status_code=400, detail="server_name and tool_name are required")
    if not get_tool_search_engine().load_mcp_tool_on_demand(str(server), str(tool)):
        raise HTTPException(status_code=404, detail=f"Failed to load MCP tool {server}:{tool}")
    return {"ok": True, "server": server, "tool": tool, "loaded": True}


@router.post("/swarm/spawn")
async def swarm_spawn_worker(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.subagent_swarm import get_swarm_coordinator

    brief = str(body.get("brief", ""))
    if not brief:
        raise HTTPException(status_code=400, detail="brief is required")
    try:
        worker = get_swarm_coordinator().spawn_worker(
            name=str(body.get("name", "worker")), role=str(body.get("role", "specialist")),
            brief=brief, model_tier=str(body.get("model_tier", "balanced")),
            workspace_mode=str(body.get("workspace_mode", "inherit")),
            parent_id=body.get("parent_id"), max_turns=int(body.get("max_turns", 10)),
        )
        return {"ok": True, "worker": worker.to_dict()}
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.get("/swarm/status")
async def swarm_get_status() -> dict[str, Any]:
    from ..cognitive.subagent_swarm import get_swarm_coordinator

    return get_swarm_coordinator().get_status()


@router.post("/swarm/message")
async def swarm_post_message(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.subagent_swarm import get_swarm_coordinator

    content = str(body.get("content", ""))
    if not content:
        raise HTTPException(status_code=400, detail="content required")
    msg = get_swarm_coordinator().post_message(
        author=str(body.get("author", "user")), content=content,
        recipient=str(body.get("recipient", "all")), kind=str(body.get("kind", "update")),
    )
    return {"ok": True, "message": msg.to_dict()}


@router.post("/swarm/terminate")
async def swarm_terminate(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.subagent_swarm import get_swarm_coordinator

    coord = get_swarm_coordinator()
    if body.get("terminate_all"):
        return {"ok": True, "terminated_count": coord.terminate_all()}
    wid = body.get("worker_id")
    if not wid:
        raise HTTPException(status_code=400, detail="worker_id or terminate_all required")
    if not coord.terminate_worker(str(wid)):
        raise HTTPException(status_code=404, detail="Worker not found")
    return {"ok": True, "worker_id": wid, "terminated": True}


@router.post("/diagnostics/analyze")
async def diagnostics_analyze(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.self_healing import get_diagnostic_engine

    msg = str(body.get("error_message") or body.get("error") or "")
    if not msg:
        raise HTTPException(status_code=400, detail="error_message is required")
    rep = get_diagnostic_engine().diagnose(
        error_message=msg, tool_name=str(body.get("tool_name", "")),
        params=body.get("params") or {}, workspace_root=_ws_root(request),
    )
    return {"ok": True, "report": rep.to_dict()}


@router.post("/diagnostics/remediate")
async def diagnostics_remediate(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.self_healing import get_diagnostic_engine

    rid, act = str(body.get("report_id", "")), str(body.get("action_type", ""))
    if not rid or not act:
        raise HTTPException(status_code=400, detail="report_id and action_type required")
    res = get_diagnostic_engine().remediate(report_id=rid, action_type=act, workspace_root=_ws_root(request))
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Remediation failed"))
    return res


@router.get("/diagnostics/history")
async def diagnostics_history(limit: int = 50) -> dict[str, Any]:
    from ..cognitive.self_healing import get_diagnostic_engine

    hist = get_diagnostic_engine().get_history(limit=limit)
    return {"ok": True, "total": len(hist), "history": hist}


# ── Worktrees, Unified Orchestrator & Autonomous Tasks ───────────────────────


@router.post("/workspaces/worktrees")
async def create_workspace_worktree(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..harness.git_worktrees import get_worktree_manager

    tid = str(body.get("task_id") or body.get("subagent_id") or "")
    if not tid:
        raise HTTPException(status_code=400, detail="task_id is required")
    ctx = get_worktree_manager(workspace_root=_ws_root(request)).create_worktree(
        subagent_id=tid, base_ref=str(body.get("base_ref", "HEAD")),
        branch_name=str(body["branch_name"]) if body.get("branch_name") else None,
        metadata=body.get("metadata") or {},
    )
    return {"ok": True, "task_id": ctx.subagent_id, "worktree_path": ctx.worktree_path, "branch_name": ctx.branch_name, "is_git_worktree": ctx.is_git_worktree, "status": ctx.status.value}


@router.get("/workspaces/worktrees")
async def list_workspace_worktrees(request: Request) -> dict[str, Any]:
    from ..harness.git_worktrees import get_worktree_manager

    items = get_worktree_manager(workspace_root=_ws_root(request)).list_worktrees()
    return {"ok": True, "total": len(items), "worktrees": [{"task_id": i.subagent_id, "worktree_path": i.worktree_path, "branch_name": i.branch_name, "is_git_worktree": i.is_git_worktree, "status": i.status.value, "created_at": i.created_at} for i in items]}


@router.get("/workspaces/worktrees/{task_id}/diff")
async def get_workspace_worktree_diff(request: Request, task_id: str) -> dict[str, Any]:
    from ..harness.git_worktrees import get_worktree_manager

    return {"ok": True, "task_id": task_id, "diff": get_worktree_manager(workspace_root=_ws_root(request)).diff_worktree(task_id)}


@router.post("/workspaces/worktrees/{task_id}/commit")
async def commit_workspace_worktree(request: Request, task_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..harness.git_worktrees import get_worktree_manager

    res = get_worktree_manager(workspace_root=_ws_root(request)).commit_worktree(
        task_id, commit_message=str(body.get("message") or body.get("commit_message") or f"Subagent {task_id}")
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Commit failed"))
    return {"ok": True, **res}


@router.delete("/workspaces/worktrees/{task_id}")
async def delete_workspace_worktree(request: Request, task_id: str, force: bool = True) -> dict[str, Any]:
    from ..harness.git_worktrees import get_worktree_manager

    return {"ok": True, "task_id": task_id, "removed": get_worktree_manager(workspace_root=_ws_root(request)).remove_worktree(task_id, force=force)}


@router.post("/orchestrator/tasks")
async def create_orchestrated_task(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.unified_orchestrator import get_task_orchestrator

    goal = str(body.get("goal") or "")
    if not goal:
        raise HTTPException(status_code=400, detail="goal is required")
    task = get_task_orchestrator().create_task(
        goal=goal, reasoning_effort=str(body.get("reasoning_effort") or body.get("effort") or "balanced"),
        session_id=str(body.get("session_id", "default")), budget_tokens=int(body.get("budget_tokens", 100_000)),
    )
    return {"ok": True, "task": task.to_dict()}


@router.get("/orchestrator/tasks")
async def list_orchestrated_tasks(session_id: str | None = None) -> dict[str, Any]:
    from ..cognitive.unified_orchestrator import get_task_orchestrator

    tasks = get_task_orchestrator().list_tasks(session_id=session_id)
    return {"ok": True, "total": len(tasks), "tasks": [t.to_dict() for t in tasks]}


@router.get("/orchestrator/tasks/{task_id}")
async def get_orchestrated_task(task_id: str) -> dict[str, Any]:
    from ..cognitive.unified_orchestrator import get_task_orchestrator

    t = get_task_orchestrator().get_task(task_id)
    if not t:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"ok": True, "task": t.to_dict()}


@router.post("/orchestrator/tasks/{task_id}/pause")
async def pause_orchestrated_task(task_id: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    from ..cognitive.unified_orchestrator import get_task_orchestrator

    if not get_task_orchestrator().pause_task(task_id, reason=str(body.get("reason", "User pause"))):
        raise HTTPException(status_code=400, detail="Failed to pause task")
    return {"ok": True, "task_id": task_id, "paused": True}


@router.post("/orchestrator/tasks/{task_id}/resume")
async def resume_orchestrated_task(task_id: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    from ..cognitive.unified_orchestrator import get_task_orchestrator

    redir = body.get("redirection")
    if not get_task_orchestrator().resume_task(task_id, redirection=str(redir) if redir else None):
        raise HTTPException(status_code=400, detail="Failed to resume task")
    return {"ok": True, "task_id": task_id, "resumed": True}


@router.post("/orchestrator/tasks/{task_id}/stop")
async def stop_orchestrated_task(task_id: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    from ..cognitive.unified_orchestrator import get_task_orchestrator

    if not get_task_orchestrator().stop_task(task_id, reason=str(body.get("reason", "Cancelled"))):
        raise HTTPException(status_code=400, detail="Failed to stop task")
    return {"ok": True, "task_id": task_id, "stopped": True}


@router.get("/orchestrator/events")
async def get_orchestrator_events(run_id: str | None = None, prefix: str | None = None, limit: int = 50) -> dict[str, Any]:
    from ..cognitive.event_bus import get_event_bus

    events = get_event_bus().get_events(run_id=run_id, event_prefix=prefix, limit=limit)
    return {"ok": True, "total": len(events), "events": [e.to_dict() for e in events]}


@router.post("/tasks/autonomous")
async def create_autonomous_task(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.long_running_tasks import get_long_running_task_manager

    objective = str(body.get("objective") or "")
    if not objective:
        raise HTTPException(status_code=400, detail="objective is required")
    task = get_long_running_task_manager(workspace_root=_ws_root(request)).initialize_task(
        title=str(body.get("title") or "Autonomous Task"), objective=objective,
        milestones=body.get("milestones"), max_steps=int(body.get("max_steps", 100)),
        max_hours=float(body.get("max_hours", 8.0)), budget_tokens=int(body.get("budget_tokens", 500_000)),
    )
    return {"ok": True, "task": task.to_dict()}


@router.get("/tasks/autonomous/{task_id}")
async def get_autonomous_task(request: Request, task_id: str) -> dict[str, Any]:
    from ..cognitive.long_running_tasks import get_long_running_task_manager

    task = get_long_running_task_manager(workspace_root=_ws_root(request)).get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Autonomous task not found")
    return {"ok": True, "task": task.to_dict()}


@router.post("/tasks/autonomous/{task_id}/milestone")
async def record_task_milestone(request: Request, task_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.long_running_tasks import get_long_running_task_manager

    idx = int(body.get("milestone_index") or body.get("index") or 1)
    if not get_long_running_task_manager(workspace_root=_ws_root(request)).record_milestone_progress(
        task_id, milestone_index=idx, proof=str(body.get("proof") or "Verified"), status=str(body.get("status", "verified"))
    ):
        raise HTTPException(status_code=400, detail="Failed to record milestone")
    return {"ok": True, "task_id": task_id, "milestone_index": idx, "recorded": True}


@router.post("/tasks/autonomous/{task_id}/decision")
async def record_task_decision(request: Request, task_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.long_running_tasks import get_long_running_task_manager

    if not get_long_running_task_manager(workspace_root=_ws_root(request)).record_decision(
        task_id, title=str(body.get("title") or "Decision"), rationale=str(body.get("rationale") or "")
    ):
        raise HTTPException(status_code=404, detail="Task not found")
    return {"ok": True, "task_id": task_id, "recorded": True}


@router.post("/tasks/autonomous/{task_id}/handoff")
async def create_task_handoff(request: Request, task_id: str) -> dict[str, Any]:
    from ..cognitive.long_running_tasks import get_long_running_task_manager

    try:
        return {"ok": True, "handoff": get_long_running_task_manager(workspace_root=_ws_root(request)).create_handoff_summary(task_id)}
    except ValueError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err


# ── GitHub PR, Website Dev Server, Tool Acquisition, QA, Audio & Reels ──────


@router.post("/github/pr/auto")
async def auto_compose_pr(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.github_integration import get_github_integration

    tid = str(body.get("task_id", ""))
    if not tid:
        raise HTTPException(status_code=400, detail="task_id required")
    try:
        draft = get_github_integration(workspace_root=_ws_root(request)).generate_pr_draft_from_task(
            task_id=tid, base_branch=str(body.get("base_branch", "main")),
            custom_title=str(body["title"]) if body.get("title") else None,
        )
        return {"ok": True, "draft": draft.to_dict()}
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err


@router.post("/github/pr/review")
async def review_pr_diff(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.github_integration import get_github_integration

    return {"ok": True, "review": get_github_integration(workspace_root=_ws_root(request)).analyze_pr_diff(str(body.get("diff") or ""))}


@router.post("/github/ci/evaluate")
async def evaluate_ci_status(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.github_integration import get_github_integration

    return {"ok": True, "ci": get_github_integration(workspace_root=_ws_root(request)).evaluate_ci_check_runs(body.get("check_runs") or []).to_dict()}


@router.post("/website/scaffold")
async def scaffold_website_project(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.dev_server_supervisor import get_website_builder

    td = str(body.get("target_dir", ""))
    if not td:
        raise HTTPException(status_code=400, detail="target_dir required")
    return {"ok": True, "result": get_website_builder(workspace_root=_ws_root(request)).scaffold_project(template=str(body.get("template", "static-landing")), target_dir=td, project_name=str(body.get("project_name", "My App")))}


@router.post("/website/dev-server/start")
async def start_website_dev_server(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.dev_server_supervisor import get_website_builder

    pd = str(body.get("project_dir", ""))
    if not pd:
        raise HTTPException(status_code=400, detail="project_dir required")
    try:
        inst = get_website_builder(workspace_root=_ws_root(request)).start_dev_server(project_dir=pd, port=int(body["port"]) if body.get("port") else None)
        return {"ok": True, "server": inst.to_dict()}
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err


@router.get("/website/dev-server/status")
async def get_website_dev_server_status(server_id: str) -> dict[str, Any]:
    from ..cognitive.dev_server_supervisor import get_website_builder

    inst = get_website_builder().get_server_status(server_id)
    if not inst:
        raise HTTPException(status_code=404, detail=f"Server {server_id} not found")
    return {"ok": True, "server": inst.to_dict()}


@router.post("/website/dev-server/stop")
async def stop_website_dev_server(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.dev_server_supervisor import get_website_builder

    sid = str(body.get("server_id", ""))
    if not sid:
        raise HTTPException(status_code=400, detail="server_id required")
    return {"ok": True, "stopped": get_website_builder().stop_dev_server(sid)}


@router.post("/website/audit")
async def audit_website_project(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.dev_server_supervisor import get_website_builder

    pd = str(body.get("project_dir", ""))
    if not pd:
        raise HTTPException(status_code=400, detail="project_dir required")
    return {"ok": True, "audit": get_website_builder(workspace_root=_ws_root(request)).audit_website(pd)}


@router.post("/preview/project")
async def preview_create_project(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..tools.web_preview_tools import get_web_preview_manager

    return get_web_preview_manager().create_web_project(name=str(body.get("name", "app")), template=str(body.get("template", "particle-hero")))


@router.post("/preview/start")
async def preview_start(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..tools.web_preview_tools import get_web_preview_manager

    return get_web_preview_manager().start_preview(name=str(body.get("name", "app")), port=int(body["port"]) if body.get("port") else None)


@router.post("/preview/screenshot")
async def preview_screenshot(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..tools.web_preview_tools import get_web_preview_manager

    return await get_web_preview_manager().screenshot_preview(name=str(body.get("name", "app")))


@router.post("/preview/stop")
async def preview_stop(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..tools.web_preview_tools import get_web_preview_manager

    return get_web_preview_manager().stop_preview(name=str(body.get("name", "app")))


@router.post("/tools/typosquat/check")
async def check_package_typosquatting(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.safe_tool_acquisition import TyposquattingDetector

    pkg = str(body.get("package_name", ""))
    if not pkg:
        raise HTTPException(status_code=400, detail="package_name required")
    return {"ok": True, "check": TyposquattingDetector.evaluate(pkg).to_dict()}


@router.post("/tools/acquire/request")
async def request_tool_acquisition(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.safe_tool_acquisition import get_tool_acquisition_manager

    pkg = str(body.get("package_name", ""))
    if not pkg:
        raise HTTPException(status_code=400, detail="package_name required")
    return {"ok": True, "request": get_tool_acquisition_manager(workspace_root=_ws_root(request)).request_tool(package_name=pkg, requested_by=str(body.get("requested_by", "agent"))).to_dict()}


@router.post("/tools/acquire/approve")
async def approve_tool_acquisition(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.safe_tool_acquisition import get_tool_acquisition_manager

    rid = str(body.get("request_id", ""))
    if not rid:
        raise HTTPException(status_code=400, detail="request_id required")
    try:
        return {"ok": True, "result": get_tool_acquisition_manager(workspace_root=_ws_root(request)).approve_and_install(request_id=rid, sandbox_path=str(body["sandbox_path"]) if body.get("sandbox_path") else None)}
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except PermissionError as err:
        raise HTTPException(status_code=403, detail=str(err)) from err


@router.post("/tools/acquire/reject")
async def reject_tool_acquisition(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.safe_tool_acquisition import get_tool_acquisition_manager

    rid = str(body.get("request_id", ""))
    if not rid:
        raise HTTPException(status_code=400, detail="request_id required")
    return {"ok": True, "rejected": get_tool_acquisition_manager().reject_request(request_id=rid, reason=str(body.get("reason", "Rejected")))}


@router.get("/tools/acquire/requests")
async def list_tool_acquisition_requests() -> dict[str, Any]:
    from ..cognitive.safe_tool_acquisition import get_tool_acquisition_manager

    return {"ok": True, "requests": get_tool_acquisition_manager().list_requests()}


@router.post("/qa/visual-verify")
async def run_visual_verification(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.visual_qa import get_visual_qa_engine

    vp = body.get("viewports")
    rep = get_visual_qa_engine(workspace_root=_ws_root(request)).audit_html_content(
        html_markup=str(body.get("html_content", "")), target_name=str(body.get("target_name", "artifact")),
        viewports=vp if isinstance(vp, list) else None,
    )
    return {"ok": True, "report": rep.to_dict()}


@router.post("/qa/artifact-audit")
async def audit_document_artifact_endpoint(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.visual_qa import get_visual_qa_engine

    fp = str(body.get("file_path", ""))
    if not fp:
        raise HTTPException(status_code=400, detail="file_path required")
    return {"ok": True, "report": get_visual_qa_engine(workspace_root=_ws_root(request)).audit_document_artifact(file_path=fp).to_dict()}


@router.get("/qa/reports")
async def list_qa_reports() -> dict[str, Any]:
    from ..multimodal.visual_qa import get_visual_qa_engine

    return {"ok": True, "reports": get_visual_qa_engine().list_audits()}


@router.get("/audio/earcons")
async def get_audio_earcons() -> dict[str, Any]:
    from ..multimodal.audio_engine import get_audio_engine

    return {"ok": True, "catalog": get_audio_engine().get_earcon_catalog()}


@router.post("/audio/synthesize-cue")
async def synthesize_audio_cue(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.audio_engine import get_audio_engine

    return {"ok": True, "cue": get_audio_engine(workspace_root=_ws_root(request)).synthesize_cue(earcon_name=str(body.get("earcon", "task_complete")))}


@router.get("/audio/cue/{filename}")
async def serve_audio_cue(request: Request, filename: str) -> FileResponse:
    clean_name = Path(filename).name
    target = Path(_ws_root(request)).resolve() / ".hina" / "audio_cache" / clean_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"Audio cue '{clean_name}' not found.")
    return FileResponse(target, media_type="audio/wav", filename=clean_name)


@router.get("/audio/cache-status")
async def get_audio_cache_status() -> dict[str, Any]:
    from ..multimodal.audio_engine import get_audio_engine

    return {"ok": True, "cache": get_audio_engine().get_cache_status()}


@router.post("/reels/jobs")
async def create_reel_job(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    import time
    from ..multimodal.reel_pipeline import get_reel_pipeline_manager

    job = get_reel_pipeline_manager(workspace_root=_ws_root(request)).queue_job(
        reel_name=str(body.get("reel_name", f"reel_{int(time.time())}")),
        html_content=str(body.get("html_content", "<div><h1>HINA Reel</h1></div>")),
        duration=int(body.get("duration", 14)), aspect_ratio=str(body.get("aspect_ratio", "9:16")),
    )
    return {"ok": True, "job": job.to_dict()}


@router.get("/reels/jobs")
async def list_reel_jobs() -> dict[str, Any]:
    from ..multimodal.reel_pipeline import get_reel_pipeline_manager

    return {"ok": True, "jobs": get_reel_pipeline_manager().list_jobs()}


@router.get("/reels/jobs/{job_id}")
async def get_reel_job_status(job_id: str) -> dict[str, Any]:
    from ..multimodal.reel_pipeline import get_reel_pipeline_manager

    job = get_reel_pipeline_manager().get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    return {"ok": True, "job": job.to_dict()}


@router.post("/reels/jobs/{job_id}/execute")
async def execute_reel_job_endpoint(request: Request, job_id: str) -> dict[str, Any]:
    from ..multimodal.reel_pipeline import get_reel_pipeline_manager

    try:
        return {"ok": True, "result": get_reel_pipeline_manager(workspace_root=_ws_root(request)).execute_job(job_id)}
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err


@router.get("/reels/{filename}")
async def serve_reel_file(filename: str) -> FileResponse:
    clean_name = Path(filename).name
    target = Path(__file__).resolve().parents[3] / "output" / "reels" / clean_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"Reel file '{clean_name}' not found.")
    mime = "video/mp4" if target.suffix == ".mp4" else ("text/html; charset=utf-8" if target.suffix == ".html" else "application/octet-stream")
    return FileResponse(target, media_type=mime, filename=clean_name)


# ── Companion Background Supervisor ──────────────────────────────────────────


@router.post("/companion/supervisor/heartbeat")
async def companion_supervisor_heartbeat(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.companion_supervisor import get_companion_supervisor

    return get_companion_supervisor().heartbeat(client_state=str(body.get("state", "alive")))


@router.get("/companion/supervisor/status")
async def get_companion_supervisor_status() -> dict[str, Any]:
    from ..multimodal.companion_supervisor import get_companion_supervisor

    return get_companion_supervisor().get_status()


@router.post("/companion/supervisor/notify")
async def dispatch_companion_notification(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.companion_supervisor import get_companion_supervisor

    notif = get_companion_supervisor().dispatch_notification(
        kind=str(body.get("kind", "wellness")),
        title=str(body.get("title", "Check-in")),
        message=str(body.get("message", "How is your work going?")),
        urgency=str(body.get("urgency", "normal")),
    )
    return {"ok": True, "notification": notif.to_dict()}


@router.get("/companion/supervisor/notifications")
async def list_companion_notifications(unread_only: bool = True) -> dict[str, Any]:
    from ..multimodal.companion_supervisor import get_companion_supervisor

    return {"ok": True, "notifications": get_companion_supervisor().get_notifications(unread_only=unread_only)}


@router.post("/companion/supervisor/notifications/{notification_id}/dismiss")
async def dismiss_companion_notification(notification_id: str) -> dict[str, Any]:
    from ..multimodal.companion_supervisor import get_companion_supervisor

    return {"ok": True, "dismissed": get_companion_supervisor().dismiss_notification(notification_id)}


# ── Full-Duplex Voice Call & Avatar ──────────────────────────────────────────


@router.post("/voice/call/start")
async def start_voice_call(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.call_session import get_call_session_manager

    session = get_call_session_manager().start_call(user_id=str(body.get("user_id", "local_user")))
    return {"ok": True, "session": session.to_dict()}


@router.post("/voice/call/vad-event")
async def process_call_vad_event(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.call_session import get_call_session_manager

    session_id = str(body.get("session_id", ""))
    event_type = str(body.get("event_type", "speech_start"))
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")
    try:
        return get_call_session_manager().process_vad_event(session_id=session_id, event_type=event_type)
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err


@router.post("/voice/call/interrupt")
async def interrupt_voice_call(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.call_session import get_call_session_manager

    session_id = str(body.get("session_id", ""))
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")
    try:
        return get_call_session_manager().trigger_barge_in(session_id=session_id)
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err


@router.post("/voice/call/turn")
async def record_voice_call_turn(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.call_session import get_call_session_manager

    session_id = str(body.get("session_id", ""))
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")
    try:
        return get_call_session_manager().record_turn(
            session_id=session_id,
            user_text=str(body.get("user_text", "")),
            response_text=str(body.get("response_text", "")),
            latency_ms=float(body.get("latency_ms", 120.0)),
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err


@router.get("/voice/call/{session_id}/status")
async def get_voice_call_status(session_id: str) -> dict[str, Any]:
    from ..multimodal.call_session import get_call_session_manager

    session = get_call_session_manager().get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
    return {"ok": True, "session": session.to_dict()}


@router.post("/voice/call/end")
async def end_voice_call(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.call_session import get_call_session_manager

    ended = get_call_session_manager().end_call(str(body.get("session_id", "")))
    return {"ok": True, "ended": ended}


@router.post("/avatar/emotion/classify")
async def classify_avatar_emotion(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.avatar_locomotion import get_avatar_locomotion_engine

    result = get_avatar_locomotion_engine().classify_emotion(str(body.get("text", "")))
    return {"ok": True, "emotion": result.to_dict()}


@router.post("/avatar/visemes/generate")
async def generate_avatar_visemes(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..multimodal.avatar_locomotion import get_avatar_locomotion_engine

    duration = body.get("estimated_duration_s")
    cues = get_avatar_locomotion_engine().generate_viseme_timeline(
        text=str(body.get("text", "")),
        estimated_duration_s=float(duration) if duration else None,
    )
    return {"ok": True, "cues": [c.to_dict() for c in cues], "count": len(cues)}


@router.get("/avatar/locomotion/poses")
async def get_avatar_locomotion_poses() -> dict[str, Any]:
    from ..multimodal.avatar_locomotion import get_avatar_locomotion_engine

    return {"ok": True, "presets": get_avatar_locomotion_engine().get_locomotion_presets()}


# ── Workspace DevOps Doctor & Continuity State (Phases 41-58) ────────────────


@router.get("/workspace/doctor")
async def get_workspace_toolchain_doctor(request: Request, repo_dir: str | None = None) -> dict[str, Any]:
    from ..tools.workspace_devops_tools import collect_toolchain_doctor

    root = Path(_ws_root(request)).resolve()
    return collect_toolchain_doctor(root, repo_rel_dir=repo_dir)


@router.get("/workspace/continuity")
async def get_workspace_continuity(request: Request, session_id: str = "default") -> dict[str, Any]:
    from ..cognitive.workspace_continuity import get_workspace_continuity_store

    return {"ok": True, **get_workspace_continuity_store(_ws_root(request)).get_state(session_id)}


@router.post("/workspace/continuity")
async def update_workspace_continuity(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from ..cognitive.workspace_continuity import get_workspace_continuity_store

    store = get_workspace_continuity_store(_ws_root(request))
    session_id = str(body.get("session_id", "default"))
    sess = store.update_session_context(
        session_id,
        active_repo_dir=body.get("active_repo_dir"),
        venv_python=body.get("venv_python"),
        last_topic=body.get("last_topic"),
        active_urls=body.get("active_urls"),
    )
    return {"ok": True, "session": sess}
