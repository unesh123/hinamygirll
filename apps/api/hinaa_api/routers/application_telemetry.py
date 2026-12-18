"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_telemetry(_context):
    @_context.app.get("/v1/ledger/turns")
    @_context.app.get("/api/v1/ledger/turns")
    async def ledger_turns(limit: int = 20) -> dict[str, _legacy.Any]:
        """Recent conversation turns with their stop/idle timestamps."""
        return {"turns": [t.as_dict() for t in _legacy.get_run_ledger().recent_turns(limit)]}

    @_context.app.get("/v1/ledger/tts")
    @_context.app.get("/api/v1/ledger/tts")
    async def ledger_tts(limit: int = 20) -> dict[str, _legacy.Any]:
        """Recent voice requests: provider, voice, model, latency, outcome."""
        return {"events": _legacy.get_run_ledger().recent_tts(limit)}

    @_context.app.get("/v1/ledger/motion")
    @_context.app.get("/api/v1/ledger/motion")
    async def ledger_motion(limit: int = 50) -> dict[str, _legacy.Any]:
        """Recent animation/idle state changes reported by the client."""
        return {"events": _legacy.get_run_ledger().recent_motion(limit)}

    @_context.app.post("/v1/ledger/motion")
    @_context.app.post("/api/v1/ledger/motion")
    async def ledger_motion_write(payload: dict[str, _legacy.Any] = _legacy.Body(...)) -> dict[str, bool]:
        _legacy.get_run_ledger().record_motion(
            state=str(payload.get("state") or "unknown"),
            session_id=payload.get("sessionId"),
            detail=payload.get("detail"),
        )
        return {"ok": True}

    @_context.app.post("/api/v1/brain/claude")
    async def brain_claude_turn(request: _legacy.Request) -> dict[str, _legacy.Any]:
        """One Claude-routed agentic turn (native tool loop; confirmations stay pending)."""
        from hinaa_api.providers.claude_brain import run_claude_turn

        body = await request.json()
        text = str(body.get("text", "")).strip()
        if not text:
            raise _legacy.HinaaError("INVALID_REQUEST", "text is required", 400, False, True)
        if not _context.active_settings.claude_configured:
            raise _legacy.HinaaError("PROVIDER_CONFIGURATION_MISSING", "Claude is not configured.", 503, False, True)
        result = await run_claude_turn(
            _context.active_settings,
            text,
            system=body.get("system"),
            is_voice=bool(body.get("isVoice")),
            use_tools=bool(body.get("useTools", True)),
            host_header=request.headers.get("host"),
            user_id=_context._resolve_user_id(request),
        )
        return {
            "text": result.text,
            "model": result.route.model,
            "tier": result.route.tier,
            "steps": result.steps,
            "maxStepsReached": result.max_steps_reached,
            "toolEvents": [
                {"tool": e.tool, "status": e.status} for e in result.tool_events
            ],
            "pendingConfirmations": [
                {"tool": e.tool, "parameters": e.input} for e in result.pending_confirmations
            ],
        }

    @_context.app.post("/api/v1/brain/run")
    async def brain_run_stream(request: _legacy.Request):
        """Stream brain orchestration events as Server-Sent Events."""
        from hinaa_api.brain.coordinator import HinaBrainCoordinator, BrainRunEvent
        import json

        body = await request.json()
        user_text = str(body.get("user_text", "")).strip()
        session_id = body.get("session_id")
        turn_id = body.get("turn_id", str(_legacy.uuid4()))
        conversation_history = body.get("conversation_history", [])
        available_tools = body.get("available_tools", [])

        if not user_text:
            return _legacy.JSONResponse({"error": "user_text is required"}, status_code=400)

        # Build a minimal tool_executor that tries to call registered tools
        from hinaa_api.tools.registry import registry as tool_registry
        from hinaa_api.tools import load_all_tools
        load_all_tools()

        from hinaa_api.brain.tool_gate import execute_brain_tool

        async def tool_executor(tool_name: str, params: dict):
            # Brain runs never execute a tool that needs the user's approval:
            # this endpoint has no approval handshake, so it used to be a way
            # around /v1/tools/execute's gate.
            return await execute_brain_tool(tool_name, params, registry=tool_registry)

        coordinator = HinaBrainCoordinator(
            tool_executor=tool_executor,
            max_parallel_specialists=3,
            specialist_timeout=45.0,
        )

        async def event_generator():
            try:
                async for event in coordinator.run_stream(
                    turn_id=turn_id,
                    user_text=user_text,
                    session_id=session_id,
                    conversation_history=conversation_history,
                    available_tools=available_tools,
                ):
                    data = json.dumps({
                        "event_type": event.event_type,
                        "run_id": event.run_id,
                        "specialist": event.specialist,
                        "step_id": event.step_id,
                        "payload": event.payload,
                        "timestamp": event.timestamp,
                    })
                    yield f"data: {data}\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'event_type': 'brain.run.failed', 'payload': {'error': str(e)}})}\n\n"
            yield "data: [DONE]\n\n"

        return _legacy.StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )
