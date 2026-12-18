"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_commands(_context):
    @_context.app.get("/v1/commands")
    @_context.app.get("/api/v1/commands")
    async def command_registry() -> dict[str, _legacy.Any]:
        """Return the canonical command registry with availability based on provider configuration."""
        from hinaa_api.commands.registry import list_commands, CapabilityStatus
        from hinaa_api.providers.youcom import YouComClient
        from hinaa_api.tools.image_generate import comfyui_provider

        commands = list_commands()
        youcom_client = YouComClient(_context.active_settings)
        comfyui_ready = await comfyui_provider.health_check()

        # Availability has to be measured. These were previously marked AVAILABLE
        # unconditionally, so the palette advertised /memory, /plan, /model, /voice,
        # /avatar and /goal as ready even with no database, no agent runtime, no
        # chat brain and no speech provider configured.
        #
        # `ollama` is deliberately absent: `ollama_base_url` defaults to
        # http://localhost:11434, so `ollama_configured` is true for every install
        # and would make `has_brain` unconditionally true again.
        has_brain = any(
            (
                bool(getattr(_context.active_settings, f"{name}_configured", False))
                for name in (
                    "claude", "gemini", "openai", "qwen", "groq", "custom",
                    "agent_router", "codecraft", "cx_gateway",
                    "pgsgrove", "seekai", "tokentable", "xkiro", "cavoti", "apmix", "explabs",
                )
            )
        ) or bool(_legacy.os.environ.get("DEEPSEEK_API_KEY") or _legacy.os.environ.get("DEEPSEEK_PKAY_API_KEY"))
        has_speech = any(
            bool(getattr(_context.active_settings, f"{name}_configured", False))
            for name in ("elevenlabs", "azure", "fish_audio", "deepgram")
        )
        persistence_on = bool(_context.active_settings.persistence_enabled)
        runtime_on = bool(_context.active_settings.agent_runtime_enabled)

        # Configuration and providers are not the only precondition: something has
        # to answer the tool call the command produces. `_map_explicit_command`
        # refuses to propose a tool no handler owns, so a command whose handler is
        # missing can only ever return plain chat that still carries the "/command"
        # token — not the feature its palette row advertises.
        #
        # Deliberately absent from this map: `avatar_config` and `settings` are
        # served by browser surfaces this tab opens, `memory` writes through
        # MemoryService rather than a tool call, `agent_goal` runs on the agent
        # kernel's planner, and the web, image, document and playback rows resolve
        # to handlers the registry actually owns.
        from hinaa_api.tools.registry import registry as tool_registry

        _TOOL_DELIVERED = {
            "analysis": "analyze_text",
            "summarization": "summarize_text",
            "planning": "create_plan",
            "file_search": "search_files",
            "model_selection": "switch_model",
            "voice_config": "voice_config",
            "automation": "create_automation",
        }
        unhandled = {
            capability
            for capability, handler in _TOOL_DELIVERED.items()
            if tool_registry.get_tool(handler) is None
        }

        result = []
        for cmd in commands:
            # Determine availability based on provider configuration
            availability = CapabilityStatus.UNCONFIGURED
            if cmd.capability in {"web_search", "web_research", "web_answer", "web_extract", "image_search", "cited_answer"}:
                availability = CapabilityStatus.AVAILABLE if youcom_client.configured else CapabilityStatus.UNCONFIGURED
            elif cmd.capability in {"image_generation", "pdf_generation", "document_generation", "presentation_generation"}:
                availability = CapabilityStatus.AVAILABLE if comfyui_ready else CapabilityStatus.DEGRADED
            elif cmd.capability in {"summarization", "analysis"}:
                availability = CapabilityStatus.AVAILABLE if has_brain else CapabilityStatus.UNCONFIGURED
            elif cmd.capability == "model_selection":
                availability = CapabilityStatus.AVAILABLE if has_brain else CapabilityStatus.UNCONFIGURED
            elif cmd.capability in {"planning", "agent_goal"}:
                availability = CapabilityStatus.AVAILABLE if runtime_on else CapabilityStatus.UNAVAILABLE
            elif cmd.capability == "memory":
                availability = CapabilityStatus.AVAILABLE if persistence_on else CapabilityStatus.UNAVAILABLE
            elif cmd.capability == "file_search":
                availability = CapabilityStatus.AVAILABLE if persistence_on else CapabilityStatus.DEGRADED
            elif cmd.capability == "voice_config":
                availability = CapabilityStatus.AVAILABLE if has_speech else CapabilityStatus.UNCONFIGURED
            elif cmd.capability == "avatar_config":
                availability = CapabilityStatus.AVAILABLE  # browser-side rendering only
            elif cmd.capability == "settings":
                availability = CapabilityStatus.AVAILABLE  # browser-side only
            elif cmd.capability == "automation":
                availability = CapabilityStatus.CONFIGURED  # Requires worker setup
            elif cmd.capability == "media_playback":
                availability = CapabilityStatus.DEGRADED  # Requires browser YouTube

            # A ceiling, never a rewrite: a row that already reports a missing
            # dependency keeps that more specific reason, so only an over-claim
            # of readiness is corrected here.
            if cmd.capability in unhandled and availability in {
                CapabilityStatus.AVAILABLE,
                CapabilityStatus.CONFIGURED,
            }:
                availability = CapabilityStatus.UNAVAILABLE

            result.append({
                "name": cmd.name,
                "aliases": cmd.aliases,
                "description": cmd.description,
                "descriptionShort": cmd.descriptionShort,
                "examples": cmd.examples,
                "inputSchema": cmd.inputSchema,
                "capability": cmd.capability,
                "riskLevel": cmd.riskLevel.value,
                "approvalPolicy": cmd.approvalPolicy.value,
                "availability": availability.value,
                "executionLocation": cmd.executionLocation.value,
                "requiresAuth": cmd.requiresAuth,
            })

        return {"commands": result, "version": 1}

    @_context.app.get("/v1/voice-profiles", response_model=list[_legacy.VoiceProfile])
    async def voice_profiles() -> list[_legacy.VoiceProfile]:
        return _legacy.public_profiles(
            _context.active_settings.azure_speech_female_voice,
            _context.active_settings.azure_speech_male_voice,
        )

    @_context.app.post("/v1/realtime/ticket")
    @_context.app.post("/api/v1/realtime/ticket")
    async def realtime_ticket(request: _legacy.Request) -> dict[str, object]:
        """Buy the identity a WebSocket handshake cannot carry.

        A browser cannot set an Authorization header when it opens a socket, so
        the voice route would otherwise never learn who it is talking to and
        would answer with no memory of him. He asks here instead, over a request
        that does prove who he is, and spends the result in the socket's first
        frame. The ticket is short lived and single use, and it never rides in a
        URL where a proxy or an access log could keep it.
        """
        from hinaa_api.integrations.remote_pc import request_pc
        auth = await _context.conversation_auth(request)
        if auth is None:
            raise _legacy.HinaaError(
                "PERSISTENCE_DISABLED",
                "This instance keeps no user records, so a voice session has no "
                "identity to bind to.",
                503,
                True,
            )
        return {
            "ticket": _legacy.realtime_tickets.issue(auth.user_id, pc_context=request_pc.get()) if request_pc.get() else _legacy.realtime_tickets.issue(auth.user_id),
            "expiresInSeconds": _legacy.realtime_tickets.TICKET_TTL_SECONDS,
        }

    @_context.app.websocket("/v1/realtime")
    @_context.app.websocket("/api/v1/realtime")
    async def realtime_session(websocket: _legacy.WebSocket) -> None:
        await _context.realtime.handle(websocket, user_id=_context._resolve_user_id(websocket))

    @_context.app.get("/v1/realtime/url")
    @_context.app.get("/api/v1/realtime/url")
    async def realtime_url(request: _legacy.Request) -> dict[str, object]:
        """Where a browser must open the realtime WebSocket.

        The deployed frontend cannot use its own origin: Vercel rewrites proxy
        HTTP but not WebSocket upgrades, so wss://<vercel-host>/…/realtime can
        never reach this process. The tunnel hostname also changes every time a
        quick tunnel restarts, so the answer is derived per request rather than
        baked into the bundle.
        """
        configured = (_context.active_settings.realtime_public_origin or "").strip()
        if not configured:
            try:
                import json
                from pathlib import Path
                state_file = _legacy.live_runner_state_path(_context.active_settings.live_runner_state_file)
                if state_file.exists():
                    state_data = json.loads(state_file.read_text("utf-8"))
                    configured = (state_data.get("tunnelOrigin") or state_data.get("publishedOrigin") or "").strip()
            except Exception:
                pass
        host = (request.headers.get("host") or "").strip()
        forwarded_host = (request.headers.get("x-forwarded-host") or "").strip()

        chosen = _legacy.choose_realtime_origin(
            configured=configured,
            host=host,
            edge_request=_legacy.reached_through_edge(request),
        )
        origin = chosen.origin or ""

        is_local = origin.split(":")[0] in {"localhost", "127.0.0.1", "[::1]"}
        forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
        tls = forwarded_proto == "https" if forwarded_proto else not is_local
        return {
            "url": f"{'wss' if tls else 'ws'}://{origin}/v1/realtime" if origin else None,
            "source": chosen.source,
            "observed": {"host": host or None, "xForwardedHost": forwarded_host or None},
        }
