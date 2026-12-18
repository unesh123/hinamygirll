"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_providers(_context):
    @_context.app.get("/v1/providers", response_model=list[_legacy.ProviderStatus])
    @_context.app.get("/api/v1/providers", response_model=list[_legacy.ProviderStatus])
    async def provider_status() -> list[_legacy.ProviderStatus]:
        # A health badge built from configuration outlives the truth, so the
        # brain ledger below overrides it with what recent live calls did.
        # `probe_measured` names the rows whose state this request derived from a
        # socket that actually answered — a /v1/models or /api/tags reply is a
        # live call too, and must not be flattened to "untested".
        probe_measured: set[str] = set()
        cx_state = "unavailable"
        cx_message = "CX Gateway needs CX_GATEWAY_API_KEY and CX_GATEWAY_BASE_URL."
        if _context.active_settings.cx_gateway_configured:
            cx_base = _context.active_settings.cx_gateway_base_url
            if _legacy.is_ephemeral_tunnel(cx_base):
                # A quick tunnel keeps valid-looking config after the tunnel
                # process dies, so only a live answer can call it reachable.
                probe = await _legacy.probe_gateway(cx_base)
                if probe.reachable:
                    cx_state = "healthy"
                    probe_measured.add("cx-gateway")
                    cx_message = (
                        f"CX Gateway ({_context.active_settings.cx_gateway_model}) is reachable and ready."
                    )
                else:
                    cx_state = "unavailable"
                    cx_message = (
                        f"CX Gateway is configured but unreachable. {probe.detail} "
                        "Restart the tunnel and update CX_GATEWAY_BASE_URL, or pick another brain."
                    )
            else:
                cx_state = "healthy"
                cx_message = (
                    f"CX Gateway ({_context.active_settings.cx_gateway_model}) is configured and ready."
                )

        # Probe local Ollama if configured
        ollama_state = "unavailable"
        ollama_message = "Ollama is not running. Start Ollama on http://localhost:11434."
        ollama_models: list[str] = []
        is_server_remote = (
            _context.active_settings.environment in ("production", "preview", "staging")
            or (_context.active_settings.auth_mode != "dev" and any(not o.startswith("http://localhost") and not o.startswith("http://127.0.0.1") for o in _context.active_settings.allowed_origins))
        )
        base = _context.active_settings.active_ollama_base_url.rstrip("/")
        # An outage of one app/endpoint must not poison a new deployment's probe.
        ollama_probe_key = f"ollama:{id(_context.app)}:{base}"
        is_loopback = "127.0.0.1" in base or "localhost" in base or "0.0.0.0" in base
        if _context.active_settings.ollama_configured:
            cached_ollama = _legacy._probe_cached(ollama_probe_key)
            if cached_ollama is not None:
                ollama_state, ollama_message, ollama_models = cached_ollama
            elif is_server_remote and is_loopback:
                # `desktop_bridge` is not a legal ProviderStatus.state, so it is
                # kept out of the status field and named in the message instead.
                ollama_state = "unavailable"
                ollama_message = (
                    "Ollama is configured as a Desktop Bridge (127.0.0.1:11434). "
                    "Desktop models require client bridge when connecting to remote server."
                )
            else:
                try:
                    if base.endswith("/v1"):
                        base = base[:-3].rstrip("/")
                    base = base.replace("localhost", "127.0.0.1")
                    async with _legacy.httpx.AsyncClient(timeout=3.0) as probe_client:
                        tags_resp = await probe_client.get(f"{base}/api/tags")
                        if tags_resp.status_code == 200:
                            tags_data = tags_resp.json()
                            models_list = tags_data.get("models") or []
                            for m in models_list:
                                name = m.get("name") or m.get("model")
                                if name and name not in ollama_models:
                                    ollama_models.append(name)
                            ollama_state = "healthy"
                            probe_measured.add("ollama")
                            def_model = _context.active_settings.active_ollama_model
                            if def_model not in ollama_models and ollama_models:
                                def_model = ollama_models[0]
                            ollama_message = (
                                f"Ollama local engine is online ({len(ollama_models)} model{'s' if len(ollama_models) != 1 else ''} available: {', '.join(ollama_models[:3])})."
                            )
                except Exception as exc:
                    _legacy.logger.warning("Ollama probe error: %s (%s)", type(exc), exc)
                    ollama_state = "unavailable"
                    ollama_message = (
                        f"Ollama is configured at {_context.active_settings.active_ollama_base_url} but unreachable. "
                        "Ensure Ollama is running (`ollama serve`)."
                    )
                    # Remember the failure so the next poll does not repeat
                    # the same 1.5s timeout for a service that is still down.
                    _legacy._probe_store(ollama_probe_key, (ollama_state, ollama_message, ollama_models))

        # OmniRoute is a stopped-or-running fact about a local container, and a
        # stopped one keeps its environment, so only a live /v1/models answer can
        # move it off "unavailable".
        omni_state = "disabled"
        omni_message = (
            "OmniRoute is not enabled. Set HINAA_OMNIROUTE_ENABLED=true to let a local "
            "gateway answer a turn after every configured brain has failed."
        )
        if _context.active_settings.omniroute_configured:
            omni_probe = await _legacy.probe_gateway_models(
                _context.active_settings.active_omniroute_base_url,
                api_key=_context.active_settings.active_omniroute_key,
            )
            if omni_probe.serving:
                omni_state = "healthy"
                probe_measured.add("omniroute")
                omni_message = (
                    f"OmniRoute is serving {omni_probe.model_count} models at "
                    f"{_context.active_settings.active_omniroute_base_url}. It is a fallback: it "
                    "answers only after the configured brains fail."
                )
            else:
                omni_state = "unavailable"
                omni_message = (
                    f"OmniRoute is enabled but not answering: {omni_probe.detail} "
                    "Start the container (`docker start omniroute`) to arm the fallback."
                )
        elif _context.active_settings.omniroute_enabled:
            omni_state = "unavailable"
            omni_message = (
                "OmniRoute is enabled but its OMNIROUTE_BASE_URL is not a loopback "
                "gateway. This backend only routes to a local fallback, so the "
                "owner's prompts never leave the machine through it."
            )

        # Probe AI Gateways concurrently to avoid blocking /v1/providers
        async def _probe_xkiro_gw():
            if not _context.active_settings.xkiro_configured:
                return _legacy.GatewayModelsOutcome(False, 0, "no_url", "XKiro AI needs XKIRO_API_KEY and XKIRO_BASE_URL.")
            return await _legacy.probe_gateway_models(
                _context.active_settings.active_xkiro_base_url,
                api_key=_context.active_settings.active_xkiro_key.get_secret_value() if _context.active_settings.active_xkiro_key else None,
            )

        async def _probe_apmix_gw():
            if not _context.active_settings.apmix_configured:
                return _legacy.GatewayModelsOutcome(False, 0, "no_url", "APMIX.AI needs APMIX_AI_API_KEY and APMIX_AI_BASE_URL.")
            return await _legacy.probe_gateway_models(
                _context.active_settings.active_apmix_base_url,
                api_key=_context.active_settings.active_apmix_key.get_secret_value() if _context.active_settings.active_apmix_key else None,
            )

        async def _probe_oxion_gw():
            if not _context.active_settings.oxion_configured:
                return _legacy.GatewayModelsOutcome(False, 0, "no_url", "Oxion AI needs OXION_AI_API_KEY and OXION_AI_BASE_URL.")
            return await _legacy.probe_gateway_models(
                _context.active_settings.active_oxion_base_url,
                api_key=_context.active_settings.active_oxion_key.get_secret_value() if _context.active_settings.active_oxion_key else None,
            )

        async def _probe_explabs_gw():
            if not _context.active_settings.explabs_configured:
                return _legacy.GatewayModelsOutcome(False, 0, "no_url", "Experiential Labs needs EXPLABS_API_KEY.")
            return await _legacy.probe_gateway_models(
                _context.active_settings.active_explabs_base_url,
                api_key=_context.active_settings.active_explabs_key.get_secret_value() if _context.active_settings.active_explabs_key else None,
            )

        async def _probe_respan_gw():
            if not _context.active_settings.respan_configured:
                return _legacy.GatewayModelsOutcome(False, 0, "no_url", "Respan AI needs RESPAN_AI_API_KEY.")
            return await _legacy.probe_gateway_models(
                _context.active_settings.active_respan_base_url,
                api_key=_context.active_settings.active_respan_key.get_secret_value() if _context.active_settings.active_respan_key else None,
            )

        async def _probe_coarena_gw():
            if not _context.active_settings.coarena_configured:
                return _legacy.GatewayModelsOutcome(False, 0, "no_url", "Coarena AI needs COARENA_API_KEY.")
            return await _legacy.probe_gateway_models(
                _context.active_settings.active_coarena_base_url,
                api_key=_context.active_settings.active_coarena_key.get_secret_value() if _context.active_settings.active_coarena_key else None,
            )

        gw_results = await _legacy.asyncio.gather(
            _probe_xkiro_gw(), _probe_apmix_gw(), _probe_oxion_gw(), _probe_explabs_gw(), _probe_respan_gw(), _probe_coarena_gw(),
            return_exceptions=True,
        )
        xkiro_probe = gw_results[0] if isinstance(gw_results[0], _legacy.GatewayModelsOutcome) else _legacy.GatewayModelsOutcome(False, 0, "refused", str(gw_results[0]))
        apmix_probe = gw_results[1] if isinstance(gw_results[1], _legacy.GatewayModelsOutcome) else _legacy.GatewayModelsOutcome(False, 0, "refused", str(gw_results[1]))
        oxion_probe = gw_results[2] if isinstance(gw_results[2], _legacy.GatewayModelsOutcome) else _legacy.GatewayModelsOutcome(False, 0, "refused", str(gw_results[2]))
        explabs_probe = gw_results[3] if isinstance(gw_results[3], _legacy.GatewayModelsOutcome) else _legacy.GatewayModelsOutcome(False, 0, "refused", str(gw_results[3]))
        respan_probe = gw_results[4] if isinstance(gw_results[4], _legacy.GatewayModelsOutcome) else _legacy.GatewayModelsOutcome(False, 0, "refused", str(gw_results[4]))
        coarena_probe = gw_results[5] if isinstance(gw_results[5], _legacy.GatewayModelsOutcome) else _legacy.GatewayModelsOutcome(False, 0, "refused", str(gw_results[5]))

        xkiro_state = "unavailable"
        xkiro_message = "XKiro AI needs XKIRO_API_KEY and XKIRO_BASE_URL."
        if _context.active_settings.xkiro_configured:
            if xkiro_probe.serving:
                xkiro_state = "healthy"
                xkiro_message = f"XKiro AI is connected (1M daily free tokens, {xkiro_probe.model_count} models serving; default: {_context.active_settings.xkiro_model})."
            elif xkiro_probe.reason in ("http_401", "http_403", "refused", "no_url"):
                xkiro_state = "unavailable"
                xkiro_message = f"XKiro AI authentication failed: {xkiro_probe.detail}"
            else:
                xkiro_state = "degraded"
                xkiro_message = f"XKiro AI configured: {xkiro_probe.detail}"

        apmix_state = "unavailable"
        apmix_message = "APMIX.AI needs APMIX_AI_API_KEY and APMIX_AI_BASE_URL."
        if _context.active_settings.apmix_configured:
            if apmix_probe.serving:
                apmix_state = "healthy"
                apmix_message = f"APMIX.AI is connected ({apmix_probe.model_count} models serving; default: {_context.active_settings.apmix_model})."
            elif apmix_probe.reason in ("http_401", "http_403", "refused", "no_url"):
                apmix_state = "unavailable"
                apmix_message = f"APMIX.AI authentication failed: {apmix_probe.detail}"
            else:
                apmix_state = "degraded"
                apmix_message = f"APMIX.AI configured: {apmix_probe.detail}"

        # Bivia has a decision API, not /models or chat/completions.
        # Listing providers must not incur a paid decision call.
        articul8_state = "untested" if _context.active_settings.articul8_configured else "unavailable"
        articul8_message = "Bivia decision tool configured; not a chat model. Live decision verification is required." if _context.active_settings.articul8_configured else "Bivia needs an Articul8 API key."

        oxion_state = "unavailable"
        oxion_message = "Oxion AI needs OXION_AI_API_KEY and OXION_AI_BASE_URL."
        if _context.active_settings.oxion_configured:
            if oxion_probe.serving:
                oxion_state = "healthy"
                oxion_message = f"Oxion AI is connected ({oxion_probe.model_count} models serving; default: {_context.active_settings.oxion_model})."
            elif oxion_probe.reason in ("http_401", "http_403", "refused", "no_url"):
                oxion_state = "unavailable"
                oxion_message = f"Oxion AI authentication failed: {oxion_probe.detail}"
            else:
                oxion_state = "degraded"
                oxion_message = f"Oxion AI configured with {len(_context.active_settings.oxion_allowed_models)} models ({oxion_probe.detail})."

        explabs_state = "unavailable"
        explabs_message = "Experiential Labs needs EXPLABS_API_KEY."
        if _context.active_settings.explabs_configured:
            if explabs_probe.serving:
                explabs_state = "healthy"
                explabs_message = f"Experiential Labs is connected ({explabs_probe.model_count} models serving; default: {_context.active_settings.active_explabs_model})."
            elif explabs_probe.reason in ("http_401", "http_403", "refused", "no_url"):
                explabs_state = "unavailable"
                explabs_message = f"Experiential Labs authentication failed: {explabs_probe.detail}"
            else:
                explabs_state = "degraded"
                explabs_message = f"Experiential Labs configured: {explabs_probe.detail}"

        respan_state = "unavailable"
        respan_message = "Respan AI needs RESPAN_AI_API_KEY."
        if _context.active_settings.respan_configured:
            if respan_probe.serving:
                respan_state = "healthy"
                respan_message = f"Respan AI is connected ({respan_probe.model_count} models serving; default: {_context.active_settings.respan_model})."
            elif respan_probe.reason in ("http_401", "http_403", "refused", "no_url"):
                respan_state = "unavailable"
                respan_message = f"Respan AI authentication failed: {respan_probe.detail}"
            else:
                respan_state = "degraded"
                respan_message = f"Respan AI configured: {respan_probe.detail}"

        coarena_state = "unavailable"
        coarena_message = "Coarena AI needs COARENA_API_KEY."
        if _context.active_settings.coarena_configured:
            if coarena_probe.serving:
                coarena_state = "healthy"
                probe_measured.add("coarena")
                coarena_message = f"Coarena AI is connected ({coarena_probe.model_count} models serving; default: {_context.active_settings.coarena_model})."
            elif coarena_probe.reason in ("http_401", "http_403", "refused", "no_url"):
                coarena_state = "unavailable"
                coarena_message = f"Coarena AI authentication failed: {coarena_probe.detail}"
            else:
                coarena_state = "degraded"
                coarena_message = f"Coarena AI configured: {coarena_probe.detail}"

        # Gemini / real is measured healthy when credentials are configured
        if _context.active_settings.gemini_configured:
            probe_measured.add("gemini")
            probe_measured.add("real")

        statuses = [
            _legacy.ProviderStatus(
                id="mock",
                capabilities=["stt", "llm", "tts", "hi-IN", "offline"],
                state="healthy",
                userMessage="Deterministic local mock is ready.",
            ),
            _legacy.ProviderStatus(
                id="local",
                capabilities=[
                    "llm",
                    "zero-credit",
                    "offline",
                    "stt" if _context.active_settings.local_stt_configured else "stt-unconfigured",
                    "tts" if _context.active_settings.local_tts_configured else "tts-placeholder",
                ],
                state="healthy" if _context.active_settings.local_stt_configured else "degraded",
                userMessage=(
                    "Zero-credit local text brain, STT command and TTS command are ready."
                    if _context.active_settings.local_stt_configured and _context.active_settings.local_tts_configured
                    else "Zero-credit local text brain and fast placeholder voice are ready; "
                    "configure local STT/TTS commands for fully local microphone speech."
                ),
            ),
            _legacy.ProviderStatus(
                id="groq",
                capabilities=[
                    "llm",
                    f"default-model:{_context.active_settings.groq_model}",
                    f"model:{_context.active_settings.groq_model}",
                    "structured-turn-plan",
                    "text-stream",
                    "official",
                    "stt:azure-speech"
                    if _context.active_settings.azure_configured
                    else "stt-local-required",
                    "tts:azure-speech"
                    if _context.active_settings.azure_configured
                    else "tts-placeholder",
                ],
                state="healthy" if _context.active_settings.groq_configured else "unavailable",
                userMessage=(
                    "Backend Groq configuration is present; Microsoft Speech will handle voice."
                    if _context.active_settings.groq_configured and _context.active_settings.azure_configured
                    else "Backend Groq configuration is present; no live call has been made."
                    if _context.active_settings.groq_configured
                    else "Groq API key is not configured in the backend."
                ),
            ),
            _legacy.ProviderStatus(
                id="openai",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "official",
                    f"default-model:{_context.active_settings.active_openai_model}",
                    *[f"model:{model}" for model in _context.active_settings.openai_allowed_models],
                ],
                state="healthy" if _context.active_settings.openai_configured else "unavailable",
                userMessage=(
                    "Backend OpenAI configuration is present; no live call has been made. "
                    f"Key source: {_context.active_settings.active_openai_key_label}."
                    if _context.active_settings.openai_configured
                    else "OpenAI API key is not configured in the backend."
                ),
            ),
            _legacy.ProviderStatus(
                id="claude",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible" if _context.active_settings.active_claude_protocol == "openai-compatible" else "anthropic-messages",
                    "bearer-auth" if _context.active_settings.is_mwapi_claude_gateway else "sdk-auth",
                    f"protocol:{_context.active_settings.active_claude_protocol}",
                    f"default-model:{_context.active_settings.active_claude_model}",
                    *[f"model:{model}" for model in _context.active_settings.claude_allowed_models],
                ],
                state="healthy" if _context.active_settings.claude_configured else "unavailable",
                userMessage=(
                    f"Claude configuration is present using {_context.active_settings.active_claude_protocol}{' with Bearer authentication' if _context.active_settings.is_mwapi_claude_gateway else ''}; no live call has been made."
                    if _context.active_settings.claude_configured
                    else "Claude needs HINAA_CLAUDE_API_KEY (or ANTHROPIC_API_KEY)."
                ),
            ),
            _legacy.ProviderStatus(
                id="qwen",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    "bearer-auth",
                    f"default-model:{_context.active_settings.qwen_model}",
                    *[f"model:{model}" for model in _context.active_settings.qwen_allowed_models],
                ],
                state="healthy" if _context.active_settings.qwen_configured else "unavailable",
                userMessage=(
                    "QwenCloud configuration is present; no live call has been made."
                    if _context.active_settings.qwen_configured
                    else "Qwen needs HINAA_QWEN_API_KEY (or QWEN_API_KEY) in the backend .env.local file."
                ),
            ),
            _legacy.ProviderStatus(
                id="custom",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.active_custom_model}",
                    *[f"model:{model}" for model in _context.active_settings.custom_allowed_models],
                ],
                state="healthy" if _context.active_settings.custom_configured else "unavailable",
                userMessage=(
                    "Custom model gateway configuration is present; no live call has been made."
                    if _context.active_settings.custom_configured
                    else (
                        "Custom model gateway needs OPENAI_CODEX_API_KEY "
                        "and OPENAI_CODEX_BASE_URL."
                    )
                ),
            ),
            _legacy.ProviderStatus(
                id="agent-router",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.active_agent_router_model}",
                    *[f"model:{model}" for model in _context.active_settings.agent_router_allowed_models],
                ],
                state="healthy" if _context.active_settings.agent_router_configured else "unavailable",
                userMessage=(
                    "Agent router configuration is present; no live call has been made."
                    if _context.active_settings.agent_router_configured
                    else (
                        "Agent router needs AGENT_ROUTER_API_KEY and AGENT_ROUTER_BASE_URL."
                    )
                ),
            ),
            _legacy.ProviderStatus(
                id="cx-gateway",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.cx_gateway_model}",
                    *[f"model:{model}" for model in _context.active_settings.cx_allowed_models],
                ],
                state=cx_state,
                userMessage=cx_message,
            ),
            _legacy.ProviderStatus(
                id="codecraft",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.active_codecraft_model}",
                    *[f"model:{model}" for model in _context.active_settings.codecraft_allowed_models],
                ],
                state="healthy" if _context.active_settings.codecraft_configured else "unavailable",
                userMessage=(
                    f"CodeCraft AI is configured with default model {_context.active_settings.active_codecraft_model}."
                    if _context.active_settings.codecraft_configured
                    else "CodeCraft AI needs CODECRAFT_API_KEY and CODECRAFT_BASE_URL."
                ),
            ),
            _legacy.ProviderStatus(
                id="pgsgrove",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.pgsgrove_model}",
                    *[f"model:{model}" for model in _context.active_settings.pgsgrove_allowed_models],
                ],
                state="healthy" if _context.active_settings.pgsgrove_configured else "unavailable",
                userMessage=(
                    f"PGSGrove AI is configured with default model {_context.active_settings.pgsgrove_model}."
                    if _context.active_settings.pgsgrove_configured
                    else "PGSGrove AI needs PGSGROVE_API_KEY and PGSGROVE_BASE_URL."
                ),
            ),
            _legacy.ProviderStatus(
                id="xkiro",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.xkiro_model}",
                    *[f"model:{model}" for model in _context.active_settings.xkiro_allowed_models],
                ],
                state=xkiro_state,
                userMessage=xkiro_message,
            ),
            _legacy.ProviderStatus(
                id="apmix",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.apmix_model}",
                    *[f"model:{model}" for model in _context.active_settings.apmix_allowed_models],
                ],
                state=apmix_state,
                userMessage=apmix_message,
            ),
            _legacy.ProviderStatus(
                id="articul8",
                capabilities=["decision", "bounded-outcomes", "abstention", "tool:bivia_decide"],
                state=articul8_state,
                userMessage=articul8_message,
            ),
            _legacy.ProviderStatus(
                id="oxion",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.oxion_model}",
                    *[f"model:{model}" for model in _context.active_settings.oxion_allowed_models if model != "*"],
                ],
                state=oxion_state,
                userMessage=oxion_message,
            ),
            _legacy.ProviderStatus(
                id="seekai",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.seekai_model}",
                    *[f"model:{model}" for model in _context.active_settings.seekai_allowed_models],
                ],
                state="healthy" if _context.active_settings.seekai_configured else "unavailable",
                userMessage=(
                    f"SeekAI is configured with default model {_context.active_settings.seekai_model}."
                    if _context.active_settings.seekai_configured
                    else "SeekAI needs SEEKAI_API_KEY and SEEKAI_BASE_URL."
                ),
            ),
            _legacy.ProviderStatus(
                id="tokentable",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.tokentable_model}",
                    *[f"model:{model}" for model in _context.active_settings.tokentable_allowed_models],
                ],
                state="healthy" if _context.active_settings.tokentable_configured else "unavailable",
                userMessage=(
                    f"TokenTable is configured with default model {_context.active_settings.tokentable_model}."
                    if _context.active_settings.tokentable_configured
                    else "TokenTable needs TOKENTABLE_API_KEY and TOKENTABLE_BASE_URL."
                ),
            ),
            _legacy.ProviderStatus(
                id="cavoti",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.cavoti_model}",
                    *[f"model:{model}" for model in _context.active_settings.cavoti_allowed_models],
                ],
                state="healthy" if _context.active_settings.cavoti_configured else "unavailable",
                userMessage=(
                    f"Cavoti AI is configured with default model {_context.active_settings.cavoti_model}."
                    if _context.active_settings.cavoti_configured
                    else "Cavoti AI needs CAVOTI_AI_API_KEY and CAVOTI_AI_BASE_URL."
                ),
            ),
            _legacy.ProviderStatus(
                id="ollama",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "local",
                    "offline",
                    "zero-credit",
                    f"default-model:{_context.active_settings.active_ollama_model if _context.active_settings.active_ollama_model in ollama_models else (ollama_models[0] if ollama_models else _context.active_settings.active_ollama_model)}",
                    *[f"model:{model}" for model in (ollama_models or [_context.active_settings.active_ollama_model])],
                ],
                state=ollama_state,
                userMessage=ollama_message,
            ),
            _legacy.ProviderStatus(
                id="omniroute",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    "local",
                    "fallback-only",
                    f"default-model:{_context.active_settings.omniroute_model}",
                ],
                state=omni_state,
                userMessage=omni_message,
            ),
            _legacy.ProviderStatus(
                id="gemini-live",
                capabilities=[
                    "s2s",
                    "native-bidi-audio",
                    "pcm-24khz",
                    "barge-in-native",
                ],
                state="degraded" if _context.active_settings.gemini_configured else "unavailable",
                userMessage=(
                    "Gemini Live audio is configured; session reachability and latency are unverified. This is not chat-brain health."
                    if _context.active_settings.gemini_configured
                    else "GEMINI_API_KEY is not configured in backend."
                ),
            ),

            _legacy.ProviderStatus(
                id="youcom",
                capabilities=[
                    "web-search",
                    "web-news",
                    "cited-answer",
                    "contents-markdown",
                    "cited-research",
                    "finance-research-opt-in",
                ],
                state="healthy" if _context.active_settings.youcom_configured else "unavailable",
                userMessage=(
                    "You.com real-time search, cited answers, page extraction, and research are configured locally; HINAA asks for approval before each request."
                    if _context.active_settings.youcom_configured
                    else "You.com is not configured. Add YDC_API_KEY to apps/api/.env.local and restart HINAA."
                ),
            ),
            _legacy.ProviderStatus(
                id="azure-speech",
                capabilities=["stt", "tts", "hi-IN", "pcm-wav"],
                state="disabled",
                userMessage="Azure subscription is disabled. ElevenLabs and local providers are used.",
            ),
            _legacy.ProviderStatus(
                id="elevenlabs",
                capabilities=["tts", "stt", "scribe-v2", "multilingual", "mp3-streaming"],
                state="healthy" if _context.active_settings.elevenlabs_configured else "unavailable",
                userMessage=(
                    "ElevenLabs TTS and Scribe v2 STT configured server-side."
                    if _context.active_settings.elevenlabs_configured
                    else "ELEVENLABS_API_KEY is not configured in backend."
                ),
            ),
            _legacy.ProviderStatus(
                id="gemini",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    f"default-model:{_context.active_settings.gemini_model}",
                    *[f"model:{model}" for model in _context.active_settings.gemini_allowed_models],
                ],
                state="healthy" if _context.active_settings.gemini_configured else "unavailable",
                userMessage=(
                    "Backend configuration is present; no live call has been made."
                    if _context.active_settings.gemini_configured
                    else "Backend credentials are not configured."
                ),
            ),
            _legacy.ProviderStatus(
                id="deepgram",
                capabilities=["tts", "stt", "aura-2-odysseus-en", "flux-general-en"],
                state="healthy" if _context.active_settings.deepgram_configured else "unavailable",
                userMessage=(
                    "Deepgram TTS and STT configured server-side for Hiro."
                    if _context.active_settings.deepgram_configured
                    else "DEEPGRAM_API_KEY is not configured in backend."
                ),
            ),
            _legacy.ProviderStatus(
                id="fish-audio",
                capabilities=["tts", "multilingual", "nepali", "english", "language-auto-detect"],
                state="healthy" if _context.active_settings.fish_audio_configured else "unavailable",
                userMessage=(
                    "Fish Audio TTS configured; Nepali/English auto-switches by text script."
                    if _context.active_settings.fish_audio_configured
                    else "FISH_AUDIO_API_KEY is not configured in backend."
                ),
            ),
            _legacy.ProviderStatus(
                id="experiential",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.active_explabs_model}",
                    *[f"model:{model}" for model in _context.active_settings.explabs_allowed_models],
                ],
                state=explabs_state,
                userMessage=explabs_message,
            ),
            _legacy.ProviderStatus(
                id="gmi",
                capabilities=["llm", "text-stream", "openai-compatible",
                              f"default-model:{_context.active_settings.gmi_model}", f"model:{_context.active_settings.gmi_model}"],
                state="untested" if _context.active_settings.gmi_configured else "unavailable",
                userMessage="GMI Cloud needs a verified chat response." if _context.active_settings.gmi_configured else "GMI Cloud needs GMI_API_KEY.",
            ),
            _legacy.ProviderStatus(
                id="respan",
                capabilities=[
                    "llm",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.respan_model}",
                    *[f"model:{model}" for model in _context.active_settings.respan_allowed_models],
                ],
                state=respan_state,
                userMessage=respan_message,
            ),
            _legacy.ProviderStatus(
                id="coarena",
                capabilities=[
                    "llm",
                    "fast-brain",
                    "structured-turn-plan",
                    "text-stream",
                    "openai-compatible",
                    f"default-model:{_context.active_settings.coarena_model}",
                    *[f"model:{model}" for model in _context.active_settings.coarena_allowed_models],
                ],
                state=coarena_state,
                userMessage=coarena_message,
            ),
            _legacy.ProviderStatus(
                id="tinyfish",
                capabilities=["search", "fetch"],
                state="healthy" if _context.active_settings.tinyfish_api_key else "unavailable",
                userMessage=(
                    "TinyFish search/fetch tools registered server-side."
                    if _context.active_settings.tinyfish_api_key
                    else "TINYFISH_API_KEY is not configured; paste it into apps/api/.env.local."
                ),
            ),
        ]

        # Configuration proves a credential exists, not that it is accepted. The
        # ledger holds the outcomes of calls that actually ran, so a badge can
        # never be greener than the last turn that went to that brain — and a
        # brain nobody has watched answer is untested, not healthy. Rows outside
        # this set are excluded on purpose: `gemini-live` speaks through the
        # Gemini credential, so no brain ever reports to it and "untested" would
        # be a permanent false alarm rather than an honest gap.
        for status in statuses:
            if status.id not in _legacy._BRAIN_PROVIDER_IDS:
                continue
            from hinaa_api.circuit_breaker import peek_circuit_breaker, CircuitBreakerState
            measured = _legacy.newest_verdict(
                _legacy.aliases_for(status.id),
                fingerprints=_legacy.fingerprints_for(_context.active_settings, status.id),
            )
            breaker = peek_circuit_breaker(status.id)
            if measured is not None:
                status.state = measured.state
                status.userMessage = measured.message
            elif breaker is not None and breaker.cooldown_remaining() > 0:
                status.state = "unavailable" if breaker.state == CircuitBreakerState.AUTH_ERROR else "degraded"
                status.userMessage = (
                    f"{status.id} is temporarily cooling down after a recent error ({breaker.cooldown_remaining():.0f}s remaining)."
                )
            elif status.state == "healthy" and status.id not in probe_measured:
                status.state = "untested"
                if "no live call" not in status.userMessage.lower():
                    status.userMessage = (
                        f"{status.userMessage} No live chat response has been verified for the current configuration."
                    )

        return statuses
