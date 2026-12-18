
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import re
from contextlib import asynccontextmanager
import time
import httpx
from pathlib import Path
from time import perf_counter
from typing import Annotated, Any
from uuid import UUID, uuid4
from datetime import datetime, timezone

from fastapi import Body, Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__, realtime_tickets
from .audio import validate_wav, ensure_wav_or_mp3
from .avatar_assets import AvatarAssetError, AvatarAssetService
from .runtime_paths import live_runner_state_path, project_root
from .auth_safety import auth_safety_report
from .realtime_origin import choose_realtime_origin
from .config import Settings, get_settings
from .errors import HinaaError, hinaa_error_handler, unhandled_error_handler
from .models import ProviderStatus, SpeechRequest, ToolRequest, TranscriptResponse, TurnRequest, VoiceProfile, TextHumanizerRequest, TextHumanizerResponse, ImageStudioConfigPayload
from .astra import AstraRequest, AstraRuntime
from .creative import CreativeJobStore, CreativeModelRegistry, MagnificBudgetManager
from .media import AssetSource, get_asset_store
from .persistence import TaskService, init_db
from .memory import MemorySystem
from .persistence.auth import (
    AuthContext,
    auth_dependency_factory,
    reached_through_edge,
    resolve_auth,
)
from .persistence.db import get_session_factory, reset_session_factory
from .persistence.project_service import LocalProjectService
from .dialogue_state import AssetReferenceResolver, AssetSelectionSource, ConversationTurnState
from .prompts import PROMPT_VERSION
from .brain_ledger import (
    aliases_for,
    configured,
    fingerprints_for,
    is_local_brain,
    newest_success,
    newest_verdict,
    row_for_brain,
)
from .reachability import GatewayModelsOutcome, is_ephemeral_tunnel, probe_gateway, probe_gateway_models
from .reminder_scheduler import run_scheduler as run_reminder_scheduler
from .news.scheduler import run_scheduler as run_news_scheduler
from .telephony.router import is_webhook_path as is_telephony_webhook
from .ops import genai, metrics
from .ops.health import check_database
from .ops.context import configure_logging, user_id_var
from .ops.middleware import BodyLimitMiddleware, ObservabilityMiddleware
from .ops.ratelimit import EXEMPT_PATHS as RATE_EXEMPT_PATHS
from .ops.ratelimit import TokenBucketLimiter, client_ip
from .ops.ratelimit import is_expensive as rate_is_expensive
from .ops.setup import cors_settings, init_otel, init_sentry
from .realtime import RealtimeGateway
from .run_ledger import get_run_ledger
from .services import ConversationService
from .tools import policy as tool_policy, registry
from .security.tool_approvals import ALWAYS_REQUIRE_APPROVAL, get_tool_approval_service, requires_server_approval
from .tools.reminder import cancel_reminder, list_reminders, schedule_reminder
from .vmc_bridge import vmc_bridge
from .voice_profiles import public_profiles
from .artifacts import ArtifactFormat, ArtifactService
from .college.vault import StudentRegistrationRequest, college_vault_service


logger = logging.getLogger(__name__)

# Path prefixes the clerk auth gate skips. Only operational telemetry stays
# public; agency, neural-lab, identity and personality must not be on this list.
AUTH_EXEMPT_PREFIXES: tuple[str, ...] = ("/api/telemetry", "/v1/telemetry")


from hinaa_api.http_models import RememberBody
RememberBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(RememberBody, (RememberBody,))


from hinaa_api.http_models import UpdateMemoryBody
UpdateMemoryBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(UpdateMemoryBody, (UpdateMemoryBody,))


from hinaa_api.http_models import MemoryToggleBody
MemoryToggleBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(MemoryToggleBody, (MemoryToggleBody,))


from hinaa_api.http_models import ConversationTitleBody
ConversationTitleBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ConversationTitleBody, (ConversationTitleBody,))


from hinaa_api.http_models import ReminderBody
ReminderBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ReminderBody, (ReminderBody,))


from hinaa_api.http_models import ProjectCreateBody
ProjectCreateBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ProjectCreateBody, (ProjectCreateBody,))


from hinaa_api.http_models import ProjectPlanBody
ProjectPlanBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ProjectPlanBody, (ProjectPlanBody,))


from hinaa_api.http_models import ProjectTaskBody
ProjectTaskBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ProjectTaskBody, (ProjectTaskBody,))


from hinaa_api.http_models import ProjectTaskStatusBody
ProjectTaskStatusBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ProjectTaskStatusBody, (ProjectTaskStatusBody,))


from hinaa_api.http_models import ProjectAgentRunBody
ProjectAgentRunBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ProjectAgentRunBody, (ProjectAgentRunBody,))


from hinaa_api.http_models import DocumentPdfBody
DocumentPdfBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(DocumentPdfBody, (DocumentPdfBody,))


from hinaa_api.http_models import VisionReactBody
VisionReactBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(VisionReactBody, (VisionReactBody,))


from hinaa_api.http_models import VisionObserveBody
VisionObserveBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(VisionObserveBody, (VisionObserveBody,))


from hinaa_api.http_models import SwarmExecutionBody
SwarmExecutionBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(SwarmExecutionBody, (SwarmExecutionBody,))


from hinaa_api.http_models import ProjectAgentRunStatusBody
ProjectAgentRunStatusBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ProjectAgentRunStatusBody, (ProjectAgentRunStatusBody,))


from hinaa_api.http_models import ProjectAgentRunEventBody
ProjectAgentRunEventBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ProjectAgentRunEventBody, (ProjectAgentRunEventBody,))


from hinaa_api.http_models import ProjectCodeFileBody
ProjectCodeFileBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ProjectCodeFileBody, (ProjectCodeFileBody,))


from hinaa_api.http_models import CreativeBudgetSnapshotBody
CreativeBudgetSnapshotBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(CreativeBudgetSnapshotBody, (CreativeBudgetSnapshotBody,))


from hinaa_api.http_models import CreativeEstimateBody
CreativeEstimateBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(CreativeEstimateBody, (CreativeEstimateBody,))


from hinaa_api.http_models import CreativeJobBody
CreativeJobBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(CreativeJobBody, (CreativeJobBody,))


from hinaa_api.http_models import ProjectArtifactBody
ProjectArtifactBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ProjectArtifactBody, (ProjectArtifactBody,))


from hinaa_api.http_models import SelectionRequestBody
SelectionRequestBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(SelectionRequestBody, (SelectionRequestBody,))


from hinaa_api.http_models import CreateDocumentArtifactBody
CreateDocumentArtifactBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(CreateDocumentArtifactBody, (CreateDocumentArtifactBody,))


from hinaa_api.http_models import CreatePresentationArtifactBody
CreatePresentationArtifactBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(CreatePresentationArtifactBody, (CreatePresentationArtifactBody,))


from hinaa_api.http_models import CreateSpreadsheetArtifactBody
CreateSpreadsheetArtifactBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(CreateSpreadsheetArtifactBody, (CreateSpreadsheetArtifactBody,))


from hinaa_api.http_models import PackageArtifactsBody
PackageArtifactsBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(PackageArtifactsBody, (PackageArtifactsBody,))


from hinaa_api.http_models import ConversationResolveBody
ConversationResolveBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ConversationResolveBody, (ConversationResolveBody,))


from hinaa_api.http_models import CreateTaskBody
CreateTaskBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(CreateTaskBody, (CreateTaskBody,))


from hinaa_api.http_models import ResolveTaskBody
ResolveTaskBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ResolveTaskBody, (ResolveTaskBody,))


from hinaa_api.http_models import CompleteStepBody
CompleteStepBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(CompleteStepBody, (CompleteStepBody,))


from hinaa_api.http_models import ClaimTaskBody
ClaimTaskBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(ClaimTaskBody, (ClaimTaskBody,))


from hinaa_api.http_models import CompleteStepWithLeaseBody
CompleteStepWithLeaseBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(CompleteStepWithLeaseBody, (CompleteStepWithLeaseBody,))


from hinaa_api.http_models import FailStepBody
FailStepBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(FailStepBody, (FailStepBody,))


from hinaa_api.http_models import SteerTaskBody
SteerTaskBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(SteerTaskBody, (SteerTaskBody,))


from hinaa_api.http_models import CancelTaskBody
CancelTaskBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(CancelTaskBody, (CancelTaskBody,))


from hinaa_api.http_models import RollbackTaskBody
RollbackTaskBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(RollbackTaskBody, (RollbackTaskBody,))


from hinaa_api.http_models import SideEffectPlannedBody
SideEffectPlannedBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(SideEffectPlannedBody, (SideEffectPlannedBody,))


from hinaa_api.http_models import SideEffectAcceptedBody
SideEffectAcceptedBody.__module__ = __name__
from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(SideEffectAcceptedBody, (SideEffectAcceptedBody,))


from hinaa_api.http_helpers import _correlation_id
_correlation_id.__module__ = __name__


# Capability records that name a chat brain. "you" is a research lane and speech
# providers are not brains, so neither gets a live-call verdict.
_BRAIN_PROVIDER_IDS = frozenset(
    {
        "gmi",
        "agent-router",
        "cavoti",
        "claude",
        "codecraft",
        "custom",
        "cx-gateway",
        "deepseek",
        "gemini",
        "groq",
        "ollama",
        "omniroute",
        "openai",
        "pgsgrove",
        "qwen",
        "seekai",
        "tokentable",
        "xkiro",
        "cavoti",
        "apmix",
        "oxion",
        "respan",
        "coarena",
        "experiential",
    }
)


from hinaa_api.http_helpers import _routing_truth
_routing_truth.__module__ = __name__


_PROBE_CACHE: dict[str, tuple[float, Any]] = {}
_PROBE_TTL_SECONDS = 45.0


def _probe_cached(key: str, ttl: float = _PROBE_TTL_SECONDS) -> Any | None:
    """A local probe answer remembered for a short window.

    A configured-but-dead local engine (Ollama, ComfyUI) used to be re-probed by
    every status poll, so one unhealthy service produced an endless stream of
    connection timeouts in the log even while she sat idle. Remembering the last
    answer for a few seconds turns "probe on every poll" into "probe every TTL".
    """
    entry = _PROBE_CACHE.get(key)
    if entry is not None and (time.time() - entry[0]) < ttl:
        return entry[1]
    return None


def _probe_store(key: str, value: Any) -> None:
    _PROBE_CACHE[key] = (time.time(), value)


from hinaa_api.http_helpers import _ledger_response_text
_ledger_response_text.__module__ = __name__


from hinaa_api.http_helpers import _approval_binding
_approval_binding.__module__ = __name__


def create_app(settings: Settings | None = None) -> FastAPI:
    # Without this, INFO-level breadcrumbs (realtime message trace) and even
    # uncaught-exception logging were effectively invisible: Python's root
    # logger has no handler by default, and the previous bare `except
    # Exception:` in the realtime turn loop did not log at all. This is why
    # turn failures looked like an unexplained "connection lost" with zero
    # server-side trace to diagnose from.
    configure_logging("text")
    active_settings = settings or get_settings()
    configure_logging(active_settings.log_format)
    init_sentry(active_settings)
    rate_limiter = TokenBucketLimiter()
    metrics.PROCESS_START.set_to_current_time()
    reset_session_factory()
    session_factory = init_db(active_settings) if active_settings.persistence_enabled else None
    memory_service = (
        MemorySystem(session_factory, active_settings) if session_factory is not None else None
    )
    task_service = (
        TaskService(session_factory) if session_factory is not None else None
    )
    from .runs import RunStore
    from .runs.approvals import ToolApprovalService
    from .runs.identity import tool_run_id
    run_store = RunStore(session_factory or get_session_factory(active_settings))
    run_approvals = ToolApprovalService(runs=run_store, signing_key=active_settings.approval_signing_key.get_secret_value() if active_settings.approval_signing_key else None, auth_mode=active_settings.auth_mode)
    service = ConversationService(active_settings, memory_service=memory_service, task_service=task_service, session_factory=session_factory)
    astra_runtime = AstraRuntime(
        memory_service=memory_service,
        conversation_service=service,
    )
    workspace_service = LocalProjectService(
        get_session_factory(active_settings), active_settings.local_workspace_dir
    )
    artifact_service = ArtifactService(
        storage_dir=active_settings.local_workspace_dir / "artifacts"
    )
    creative_budget = MagnificBudgetManager(settings=active_settings)
    creative_jobs = CreativeJobStore()
    asset_store = get_asset_store()
    avatar_assets = AvatarAssetService(
        active_settings.local_workspace_dir,
        project_root(),
    )
    realtime = RealtimeGateway(active_settings, service)
    require_auth = (
        auth_dependency_factory(active_settings, memory_service)
        if memory_service is not None
        else None
    )
    from .agent import AgentRuntime
    from .agent.contracts import AgentEvent, OperationType, PlanStep, RunStatus, AgentPlan, AgentRun
    from .agent.persistence import AgentPersistenceService

    async def _agent_executor(step: PlanStep) -> Any:
        if step.operation_type == OperationType.TOOL:
            if not step.tool_name:
                raise HinaaError("TOOL_UNAVAILABLE", "Tool name required for tool step", 400)
            from .tools.dynamic_tools import sync_dynamic_tools
            sync_dynamic_tools()
            tool_def = registry.get_tool(step.tool_name)
            if not tool_def:
                raise HinaaError("TOOL_UNAVAILABLE", f"Tool {step.tool_name} not found", 404)
            handler = registry._handlers.get(step.tool_name)
            if not handler:
                raise HinaaError("TOOL_UNAVAILABLE", f"Tool handler for {step.tool_name} not found", 404)
            tool_policy.enforce(step.tool_name, active_settings)
            tool_policy.check_arguments(step.tool_name, step.tool_parameters)
            import inspect
            from typing import get_type_hints
            from pydantic import BaseModel

            sig = inspect.signature(handler)
            parsed_params = dict(step.tool_parameters or {})
            if len(sig.parameters) == 1:
                param_name = next(iter(sig.parameters.keys()))
                hints = get_type_hints(handler)
                param_type = hints.get(param_name, sig.parameters[param_name].annotation)
                if isinstance(param_type, type) and issubclass(param_type, BaseModel):
                    arg = param_type(**parsed_params)
                    res = handler(arg)
                else:
                    res = handler(parsed_params)
            else:
                res = handler(**parsed_params)
            if inspect.isawaitable(res):
                res = await res
            return res
        return {"status": "success", "content": step.description or step.title}

    # Run safety is independent of optional conversational memory persistence.
    # Even a memory-disabled app must journal tool intent before side effects.
    agent_persistence = AgentPersistenceService(run_store.factory)

    agent_runtime = AgentRuntime(
        executor=_agent_executor,
        max_steps=active_settings.agent_max_steps,
        max_replans=active_settings.agent_max_replans,
        step_attempts=active_settings.agent_default_step_attempts,
        run_timeout=active_settings.agent_run_timeout_seconds,
        enabled=active_settings.agent_runtime_enabled,
        allowed_tools={t.name for t in registry.get_all_tools()},
        persistence=agent_persistence,
    )

    from .agent.tool_execution import RuntimeToolPolicy
    agent_runtime.tool_guard = RuntimeToolPolicy(active_settings, run_store, run_approvals)
    agent_runtime.memory_system = memory_service
    from .agent.chat_loop import ChatLoop
    chat_loop = ChatLoop(agent_runtime, service, run_store, run_approvals, active_settings)

    from .agent.bridge import DurableTaskBridge
    durable_task_bridge = (
        DurableTaskBridge(task_service, agent_runtime)
        if task_service is not None and agent_runtime is not None
        else None
    )

    from .cognitive import (
        CognitiveKernel,
        WorldModel,
        SessionBridge,
        get_policy_engine,
        get_data_lake,
        get_resilient_router,
    )
    from .memory.working import WorkingContext

    working_context = WorkingContext(memory_service)
    session_bridge = SessionBridge(root_dir=".")
    policy_engine = get_policy_engine()
    data_lake = get_data_lake()
    resilient_router = get_resilient_router()

    cognitive_kernel = CognitiveKernel(
        session_bridge=session_bridge,
        memory_manager=working_context,
        policy_engine=policy_engine,
        data_lake=data_lake,
        resilient_router=resilient_router,
    )

    project_tasks: dict[str, asyncio.Task] = {}
    tool_tasks: set[asyncio.Task] = set()


    from .application_context import RouteContext
    route_context = RouteContext()
    from .routers.application_runtime import register_application_runtime
    route_context.bind(locals())
    register_application_runtime(route_context)
    _execute_registered_tool = route_context._execute_registered_tool
    _schedule_project_run = route_context._schedule_project_run
    _wait_image_job = route_context._wait_image_job


    def _runtime_event_payload(event: AgentEvent) -> bytes:
        return service._event(
            event.event_type,
            {
                "runId": event.run_id,
                "stepId": event.step_id,
                "event": event.model_dump(mode="json"),
            },
        )


    def _resolve_user_id(request: Request) -> str | None:
        """Best-effort user identity for durable memory.

        When persistence is disabled (or auth cannot be resolved) the turn
        still works - it simply has no durable memory attached.
        """
        if memory_service is None:
            return None
        try:
            auth = resolve_auth(
                request,
                active_settings,
                memory_service,
                authorization=request.headers.get("Authorization"),
                x_hinaa_dev_user=request.headers.get("X-HINAA-Dev-User"),
                allow_default_subject=active_settings.allow_tunnel_dev_auth or not reached_through_edge(request),
            )
        except HinaaError:
            return None
        return auth.user_id

    async def conversation_auth(request: Request) -> AuthContext | None:
        """Resolve route identity without ever accepting a client user id."""
        if memory_service is None:
            return None
        return resolve_auth(
            request,
            active_settings,
            memory_service,
            authorization=request.headers.get("Authorization"),
            x_hinaa_dev_user=request.headers.get("X-HINAA-Dev-User"),
            allow_default_subject=active_settings.allow_tunnel_dev_auth,
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):  # type: ignore[no-untyped-def]
        if run_store.recover_file_effects():
            agent_runtime.runs.clear()
            agent_runtime.plans.clear()
            agent_runtime.events.clear()
        # Load all registered tools and advanced agent/Kali capabilities
        from .tools import load_all_tools
        load_all_tools()

        # Start VMC UDP listener for VSeeFace face tracking
        await vmc_bridge.start_udp(port=active_settings.vmc_port)
        if agent_persistence:
            for saved_run in agent_persistence.list_active_runs():
                agent_runtime.recover(saved_run.run_id, saved_run.user_id)
        if task_service:
            task_service.recover_interrupted_tasks()
        # "Reminder set" is only true if something advances the row. This dies
        # with the process, so a reminder due during a restart fires on the
        # first tick after it comes back rather than being lost.
        scheduler_stop = asyncio.Event()
        scheduler_task = None
        if active_settings.reminder_scheduler_enabled and active_settings.persistence_enabled:
            scheduler_task = asyncio.create_task(
                run_reminder_scheduler(
                    settings=active_settings,
                    stop=scheduler_stop,
                    tick_seconds=active_settings.reminder_tick_seconds,
                ),
                name="hinaa-reminder-scheduler",
            )
        news_task = None
        if active_settings.news_scheduler_enabled and active_settings.persistence_enabled:
            news_task = asyncio.create_task(
                run_news_scheduler(
                    settings=active_settings,
                    stop=scheduler_stop,
                    tick_seconds=active_settings.news_tick_seconds,
                ),
                name="hinaa-news-scheduler",
            )
        # Autopilot schedules only run if something ticks them. Before this the
        # scheduler was built but never started, so /autopilot schedules sat idle.
        autopilot_scheduler = None
        if active_settings.autopilot_scheduler_enabled and active_settings.persistence_enabled:
            autopilot_scheduler = app_autopilot.scheduler
            autopilot_scheduler.tick_interval_seconds = active_settings.autopilot_tick_seconds
            autopilot_scheduler.start()
        # Autonomous Heartbeat Daemon initialization & background loop
        from .intelligence.heartbeat import heartbeat_daemon
        heartbeat_daemon.initialize(
            memory_service=memory_service,
            agent_runtime=agent_runtime,
            owner_id=active_settings.dev_auth_subject,
        )
        heartbeat_daemon.start()

        # Autonomous Agency Runtime initialization & background loop
        from .agency import get_agency_runtime
        agency_runtime = get_agency_runtime()
        agency_runtime.set_heartbeat_daemon(heartbeat_daemon)
        agency_runtime.start()
        # A restart must not forget which providers were benched: the first
        # turn after boot would otherwise pay the full dead-primary hang again.
        # Live only, armed by the runner's environment -- a test app on a
        # throwaway sqlite file must never read the live benches nor write
        # its stub-gateway 403s into them.
        if os.environ.get("HINAA_BREAKER_PERSISTENCE") == "1":
            from .circuit_breaker import enable_persistence
            enable_persistence(
                Path(__file__).resolve().parent / "data" / "circuit_breakers.json"
        )
        await chat_loop.restore()
        yield
        await chat_loop.close()
        agency_runtime.stop()
        heartbeat_daemon.stop()
        if autopilot_scheduler is not None:
            await autopilot_scheduler.shutdown()
        scheduler_stop.set()
        if scheduler_task is not None:
            await asyncio.gather(scheduler_task, return_exceptions=True)
        if news_task is not None:
            await asyncio.gather(news_task, return_exceptions=True)
        tasks = [*project_tasks.values(), *tool_tasks]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        vmc_bridge.stop()

    from .voice import VoiceLifecycleManager
    _global_voice_lifecycle = VoiceLifecycleManager("master")
    app = FastAPI(
        title="HINAA API",
        version=__version__,
        docs_url="/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    from .omega_router import omega_router
    app.include_router(omega_router)
    from .routers.bivia_router import create_bivia_router
    app.include_router(create_bivia_router(active_settings))
    from .skills.endpoints import router as skills_router
    app.include_router(skills_router)
    from .integrations_hub.endpoints import router as hub_router
    app.include_router(hub_router, prefix="/v1")
    app.include_router(hub_router, prefix="/api/v1")
    from .explanation.endpoints import router as explanation_router, get_explanation_service
    app.include_router(explanation_router)
    app.state.explanation_service = get_explanation_service()
    from .goals.endpoints import router as goals_router, get_goal_service
    app.include_router(goals_router)
    app.state.goal_service = get_goal_service()
    from .security.endpoints import security_router
    from .security.pdp import get_pdp
    app.include_router(security_router)
    app.state.pdp = get_pdp()
    from .productivity.router import build_productivity_router
    for _prod_prefix in ("/v1/productivity", "/api/v1/productivity"):
        app.include_router(build_productivity_router(active_settings, conversation_auth), prefix=_prod_prefix)
    from .orgs.gate import OrgGate
    from .orgs.router import build_org_router
    org_gate = OrgGate(active_settings, memory_service, conversation_auth)
    for _org_prefix in ("/v1/org", "/api/v1/org"):
        app.include_router(build_org_router(org_gate), prefix=_org_prefix)
    from .news.router import build_news_router
    from .social.router import build_social_router
    for _news_prefix in ("/v1/news", "/api/v1/news"):
        app.include_router(build_news_router(active_settings, conversation_auth), prefix=_news_prefix)
    for _social_prefix in ("/v1/social", "/api/v1/social"):
        app.include_router(build_social_router(active_settings, conversation_auth), prefix=_social_prefix)
    from .telephony.router import build_telephony_router
    app.include_router(build_telephony_router(active_settings, service, memory_service, conversation_auth))
    from .routers.loop_router import router as loop_router
    from .routers.evals_router import router as evals_router
    app.include_router(loop_router)
    app.include_router(evals_router)
    from .routers.creative_router import build_creative_router
    app.include_router(build_creative_router(creative_jobs))
    from .memory import KnowledgeStore as Phase10MemoryService
    p10_memory_service = memory_service.knowledge if memory_service else Phase10MemoryService()
    app.state.p10_memory_service = p10_memory_service
    from .routers.memory_p10_router import build_memory_p10_router
    app.include_router(build_memory_p10_router(p10_memory_service, conversation_auth))
    app.state.settings = active_settings
    from .agents.service import AgentOrchestrationService
    from .autopilot.service import AutopilotService
    app.state.agent_service = AgentOrchestrationService(run_store=run_store)
    from .agents.real_dispatch import SupervisorToolDispatch
    real_dispatch=SupervisorToolDispatch(agent_runtime,active_settings,run_approvals,app.state.agent_service.task_store)
    app.state.agent_service.supervisor.real_dispatch=real_dispatch
    app.state.agent_service.hierarchical_supervisor.real_dispatch=real_dispatch

    app_autopilot = AutopilotService(run_store=run_store)
    app.state.autopilot_service = app_autopilot
    app.state.chat_loop = chat_loop
    app.state.run_store = run_store
    app.state.run_approvals = run_approvals
    app.state.service = service
    app.state.memory_service = memory_service
    app.state.workspace_service = workspace_service
    app.state.avatar_assets = avatar_assets
    from .speech_stream import register_speech_stream
    register_speech_stream(app, service)
    app.state.creative_budget = creative_budget
    app.state.creative_jobs = creative_jobs
    app.state.asset_store = asset_store
    app.state.agent_runtime = agent_runtime
    app.state.task_service = task_service
    app.state.durable_task_bridge = durable_task_bridge
    app.state.cognitive_kernel = cognitive_kernel
    app.state.working_context = working_context
    app.state.session_bridge = session_bridge
    app.state.active_voice_lifecycle = _global_voice_lifecycle
    from .research import GroundedResearchCoordinator
    from .research.adapters import LiveSearchAdapter
    live_search = None
    if active_settings.exa_configured:
        live_search = LiveSearchAdapter(
            api_key=active_settings.exa_api_key.get_secret_value(),
            search_url=f"{active_settings.active_exa_base_url}/search",
            timeout_seconds=active_settings.exa_timeout_seconds,
        )
    app.state.research_coordinator = GroundedResearchCoordinator(search_adapter=live_search)
    from .browser import BrowserAutomationService
    app.state.browser_service = BrowserAutomationService()
    from .coding import CodingService
    app.state.coding_service = CodingService()
    from .creative import creative_service
    app.state.creative_service = creative_service
    app.add_exception_handler(HinaaError, hinaa_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_error_handler)

    def _rate_limit_check(request: Request, user_id: str | None) -> JSONResponse | None:
        if not active_settings.rate_limit_active:
            return None
        path = request.url.path
        if request.method == "OPTIONS" or path in RATE_EXEMPT_PATHS or is_telephony_webhook(path):
            return None
        expensive = rate_is_expensive(request.method, path)
        limit = (
            active_settings.rate_limit_expensive_per_minute
            if expensive
            else active_settings.rate_limit_per_minute
        )
        ip = client_ip(
            (request.client.host, request.client.port) if request.client else None,
            request.headers.get("x-forwarded-for"),
            active_settings.trust_proxy,
        )
        subject = f"user:{user_id}" if user_id else f"ip:{ip}"
        bucket = "expensive" if expensive else "default"
        decision = rate_limiter.check(f"{bucket}:{subject}", limit)
        if decision.allowed:
            return None
        metrics.RATE_LIMITED.labels(bucket).inc()
        return JSONResponse(
            status_code=429,
            content={"error": {"code": "RATE_LIMITED", "message": "Too many requests. Retry later."}},
            headers={"Retry-After": str(decision.retry_after)},
        )

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics(request: Request) -> Response:
        token = active_settings.metrics_token.get_secret_value() if active_settings.metrics_token else None
        verdict = metrics.metrics_access(
            client_host=request.client.host if request.client else None,
            authorization=request.headers.get("authorization"),
            forwarded_for=request.headers.get("x-forwarded-for"),
            token=token,
        )
        if verdict == 401:
            return Response("unauthorized", status_code=401, headers={"WWW-Authenticate": "Bearer"})
        if verdict != 200:
            return Response("not found", status_code=404)
        body, content_type = metrics.render()
        return Response(body, media_type=content_type)

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        req_start_time = time.perf_counter()
        correlation_id = _correlation_id(request.headers.get("X-Correlation-ID"))
        request.state.correlation_id = correlation_id
        
        # W3C TraceContext propagation
        from .telemetry.tracer import (
            get_tracer,
            parse_traceparent,
            format_traceparent,
            generate_trace_id,
            generate_span_id,
        )
        incoming_tp = request.headers.get("traceparent")
        incoming_tid = request.headers.get("X-Trace-Id")
        parsed_tp = parse_traceparent(incoming_tp)
        if parsed_tp:
            trace_id, parent_span_id, _ = parsed_tp
        elif incoming_tid and len(incoming_tid.strip()) == 32:
            trace_id = incoming_tid.strip()
            parent_span_id = None
        else:
            trace_id = generate_trace_id()
            parent_span_id = None

        request.state.trace_id = trace_id
        tracer = get_tracer()
        span_mgr = tracer.start_span(
            f"http.{request.method.lower()} {request.url.path}",
            trace_id=trace_id,
            parent_span_id=parent_span_id,
            attributes={"http.method": request.method, "http.url": str(request.url), "correlation_id": correlation_id},
        )
        active_span = span_mgr.__enter__()

        host_token = tool_policy.set_request_host(request.headers.get("host"))
        from .integrations.remote_pc import request_pc
        pc_context_token = request_pc.set(None)
        try:
            # The live instance is private as a whole, including routes that
            # do not have their own persistence/auth dependency. Minimal liveness,
            # CORS preflight, realtime URL discovery, and speech synthesis remain
            # accessible so audio and voice connection never hit a 401 wall.
            _exempt_paths = {
                "/metrics",  # handler enforces loopback / bearer-token access itself
                "/health/live",
                "/api/health",
                "/v1/readiness",
                "/api/v1/readiness",
                "/api/readiness",
                "/readiness",
                "/v1/realtime/url",
                "/api/v1/realtime/url",
                "/v1/speech/synthesis",
                "/api/v1/speech/synthesis",
                "/api/telemetry/metrics",
                "/v1/telemetry/metrics",
                "/api/telemetry/traces",
                "/v1/telemetry/traces",
                # Agency, neural-lab, identity and personality used to be listed
                # here (and skipped by prefix below). They drive or mutate state
                # shared by every user (the autonomous agency loop, model/adapter
                # registry, the one persona), so in clerk mode they now need a
                # verified session like every other private route.
            }
            if (
                active_settings.auth_mode == "clerk"
                and request.method != "OPTIONS"
                and request.url.path not in _exempt_paths
                and not is_telephony_webhook(request.url.path)
                and not request.url.path.startswith(AUTH_EXEMPT_PREFIXES)
            ):
                try:
                    if memory_service is None:
                        raise HinaaError("AUTH_NOT_CONFIGURED", "Private runtime requires persistence.", 503)
                    auth = await asyncio.to_thread(
                        resolve_auth, request, active_settings, memory_service,
                        authorization=request.headers.get("Authorization"),
                        x_hinaa_dev_user=request.headers.get("X-HINAA-Dev-User"),
                    )
                    request.state.hinaa_auth = auth
                    user_id_var.set(auth.user_id)
                    if auth.mode == "clerk":
                        request_pc.set((request.headers.get("X-HINAA-PC-Session", ""), auth.auth_subject))
                except HinaaError as error:
                    active_span.record_error(error)
                    span_mgr.__exit__(type(error), error, None)
                    limited = _rate_limit_check(request, None)
                    if limited is not None:
                        return limited
                    return await hinaa_error_handler(request, error)
            auth_state = getattr(request.state, "hinaa_auth", None)
            limited = _rate_limit_check(request, getattr(auth_state, "user_id", None))
            if limited is not None:
                span_mgr.__exit__(None, None, None)
                return limited
            response = await call_next(request)
            active_span.set_attribute("http.status_code", response.status_code)
            span_mgr.__exit__(None, None, None)
        except Exception as exc:
            active_span.record_error(exc)
            span_mgr.__exit__(type(exc), exc, None)
            raise
        finally:
            request_pc.reset(pc_context_token)
            tool_policy.reset_request_host(host_token)
        
        dur_ms = round((time.perf_counter() - req_start_time) * 1000, 2)
        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Trace-Id"] = trace_id
        response.headers["traceparent"] = format_traceparent(trace_id, active_span.span_id, True)
        response.headers["Server-Timing"] = f"total;dur={dur_ms}"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    # Add order is inside-out: body limit -> CORS (so 413/429/401 carry CORS
    # headers) -> observability (outermost, sees every response).
    app.add_middleware(
        BodyLimitMiddleware,
        max_bytes=active_settings.max_body_bytes,
        max_upload_bytes=active_settings.max_upload_bytes,
    )
    app.add_middleware(
        CORSMiddleware,
        **cors_settings(active_settings),  # type: ignore[arg-type]
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "PATCH", "OPTIONS"],
        expose_headers=["X-Correlation-ID", "X-Request-Id", "Retry-After", "X-HINAA-Provider", "X-HINAA-Latency-Ms", "X-Trace-Id", "traceparent", "Server-Timing"],
    )
    app.add_middleware(ObservabilityMiddleware)
    init_otel(app, active_settings, session_factory=session_factory)

    @app.get("/health/live")
    @app.get("/api/health")
    async def liveness() -> dict[str, str]:
        return {"status": "ok", "service": "hinaa-api", "version": __version__}

    from .routers.telemetry_router import router as telemetry_router
    from .routers.agency_router import router as agency_router
    from .routers.neural_lab_router import router as neural_lab_router
    app.include_router(telemetry_router)
    app.include_router(agency_router)
    app.include_router(neural_lab_router)

    from .routers.identity_router import router as identity_router
    from .routers.voice_router import router as voice_router
    from .routers.research_router import router as research_router
    from .routers.browser_tasks_router import router as browser_tasks_router
    from .routers.coding_sandbox_router import router as coding_sandbox_router
    app.include_router(identity_router)
    app.include_router(voice_router)
    app.include_router(research_router)
    app.include_router(browser_tasks_router)
    app.include_router(coding_sandbox_router)

    # ─── PHASE 09: CREATIVE STUDIO & MULTIMODAL ENDPOINTS ───────────────────
    # Phase 09 Creative Studio Surface extracted to routers/creative_router.py
    # Phase 10 Long-Term Memory Surface extracted to routers/memory_p10_router.py

    from .routers.application_health import register_application_health
    route_context.bind(locals())
    register_application_health(route_context)
    _creative_estimate = route_context._creative_estimate
    readiness = route_context.readiness

    from .routers.application_capabilities import register_application_capabilities
    route_context.bind(locals())
    register_application_capabilities(route_context)

    from .routers.application_providers import register_application_providers
    route_context.bind(locals())
    register_application_providers(route_context)

    from .routers.application_commands import register_application_commands
    route_context.bind(locals())
    register_application_commands(route_context)

    from .routers.application_studio import register_application_studio
    route_context.bind(locals())
    register_application_studio(route_context)


    from .routers.application_tools import register_application_tools
    route_context.bind(locals())
    register_application_tools(route_context)

    # -----------------------------------------------------------------------
    # Frontier Agent Harness & Fleet Endpoints
    # -----------------------------------------------------------------------
    from .routers.harness_router import router as harness_router
    app.include_router(harness_router)

    # -----------------------------------------------------------------------
    # RAG Knowledge Endpoints
    # -----------------------------------------------------------------------

    from .routers.application_retrieval import register_application_retrieval
    route_context.bind(locals())
    register_application_retrieval(route_context)


    from .routers.application_projects import register_application_projects
    route_context.bind(locals())
    register_application_projects(route_context)
    _agent_user_ids = route_context._agent_user_ids
    _resolved_tool_owner = route_context._resolved_tool_owner
    _workspace_user_id = route_context._workspace_user_id

    # Phase 14 Artifact OS Surface extracted to routers/artifacts_router.py
    from .routers.artifacts_router import build_artifacts_router
    app.include_router(build_artifacts_router(artifact_service, active_settings))

    from .routers.application_conversations import register_application_conversations
    route_context.bind(locals())
    register_application_conversations(route_context)

    from .routers.application_tasks import register_application_tasks
    route_context.bind(locals())
    register_application_tasks(route_context)

    from .routers.application_chat import register_application_chat
    route_context.bind(locals())
    register_application_chat(route_context)

    from .routers.application_speech import register_application_speech
    route_context.bind(locals())
    register_application_speech(route_context)

    from .routers.application_privacy import register_application_privacy
    route_context.bind(locals())
    register_application_privacy(route_context)

    from .routers.application_catalog import register_application_catalog
    route_context.bind(locals())
    register_application_catalog(route_context)

    # ── Generic /api/v1 aliases ─────────────────────────────────────
    # Routes are canonically declared at /v1/... but the frontend addresses
    # the API as /api/v1/... (mixed usage predates this). Mirror every
    # declared /v1 route under the /api prefix so no endpoint is ever
    # unreachable. Explicit /api/v1 declarations above are preserved.
    # FastAPI registers each method as its own route with its own handler,
    # so aliases must be per (path, method) — merging methods onto one
    # route would serve the first handler for every method.
    alias_routes: dict[str, dict[str, tuple[object, str]]] = {}
    for route in list(app.routes):
        path = getattr(route, "path", "")
        if not path.startswith("/v1/"):
            continue
        methods = {m for m in (getattr(route, "methods", None) or ()) if m not in {"HEAD", "OPTIONS"}}
        if not methods:
            continue
        per_method = alias_routes.setdefault(f"/api{path}", {})
        route_name = str(getattr(route, "name", path))
        for method in methods:
            per_method.setdefault(method, (route.endpoint, route_name))

    existing_paths = {getattr(r, "path", "") for r in app.routes}
    for alias_path, per_method in alias_routes.items():
        if alias_path in existing_paths:
            continue
        for method, (endpoint, route_name) in per_method.items():
            app.add_api_route(
                alias_path,
                endpoint,  # type: ignore[arg-type]
                methods=[method],
                name=f"api_alias_{route_name}_{method.lower()}",
                include_in_schema=False,
            )

    from .routers.application_telemetry import register_application_telemetry
    route_context.bind(locals())
    register_application_telemetry(route_context)

    # -------------------------------------------------------------------------
    # HINAA OS — Phase 11 Multi-Agent Swarms & Autonomous Tooling Endpoints
    # -------------------------------------------------------------------------
    from .routers.agents_router import router as agents_router
    async def bind_run_owner(request: Request, auth=Depends(conversation_auth)):
        request.state.hinaa_auth = auth

    app.include_router(agents_router, dependencies=[Depends(bind_run_owner)])

    # =========================================================================
    # PHASE 13 — AUTOPILOT & PERSISTENT BACKGROUND OPERATIONS
    # =========================================================================
    from .runs.router import create_router as create_runs_router
    app.include_router(create_runs_router(run_store, conversation_auth))

    def chat_owner(auth):
        if auth is None: raise HinaaError("AUTH_REQUIRED","Authentication required.",401)
        return auth.user_id

    @app.post("/v1/agent/turns/{client_request_id}/cancel",status_code=202)
    async def cancel_agent_request(client_request_id: str,auth=Depends(conversation_auth)):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",client_request_id):
            raise HinaaError("INVALID_REQUEST_ID","Invalid client request ID.",422)
        return chat_loop.cancel_request(chat_owner(auth),client_request_id)

    @app.get("/v1/runs/{run_id}/chat")
    async def get_chat_run(run_id: str, auth=Depends(conversation_auth)):
        state=chat_loop.state(run_id,chat_owner(auth))
        pending=state["pending"][0] if state["pending"] else None
        return {**run_store.get(chat_owner(auth),run_id),"finalPlan":state["finalPlan"],"pending":pending}

    @app.post("/v1/runs/{run_id}/cancel")
    async def cancel_chat_run(run_id: str, auth=Depends(conversation_auth)):
        return chat_loop.cancel(run_id,chat_owner(auth))

    @app.post("/v1/runs/{run_id}/resume")
    async def resume_chat_run(run_id: str, auth=Depends(conversation_auth)):
        state=chat_loop.state(run_id,chat_owner(auth))
        if run_store.get(chat_owner(auth),run_id)["status"] in {"succeeded","failed","cancelled","budget_exhausted"}:
            raise HinaaError("RUN_TERMINAL","A terminal run cannot be resumed.",409)
        chat_loop.launch(run_id,chat_owner(auth))
        return {"runId":run_id,"status":"resuming"}

    @app.post("/v1/runs/{run_id}/approve")
    async def approve_chat_step(run_id: str, body: dict=Body(...), auth=Depends(conversation_auth)):
        return chat_loop.approve(run_id,chat_owner(auth),body.get("approvalId"))

    from .routers.autopilot_router import router as autopilot_router
    app.include_router(autopilot_router, dependencies=[Depends(bind_run_owner)])

    route_context.bind(locals())
    return app


app = create_app()
