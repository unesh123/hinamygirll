"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from starlette.background import BackgroundTask
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_chat(_context):
    @_context.app.post("/v1/conversations/turns:stream")
    @_context.app.post("/api/v1/conversations/turns:stream")
    async def stream_turn(request: _legacy.Request, body: _legacy.TurnRequest) -> _legacy.StreamingResponse:
        # The web client normally sends its resolved provider explicitly. For
        # direct local API callers, inherit the CX-first server preference only
        # when providerMode was omitted; a machine without CX configuration
        # still receives the deterministic local mock fallback instead of an
        # opaque configuration failure.
        if "providerMode" not in body.model_fields_set:
            default_mode = _context.active_settings.provider_mode
            if default_mode == "cx-gateway" and not _context.active_settings.cx_gateway_configured and _context.active_settings.environment != "production":
                default_mode = "mock"
            body = body.model_copy(update={"providerMode": default_mode})
        user_id = _context._resolve_user_id(request)

        agent_run = None
        owner_id = user_id or (
            _context.active_settings.dev_auth_subject
            if (_context.active_settings.allow_tunnel_dev_auth or not _legacy.reached_through_edge(request))
            else None
        )
        is_agent_request = (
            body.text.strip().startswith(("/deep", "/agent", "/plan", "/workflow"))
            or body.responseMode in ("automation", "research")
            or bool(_legacy.re.search(r"\b(deep\s+research|audit\s+the\s+entire|refactor\s+the\s+entire|step\s+by\s+step\s+plan\s+and\s+execute)\b", body.text, _legacy.re.I))
        )
        # Ownership is checked before the stream opens so a foreign
        # conversation/session id is a plain 404, not an error event mid-stream.
        _context.service.assert_conversation_access(body, owner_id or user_id)
        _context.service.validate_model_selection(body)
        autonomous = (
            body.agentMode or body.responseMode == "automation"
            or body.text.strip().startswith(("/agent", "/workflow"))
            or bool(_legacy.re.search(r"(?i)\b(?:read|list|write|summari[sz]e)\b.{0,100}\b(?:files?|directory|folder|report\.\w+|[\w-]+\.(?:txt|md|csv|json))\b",body.text))
            # Engineering tasks run as multi-step agent work, not a single reply.
            or bool(_legacy.re.search(r"(?i)\b(?:fix|debug|refactor|implement)\b.{0,80}\b(?:bug|code|repo|repository|function|feature|tests?|script|error)\b|\b(?:run|execute)\b.{0,40}\b(?:command|script|tests?|python|code)\b|\b(?:open|create|raise|make)\b.{0,30}\b(?:pull\s+request|github\s+issue)\b",body.text))
        ) and body.responseMode != "concise_voice"
        from hinaa_api.tools.search_policy import effective_search_provider, PaidSearchApprovalRequired
        from hinaa_api.memory.extraction import is_casual
        paid_search_turn = not is_casual(body.text) and effective_search_provider(_context.active_settings) != "free" and (
            body.responseMode == "research" or _context.service._should_pre_search(body.text)
        )
        if paid_search_turn:
            if not _context.active_settings.agent_runtime_enabled or body.responseMode == "concise_voice":
                raise PaidSearchApprovalRequired()
            autonomous = True
        if _context.active_settings.agent_runtime_enabled and owner_id and autonomous:
            from hinaa_api.runs.contracts import Budget
            if not user_id:
                raise _legacy.HinaaError("AUTH_REQUIRED","Autonomous chat requires a named identity and enabled persistence.",401)
            try:
                budget = Budget.model_validate(body.agentBudget or {"maxSteps":_context.active_settings.agent_max_steps,"maxWallMs":int(_context.active_settings.agent_run_timeout_seconds*1000),"maxCostUsd":_context.active_settings.agent_default_max_cost_usd})
            except ValueError:
                raise _legacy.HinaaError("INVALID_RUN_BUDGET","Run budget values are invalid.",422) from None
            run_id = _context.chat_loop.start(body, owner_id, request.headers.get("host"), budget)
            async def autonomous_stream():
                yield _context.service._event("run.started",{"runId":run_id,"mode":"agent"})
                async for event in _context.chat_loop.events(run_id,owner_id):
                    yield _context.service._event("run.event",{"event":event.model_dump(mode="json")})
                state=_context.chat_loop.state(run_id,owner_id)
                if state["finalPlan"]:
                    plan=state["finalPlan"]
                else:
                    from hinaa_api.prompts import build_plan_from_text
                    plan=build_plan_from_text(text="Task details and required actions are shown below.",companion_id=body.companionId,language=body.language,depth="conversational").model_dump(mode="json")
                plan["runId"]=run_id
                plan["toolRequests"]=[]
                yield _context.service._event("plan",{"plan":plan})
            return _legacy.StreamingResponse(autonomous_stream(),media_type="application/x-ndjson",
                background=BackgroundTask(_context.service._process_memory_after_reply, body, user_id))
        if _context.active_settings.agent_runtime_enabled and _context.agent_runtime is not None and owner_id and is_agent_request:
            agent_run = _context.agent_runtime.create_run(
                goal=body.text,
                user_id=owner_id,
                conversation_id=body.conversationId or body.sessionId,
            )

        async def guarded_stream():  # type: ignore[no-untyped-def]
            # The run ledger is the audit trail for "did she actually stop?":
            # a start row here and a stop/idle row in the finally below.
            turn_id = request.state.correlation_id
            req_trace_id = getattr(request.state, "trace_id", "") or turn_id
            turn_t0 = _legacy.time.perf_counter()
            first_token_ms: float | None = None
            total_chars_streamed = 0
            stream_ledger = _legacy.get_run_ledger()
            stream_ledger.record_turn_start(
                turn_id,
                session_id=body.sessionId,
                provider=body.providerMode,
            )
            turn_completed = False
            ledger_plan: dict[str, _legacy.Any] | None = None
            stream_plan = None
            stream_step = None
            pending_runtime_events: list[_context.AgentEvent] = []
            runtime_events_flushed = False
            try:
                if agent_run:
                    created_events = _context.agent_runtime.get_events(agent_run.run_id, {agent_run.user_id}) or []
                    if created_events:
                        pending_runtime_events.append(created_events[-1])
                    stream_plan, stream_step, started_events = _context.agent_runtime.begin_stream_turn(agent_run)
                    pending_runtime_events.extend(started_events)

                final_plan_payload: dict[str, _legacy.Any] | None = None
                stream_iter = _context.service.stream_turn(
                    body, request.state.correlation_id, user_id=owner_id or user_id
                ).__aiter__()
                # Liveness decides, not wall clock. A documented report is a long
                # generation, and a recovery chain that has to hand the turn to a
                # second or third brain spends minutes doing it. The fixed deadline
                # here killed that work mid-flight: measured on production, a report
                # run died at exactly run_timeout (300s) while its claude fallback was
                # returning HTTP 200s. The provider stream layer one level down already
                # uses an idle timeout plus an absolute ceiling, so this layer matches it
                # instead of running its own stricter wall clock.
                run_budget = (
                    _context.agent_runtime.run_timeout
                    if (agent_run and _context.agent_runtime and getattr(_context.agent_runtime, "run_timeout", None))
                    else None
                )
                idle_timeout = (
                    min(run_budget, _context.active_settings.llm_stream_idle_timeout_seconds)
                    if run_budget is not None
                    else None
                )
                ceiling_at = (
                    _legacy.time.time() + max(_context.active_settings.llm_stream_ceiling_seconds, idle_timeout)
                    if idle_timeout is not None
                    else None
                )
                while True:
                    try:
                        if idle_timeout is None:
                            event = await stream_iter.__anext__()
                        else:
                            time_left = ceiling_at - _legacy.time.time()
                            if time_left <= 0:
                                raise TimeoutError()
                            event = await _legacy.asyncio.wait_for(
                                stream_iter.__anext__(),
                                timeout=max(0.001, min(idle_timeout, time_left)),
                            )
                    except StopAsyncIteration:
                        break
                    except (TimeoutError, _legacy.asyncio.TimeoutError):
                        raise _legacy.HinaaError("RUN_TIMEOUT", "Agent run exceeded configured execution deadline.", 408, False)
                    try:
                        decoded = _legacy.json.loads(event.decode("utf-8"))
                        ev_type = decoded.get("type")
                        if ev_type == "text.delta":
                            if first_token_ms is None:
                                first_token_ms = round((_legacy.time.perf_counter() - turn_t0) * 1000, 2)
                            total_chars_streamed += len(decoded.get("delta", ""))
                        elif ev_type == "plan" and isinstance(decoded.get("plan"), dict):
                            final_plan_payload = decoded["plan"]
                            ledger_plan = final_plan_payload
                            for change in final_plan_payload.get("memoryChanges", []):
                                yield _context.service._event("memory.created", change)
                    except (UnicodeDecodeError, _legacy.json.JSONDecodeError, AttributeError):
                        pass
                    yield event
                    if pending_runtime_events and not runtime_events_flushed:
                        runtime_events_flushed = True
                        for runtime_event in pending_runtime_events:
                            yield _context._runtime_event_payload(runtime_event)

                if agent_run and stream_plan and stream_step:
                    completed_events = _context.agent_runtime.complete_stream_turn(
                        agent_run,
                        stream_plan,
                        stream_step,
                        result=final_plan_payload,
                    )
                    for runtime_event in completed_events:
                        yield _context._runtime_event_payload(runtime_event)
                turn_completed = True
                turn_dur_ms = round((_legacy.time.perf_counter() - turn_t0) * 1000, 2)
                yield _context.service._event(
                    "telemetry.trace",
                    {
                        "traceId": req_trace_id,
                        "providerMode": body.providerMode,
                        "brainModel": body.brainModel or "",
                        "ttftMs": first_token_ms,
                        "totalDurationMs": turn_dur_ms,
                        "charsStreamed": total_chars_streamed,
                        "status": "completed",
                    },
                )
            except _legacy.HinaaError as error:
                _legacy.logger.warning(
                    "Streamed turn failed: code=%s message=%s cause=%s",
                    error.code,
                    error.message,
                    getattr(error, "developer_message", None),
                )
                if agent_run:
                    for runtime_event in _context.agent_runtime.fail_stream_turn(
                        agent_run,
                        step=stream_step,
                        code=error.code,
                        message=error.message,
                    ):
                        yield _context._runtime_event_payload(runtime_event)
                yield _context.service._event(
                    "error",
                    {
                        "code": error.code,
                        "message": error.message,
                        "retryable": error.retryable,
                        "correlationId": request.state.correlation_id,
                        # A turn that dies before its plan event used to leave the
                        # client holding nothing but the mode it asked for, so a
                        # Claude request that 403'd kept a Claude badge on screen.
                        "routing": _legacy._routing_truth(_context.active_settings, body.providerMode),
                    },
                )
            except Exception as error:
                if agent_run:
                    for runtime_event in _context.agent_runtime.fail_stream_turn(
                        agent_run,
                        step=stream_step,
                        code="STREAM_ERROR",
                        message=str(error),
                    ):
                        yield _context._runtime_event_payload(runtime_event)
                raise
            finally:
                # One terminal row per turn: the delivered text and the idle
                # timestamp the stop-fix is judged by.
                stream_ledger.record_turn_stop(
                    turn_id,
                    response_text=_legacy._ledger_response_text(ledger_plan),
                    status="completed" if turn_completed else "aborted",
                    provider=body.providerMode,
                )
                try:
                    from hinaa_api.telemetry.metrics import record_turn_metrics
                    final_turn_dur = round((_legacy.time.perf_counter() - turn_t0) * 1000, 2)
                    ttft_val = first_token_ms if first_token_ms is not None else final_turn_dur
                    record_turn_metrics(
                        trace_id=req_trace_id,
                        provider_id=body.providerMode,
                        model=body.brainModel or "default",
                        ttft_ms=ttft_val,
                        model_latency_ms=ttft_val,
                        total_turn_ms=final_turn_dur,
                        chars_generated=total_chars_streamed,
                        success=turn_completed,
                    )
                except Exception:
                    pass

        return _legacy.StreamingResponse(guarded_stream(), media_type="application/x-ndjson",
            background=BackgroundTask(_context.service._process_memory_after_reply, body, user_id))

    @_context.app.post("/v1/astra/turns:stream")
    @_context.app.post("/api/v1/astra/turns:stream")
    async def stream_astra_turn(request: _legacy.Request, body: _legacy.AstraRequest = _legacy.Body(...)) -> _legacy.StreamingResponse:
        user_id = _context._resolve_user_id(request)
        # The server-resolved identity always wins: a client-sent user_id used to
        # be honoured here and let a caller run turns as (and read) another user.
        body = body.model_copy(update={"user_id": user_id})

        async def astra_event_generator():
            async for event in _context.astra_runtime.stream_turn(body):
                yield event.to_sse()

        return _legacy.StreamingResponse(
            astra_event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @_context.app.delete("/v1/sessions/{session_id}", status_code=204)
    async def clear_session(session_id: str) -> _legacy.Response:
        _context.service.memory.clear(session_id)
        return _legacy.Response(status_code=204)
