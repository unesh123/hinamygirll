"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_capabilities(_context):
    @_context.app.get("/v1/capabilities")
    @_context.app.get("/api/v1/capabilities")
    @_context.app.get("/api/capabilities")
    @_context.app.get("/capabilities")
    async def get_capabilities() -> dict[str, _legacy.Any]:
        """Expose runtime environment, configured providers, real models, and modes.
        Derives from active server settings; never exposes raw credentials."""
        from hinaa_api.prompts.companions import OWNER_NAME

        has_claude = bool(getattr(_context.active_settings, "claude_configured", False))
        has_gemini = bool(getattr(_context.active_settings, "gemini_configured", False))
        has_openai = bool(getattr(_context.active_settings, "openai_configured", False))
        has_deepseek = bool(
            _legacy.os.environ.get("DEEPSEEK_PKAY_API_KEY")
            or _legacy.os.environ.get("DEEPSEEK_API_KEY")
        )
        has_elevenlabs = bool(getattr(_context.active_settings, "elevenlabs_configured", False))
        has_azure = bool(getattr(_context.active_settings, "azure_configured", False))
        has_ydc = bool(
            (getattr(_context.active_settings, "youcom_api_key", None) and _context.active_settings.youcom_api_key.get_secret_value())
            or _legacy.os.environ.get("YDC_API_KEY")
        )
        has_search = bool(
            has_ydc
            or _legacy.os.environ.get("EXA_API_KEY")
            or _legacy.os.environ.get("EXA_AI_API_KEY")
            or _legacy.os.environ.get("FIRECRAL_API_KEY")
        )

        # OmniRoute is a local fallback gateway, so "configured" here is a
        # measurement, not an environment lookup: a stopped container keeps its
        # env vars, and a green badge for it would be the exact theatre this
        # endpoint used to sell. Listing models costs no tokens and no quota.
        omniroute_declared = bool(getattr(_context.active_settings, "omniroute_configured", False))
        omniroute_serving = 0
        if omniroute_declared:
            omniroute_probe = await _legacy.probe_gateway_models(
                _context.active_settings.active_omniroute_base_url,
                api_key=_context.active_settings.active_omniroute_key,
            )
            omniroute_serving = omniroute_probe.model_count
        omniroute_live = omniroute_serving > 0

        providers = [
            {
                "id": "claude",
                "name": "Anthropic Claude",
                "configured": has_claude,
                "defaultModel": _context.active_settings.active_claude_model,
                "allowedModels": list(_context.active_settings.claude_allowed_models),
                "protocol": _context.active_settings.active_claude_protocol,
            },
            {
                "id": "gemini",
                "name": "Google Gemini",
                "configured": has_gemini,
                "defaultModel": _context.active_settings.gemini_model,
                "allowedModels": list(_context.active_settings.gemini_allowed_models),
                "protocol": "native-sdk",
            },
            {
                "id": "deepseek",
                "name": "DeepSeek AI",
                "configured": has_deepseek,
                "defaultModel": "deepseek-chat",
                "allowedModels": ["deepseek-chat", "deepseek-reasoner"],
                "protocol": "openai-compatible",
            },
            {
                "id": "openai",
                "name": "OpenAI / Codex",
                "configured": has_openai,
                "defaultModel": _context.active_settings.active_openai_model,
                "allowedModels": list(_context.active_settings.openai_allowed_models),
                "protocol": "openai-sdk",
            },
            {
                "id": "you",
                "name": "You.com Research",
                "configured": has_ydc,
                "defaultModel": "ydc-search",
                "allowedModels": ["ydc-search"],
                "protocol": "web-search-api",
            },
            # These providers report healthy in /v1/providers on this deployment
            # (agent-router, codecraft, custom, ollama, gemini-live). Omitting
            # them is what made users correctly report "no brains show live".
            {
                "id": "agent-router",
                "name": "Agent Router",
                "configured": bool(getattr(_context.active_settings, "agent_router_configured", False)),
                "defaultModel": _context.active_settings.active_agent_router_model,
                "allowedModels": list(_context.active_settings.agent_router_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "cx-gateway",
                "name": "CX Gateway",
                "configured": bool(getattr(_context.active_settings, "cx_gateway_configured", False)),
                "defaultModel": _context.active_settings.cx_gateway_model,
                "allowedModels": list(_context.active_settings.cx_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "codecraft",
                "name": "CodeCraft AI",
                "configured": bool(getattr(_context.active_settings, "codecraft_configured", False)),
                "defaultModel": _context.active_settings.active_codecraft_model,
                "allowedModels": list(_context.active_settings.codecraft_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "custom",
                "name": "Custom Model Gateway",
                "configured": bool(getattr(_context.active_settings, "custom_configured", False)),
                "defaultModel": _context.active_settings.active_custom_model,
                "allowedModels": list(_context.active_settings.custom_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "qwen",
                "name": "Qwen (DashScope)",
                "configured": bool(getattr(_context.active_settings, "qwen_configured", False)),
                "defaultModel": _context.active_settings.qwen_model,
                "allowedModels": list(_context.active_settings.qwen_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "groq",
                "name": "Groq",
                "configured": bool(getattr(_context.active_settings, "groq_configured", False)),
                "defaultModel": _context.active_settings.groq_model,
                "allowedModels": [_context.active_settings.groq_model],
                "protocol": "groq-sdk",
            },
            {
                "id": "pgsgrove",
                "name": "PGSGrove AI",
                "configured": bool(getattr(_context.active_settings, "pgsgrove_configured", False)),
                "defaultModel": _context.active_settings.active_pgsgrove_model,
                "allowedModels": list(_context.active_settings.pgsgrove_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "seekai",
                "name": "SeekAI Gateway",
                "configured": bool(getattr(_context.active_settings, "seekai_configured", False)),
                "defaultModel": _context.active_settings.active_seekai_model,
                "allowedModels": list(_context.active_settings.seekai_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "tokentable",
                "name": "TokenTable Asia",
                "configured": bool(getattr(_context.active_settings, "tokentable_configured", False)),
                "defaultModel": _context.active_settings.active_tokentable_model,
                "allowedModels": list(_context.active_settings.tokentable_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "xkiro",
                "name": "XKiro AI",
                "configured": bool(getattr(_context.active_settings, "xkiro_configured", False)),
                "defaultModel": _context.active_settings.active_xkiro_model,
                "allowedModels": list(_context.active_settings.xkiro_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "cavoti",
                "name": "Cavoti AI",
                "configured": bool(getattr(_context.active_settings, "cavoti_configured", False)),
                "defaultModel": _context.active_settings.active_cavoti_model,
                "allowedModels": list(_context.active_settings.cavoti_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "apmix",
                "name": "APMIX.AI",
                "configured": bool(getattr(_context.active_settings, "apmix_configured", False)),
                "defaultModel": _context.active_settings.active_apmix_model,
                "allowedModels": list(_context.active_settings.apmix_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "oxion",
                "name": "Oxion AI",
                "configured": bool(getattr(_context.active_settings, "oxion_configured", False)),
                "defaultModel": _context.active_settings.active_oxion_model,
                "allowedModels": list(_context.active_settings.oxion_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "gmi",
                "name": "GMI Cloud",
                "configured": _context.active_settings.gmi_configured,
                "defaultModel": _context.active_settings.gmi_model,
                "allowedModels": [_context.active_settings.gmi_model],
                "protocol": "openai-compatible",
            },
            {
                "id": "respan",
                "name": "Respan AI Gateway",
                "configured": bool(getattr(_context.active_settings, "respan_configured", False)),
                "defaultModel": _context.active_settings.active_respan_model,
                "allowedModels": list(_context.active_settings.respan_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "coarena",
                "name": "Coarena AI",
                "configured": bool(getattr(_context.active_settings, "coarena_configured", False)),
                "defaultModel": _context.active_settings.active_coarena_model,
                "allowedModels": list(_context.active_settings.coarena_allowed_models),
                "protocol": "openai-compatible",
            },
            {
                "id": "articul8",
                "name": "Articul8 Bivia decisions",
                "configured": _context.active_settings.articul8_configured,
                "defaultModel": "",
                "allowedModels": [],
                "protocol": "bivia-decisions",
                "role": "decision",
                "health": "untested" if _context.active_settings.articul8_configured else "unavailable",
                "healthMessage": "Decision tool, not a text-generating chat model.",
            },
            {
                "id": "experiential",
                "name": "Experiential Labs",
                "configured": _context.active_settings.explabs_configured,
                "defaultModel": _context.active_settings.active_explabs_model,
                "allowedModels": list(_context.active_settings.explabs_allowed_models),
                "protocol": "openai-compatible",
            },
            # Local fallback gateway, measured rather than assumed. `declared`
            # says the operator opted in; `configured` says the container is
            # answering right now, which is the only combination the ladder
            # will actually route a turn to.
            {
                "id": "omniroute",
                "name": "OmniRoute local fallback",
                "configured": omniroute_live,
                "declared": omniroute_declared,
                "role": "fallback",
                "endpoint": _context.active_settings.active_omniroute_base_url or None,
                "defaultModel": _context.active_settings.omniroute_model,
                "allowedModels": [_context.active_settings.omniroute_model] if omniroute_live else [],
                "servingModels": omniroute_serving,
                "protocol": "openai-compatible",
            },
            {
                "id": "ollama",
                "name": "Ollama (Local Uncensored)",
                "configured": bool(_context.active_settings.ollama_configured),
                "defaultModel": _context.active_settings.active_ollama_model,
                "allowedModels": [
                    "dolphin-mistral:7b",
                    "llama2-uncensored:7b",
                    "SparkLLM/Spark-X2.5-1.7B:latest",
                ] if _context.active_settings.ollama_allowed_models == ["*"] else list(_context.active_settings.ollama_allowed_models),
                "protocol": "openai-compatible",
            },
        ]

        # `configured` answers "does the backend hold a credential?". The chip has
        # to answer "will this brain answer me?", and only a real call knows that.
        for provider in providers:
            row_id = str(provider.get("id") or "")
            if row_id not in _legacy._BRAIN_PROVIDER_IDS:
                continue
            verdict = _legacy.newest_verdict(
                _legacy.aliases_for(row_id),
                fingerprints=_legacy.fingerprints_for(_context.active_settings, row_id),
            )
            provider_name = str(provider.get("name") or row_id)
            if verdict:
                provider["health"] = verdict.state
                provider["healthMessage"] = verdict.message
            elif provider.get("configured"):
                provider["health"] = "untested"
                provider["healthMessage"] = (
                    f"{provider_name} is configured; no live call has been measured yet."
                )
            else:
                provider["health"] = "unavailable"
                provider["healthMessage"] = (
                    f"{provider_name} is not configured; add its key in apps/api/.env.local."
                )

        models = []
        # Derive the advertised model list from the SAME provider records above.
        # A hardcoded list drifts from the real allow-lists (it advertised model
        # ids the router would reject), so the selector must only ever show what
        # the runtime can actually resolve.
        _tier_by_hint = (
            ("opus", "frontier"),
            ("sonnet", "frontier"),
            ("pro", "frontier"),
            ("max", "frontier"),
            ("sol", "frontier"),
            ("astra", "frontier"),
            ("haiku", "fast"),
            ("flash", "fast"),
            ("mini", "fast"),
            ("lite", "fast"),
            ("nano", "fast"),
        )

        def _tier_for(model_id: str) -> str:
            lowered = model_id.lower()
            for hint, tier in _tier_by_hint:
                if hint in lowered:
                    return tier
            return "standard"

        for provider in providers:
            provider_id = provider["id"]
            if provider_id in {"you", "omniroute", "articul8"}:
                continue  # research lane and last-resort gateway, not pickable brains
            if not provider.get("configured"):
                # An unconfigured brain cannot answer; listing it would be the
                # same "fake model list" defect the audit flagged.
                continue
            for model_id in provider.get("allowedModels") or []:
                if model_id == "*":
                    continue
                models.append(
                    {
                        "id": model_id,
                        "name": model_id,
                        "provider": provider_id,
                        "tier": _tier_for(model_id),
                        "configured": bool(provider.get("configured")),
                        "description": f"{provider['name']} · {model_id}",
                    }
                )

        from hinaa_api.memory.health import memory_runtime
        from hinaa_api.tool_audit import catalog
        return {
            "toolAudit": catalog(_context.active_settings),
            "memoryRuntime": memory_runtime(_context.active_settings, _context.memory_service),
            "runtime": {
                "version": "1.0.0",
                "environment": _context.active_settings.environment or "production",
                "backendConnected": True,
                "activeMode": _context.active_settings.provider_mode,
                "persistenceEnabled": _context.active_settings.persistence_enabled,
                "authMode": _context.active_settings.auth_mode,
                "ownerName": OWNER_NAME,
                # dev mode maps every anonymous caller to dev_auth_subject, so
                # tenant scoping is correct but there is no tenant to check.
                "privateDataOpen": _context.active_settings.auth_mode == "dev",
            },
            "modes": {
                "auto": True,
                "fast": True,
                "deep": True,
                "max": True,
                "goal": bool(_context.active_settings.agent_runtime_enabled),
            },
            "providers": providers,
            "models": models,
            "features": {
                "webSearch": has_search,
                "artifacts": bool(_context.active_settings.persistence_enabled),
                "goals": bool(_context.active_settings.agent_runtime_enabled),
                "agentRuntime": bool(_context.active_settings.agent_runtime_enabled),
                "memory": bool(_context.active_settings.persistence_enabled),
                "speech": has_elevenlabs or has_azure,
                "knowledgeBase": bool(_context.active_settings.persistence_enabled),
                "htmlAnime": True,
                "artemisMobile": True,
            },
            # The UI used to print a green "Repository Connected & Synced" badge
            # unconditionally. `configured` is the only sync fact anyone can
            # actually measure, and `served` is deliberately false because no
            # route calls into repository/github_flow.py today.
            "integrations": {
                "github": {
                    "configured": bool(
                        _context.active_settings.github_token
                        and _context.active_settings.github_token.get_secret_value()
                    ),
                    "defaultRepo": _context.active_settings.github_default_repo,
                    "served": False,
                },
            },
        }
