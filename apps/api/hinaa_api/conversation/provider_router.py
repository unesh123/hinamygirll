"""Moved definitions; public import paths are preserved by hinaa_api.services."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.services")

class ProviderRouter:
    def __init__(self, settings: _legacy.Settings) -> None:
        self.settings = settings
        self.mock_stt = _legacy.MockSTTProvider()
        self.mock_llm = _legacy.MockLLMProvider()
        self.mock_tts = _legacy.MockTTSProvider()
        self.local_stt = _legacy.make_local_stt(settings)
        self.local_llm = _legacy.LocalLLMProvider()
        self.local_tts = _legacy.make_local_tts(settings)
        self._deepgram_tts_provider: _legacy.DeepgramTTSProvider | None = None

    def _require_real(self) -> None:
        if missing := self.settings.missing_real_configuration():
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                f"Real mode is not configured. Missing backend variables: {', '.join(missing)}.",
                503,
                user_action_required=True,
            )

    def _require_openai_brain(self) -> None:
        if self.settings.active_openai_key is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "OpenAI brain is not configured. Missing backend variable: OPENAI_API_KEY.",
                503,
                user_action_required=True,
            )

    def _require_custom_brain(self) -> None:
        if self.settings.active_custom_key is None or self.settings.active_custom_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "Custom model gateway is not configured. Missing backend variables: "
                "OPENAI_CODEX_API_KEY and OPENAI_CODEX_BASE_URL.",
                503,
                user_action_required=True,
            )

    def _require_claude_brain(self) -> None:
        if self.settings.active_claude_key is None or self.settings.active_claude_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "Claude is not configured. Add HINAA_CLAUDE_API_KEY (or ANTHROPIC_API_KEY) to apps/api/.env.local. "
                "Configure HINAA_CLAUDE_BASE_URL only when you intentionally use a compatible gateway.",
                503,
                user_action_required=True,
            )

    def _require_qwen_brain(self) -> None:
        if self.settings.active_qwen_key is None or self.settings.active_qwen_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "Qwen is not configured. Add HINAA_QWEN_API_KEY (or QWEN_API_KEY) to apps/api/.env.local and restart the backend.",
                503,
                user_action_required=True,
            )

    def _require_agent_router_brain(self) -> None:
        if self.settings.active_agent_router_key is None or self.settings.active_agent_router_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "Agent Router is not configured. Missing backend variables: "
                "AGENT_ROUTER_API_KEY and AGENT_ROUTER_BASE_URL.",
                503,
                user_action_required=True,
            )

    def _require_codecraft_brain(self) -> None:
        if self.settings.active_codecraft_key is None or self.settings.active_codecraft_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "CodeCraft is not configured. Add CODECRAFT_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_pgsgrove_brain(self) -> None:
        if self.settings.active_pgsgrove_key is None or self.settings.active_pgsgrove_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "PGSGrove is not configured. Add PGSGROVE_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_seekai_brain(self) -> None:
        if self.settings.active_seekai_key is None or self.settings.active_seekai_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "SeekAI is not configured. Add SEEKAI_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_tokentable_brain(self) -> None:
        if self.settings.active_tokentable_key is None or self.settings.active_tokentable_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "TokenTable is not configured. Add TOKENTABLE_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_xkiro_brain(self) -> None:
        if self.settings.active_xkiro_key is None or self.settings.active_xkiro_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "XKiro is not configured. Add XKIRO_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_cavoti_brain(self) -> None:
        if self.settings.active_cavoti_key is None or self.settings.active_cavoti_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "Cavoti is not configured. Add CAVOTI_AI_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_apmix_brain(self) -> None:
        if self.settings.active_apmix_key is None or self.settings.active_apmix_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "APMIX is not configured. Add APMIX_AI_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_oxion_brain(self) -> None:
        if self.settings.active_oxion_key is None or self.settings.active_oxion_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "Oxion AI is not configured. Add OXION_AI_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_respan_brain(self) -> None:
        if self.settings.active_respan_key is None or self.settings.active_respan_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "Respan AI is not configured. Add PLATFORM_RESPAN_AI_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_coarena_brain(self) -> None:
        if self.settings.active_coarena_key is None or self.settings.active_coarena_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "Coarena is not configured. Add COARENA_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_articul8_brain(self) -> None:
        if self.settings.active_articul8_key is None or self.settings.active_articul8_base_url is None:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "Articul8 Bivia (Ben) is not configured. Add APP_AARTICUL8_AI_API_KEY to apps/api/.env.local.",
                503,
                user_action_required=True,
            )

    def _require_experiential_brain(self) -> None:
        if self.settings.active_explabs_key is None:
            raise _legacy.HinaaError(
                "EXPLABS_API_KEY_MISSING",
                "EXPLABS_API_KEY is not set. Please create one under Settings -> API Keys and export it.",
                503,
                user_action_required=True,
            )

    def stt(self, mode: str) -> _legacy.STTProvider:
        return self.stt_candidates(mode, "en-US")[0]

    def stt_candidates(self, mode: str, language: str) -> list[_legacy.STTProvider]:
        """Speech-to-text options for this turn, primary provider first.

        Deepgram Nova-2 is the primary speech recognition provider: funded ($200 balance),
        supports dynamic language detection and multilingual transcription (Hindi, English, Nepali,
        Hinglish), and returns transcripts in ~300ms.
        """
        if mode == "mock":
            return [self.mock_stt]
        if mode == "local":
            return [self.local_stt]

        deepgram: _legacy.STTProvider | None = None
        if self.settings.deepgram_configured:
            assert self.settings.deepgram_api_key
            deepgram = _legacy.DeepgramSTTProvider(
                api_key=self.settings.deepgram_api_key.get_secret_value(),
                base_url=self.settings.deepgram_base_url,
                model=self.settings.deepgram_stt_model,
            )

        elevenlabs: _legacy.STTProvider | None = None
        if self.settings.elevenlabs_configured:
            assert self.settings.elevenlabs_api_key
            config = _legacy.ElevenLabsConfig(
                api_key=self.settings.elevenlabs_api_key.get_secret_value(),
                base_url=self.settings.elevenlabs_base_url,
                voice_id=self.settings.elevenlabs_voice_id,
                model_id=self.settings.elevenlabs_stt_model_id,
            )
            elevenlabs = _legacy.ElevenLabsSTTProvider(config)

        ordered = [deepgram, elevenlabs]
        return [provider for provider in ordered if provider is not None] or [self.local_stt]

    def llm(
        self,
        mode: str,
        brain_model: str | None = None,
    ) -> _legacy.LLMProvider:
        # Route any LLM calls for "claude-opus-5.5" through the Experiential gateway
        # (https://api.experientiallabs.ai/v1) using EXPLABS_API_KEY via OpenAI Chat Completions
        if mode == "experiential" or (
            mode not in {"mock", "local", "oxion", "cavoti", "tokentable"}
            and brain_model
            # "claude-opus-5-5" is Anthropic's own ID; only mode "claude" must not divert it.
            and brain_model.strip() in ({"claude-opus-5.5"} if mode == "claude" else {"claude-opus-5.5", "claude-opus-5-5"})
        ):
            self._require_experiential_brain()
            active_explabs_key = self.settings.active_explabs_key
            assert active_explabs_key
            try:
                requested = "claude-opus-5.5" if brain_model and brain_model.strip() == "claude-opus-5-5" else brain_model
                model = self.settings.resolve_explabs_model(requested)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "EXPLABS_MODEL_NOT_ALLOWED", str(error), 422,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(
                active_explabs_key.get_secret_value(),
                model,
                base_url=self.settings.active_explabs_base_url,
                provider_id="experiential",
            )

        if mode == "mock":
            if self.settings.environment == "production":
                raise _legacy.HinaaError("MOCK_PROVIDER_DISABLED", "A real brain must be configured in production.", 503, user_action_required=True)
            return self.mock_llm
        if mode == "local":
            return self.local_llm
        if mode == "groq":
            if not self.settings.groq_configured:
                raise _legacy.HinaaError(
                    "PROVIDER_CONFIGURATION_MISSING",
                    "Groq mode is not configured. Missing backend variable: GROQ_API_KEY.",
                    503,
                    user_action_required=True,
                )
            assert self.settings.groq_api_key
            return _legacy.GroqLLMProvider(
                self.settings.groq_api_key.get_secret_value(), brain_model or self.settings.groq_model
            )
        if mode == "gmi":
            if not self.settings.gmi_api_key:
                raise _legacy.HinaaError('PROVIDER_CONFIGURATION_MISSING', 'GMI Cloud needs GMI_API_KEY.', 503, False, True)
            return _legacy.OpenAILLMProvider(self.settings.gmi_api_key.get_secret_value(), brain_model or self.settings.gmi_model,
                                     base_url=self.settings.active_gmi_base_url, provider_id='gmi')

        if mode == "openai":
            self._require_openai_brain()
            active_openai_key = self.settings.active_openai_key
            assert active_openai_key
            try:
                model = self.settings.resolve_openai_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "OPENAI_MODEL_NOT_ALLOWED",
                    str(error),
                    422,
                    retryable=False,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(active_openai_key.get_secret_value(), model)
        if mode == "custom":
            self._require_custom_brain()
            active_custom_key = self.settings.active_custom_key
            active_custom_base_url = self.settings.active_custom_base_url
            assert active_custom_key and active_custom_base_url
            try:
                model = self.settings.resolve_custom_model(brain_model)
            except ValueError:
                # A stale saved model (e.g. removed from the gateway plan) must
                # not kill the whole voice turn — fall back to the default.
                _legacy.logger.warning(
                    "custom gateway model %r not allowed; falling back to default %r",
                    brain_model,
                    self.settings.active_custom_model,
                )
                model = self.settings.active_custom_model
            return _legacy.OpenAILLMProvider(
                active_custom_key.get_secret_value(),
                model,
                base_url=active_custom_base_url,
                provider_id="custom",
            )
        if mode == "claude":
            self._require_claude_brain()
            active_claude_key = self.settings.active_claude_key
            active_claude_base_url = self.settings.active_claude_base_url
            assert active_claude_key and active_claude_base_url
            try:
                model = self.settings.resolve_claude_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "CLAUDE_MODEL_NOT_ALLOWED",
                    str(error),
                    422,
                    retryable=False,
                    user_action_required=True,
                ) from error
            if model == "claude-opus-5.5":
                self._require_experiential_brain()
                active_explabs_key = self.settings.active_explabs_key
                assert active_explabs_key
                return _legacy.OpenAILLMProvider(
                    active_explabs_key.get_secret_value(),
                    "claude-opus-5.5",
                    base_url=self.settings.active_explabs_base_url,
                    provider_id="experiential",
                )
            if self.settings.active_claude_protocol == "openai-compatible":
                return _legacy.OpenAILLMProvider(
                    active_claude_key.get_secret_value(),
                    model,
                    base_url=active_claude_base_url,
                    provider_id="claude",
                )
            return _legacy.ClaudeLLMProvider(
                api_key=active_claude_key.get_secret_value(),
                model=model,
                base_url=active_claude_base_url,
                auto_route=not (brain_model or "").strip(),
                settings=self.settings,
            )
        if mode == "qwen":
            self._require_qwen_brain()
            active_qwen_key = self.settings.active_qwen_key
            active_qwen_base_url = self.settings.active_qwen_base_url
            assert active_qwen_key and active_qwen_base_url
            try:
                model = self.settings.resolve_qwen_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "QWEN_MODEL_NOT_ALLOWED",
                    str(error),
                    422,
                    retryable=False,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(
                active_qwen_key.get_secret_value(),
                model,
                base_url=active_qwen_base_url,
                provider_id="qwen",
            )
        if mode == "agent-router":
            self._require_agent_router_brain()
            active_agent_router_key = self.settings.active_agent_router_key
            active_agent_router_base_url = self.settings.active_agent_router_base_url
            assert active_agent_router_key and active_agent_router_base_url
            try:
                model = self.settings.resolve_agent_router_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "AGENT_ROUTER_MODEL_NOT_ALLOWED",
                    str(error),
                    422,
                    retryable=False,
                    user_action_required=True,
                ) from error
            return _legacy.AgentRouterOpenAIProvider(
                api_key=active_agent_router_key.get_secret_value(),
                model=model,
                base_url=active_agent_router_base_url,
            )
        if mode == "cx-gateway":
            if not self.settings.cx_gateway_configured:
                raise _legacy.HinaaError(
                    "PROVIDER_CONFIGURATION_MISSING",
                    "CX Gateway needs CX_GATEWAY_API_KEY and CX_GATEWAY_BASE_URL.",
                    503,
                    user_action_required=True,
                )
            active_cx_key = self.settings.active_cx_key
            active_cx_base_url = self.settings.active_cx_base_url
            assert active_cx_key and active_cx_base_url
            try:
                model = self.settings.resolve_cx_model(brain_model)
            except ValueError:
                model = self.settings.cx_gateway_model
            return _legacy.OpenAILLMProvider(
                active_cx_key.get_secret_value(),
                model,
                base_url=active_cx_base_url,
                provider_id="cx-gateway",
            )
        if mode == "codecraft":
            self._require_codecraft_brain()
            active_codecraft_key = self.settings.active_codecraft_key
            active_codecraft_base_url = self.settings.active_codecraft_base_url
            assert active_codecraft_key and active_codecraft_base_url
            try:
                model = self.settings.resolve_codecraft_model(brain_model)
            except ValueError:
                model = self.settings.active_codecraft_model
            return _legacy.OpenAILLMProvider(
                active_codecraft_key.get_secret_value(),
                model,
                base_url=active_codecraft_base_url,
                provider_id="codecraft",
            )
        if mode == "ollama":
            base_url = self.settings.active_ollama_base_url or "http://localhost:11434/v1"
            model = self.settings.resolve_ollama_model(brain_model)
            return _legacy.OpenAILLMProvider(
                key="ollama",
                model=model,
                base_url=base_url,
                provider_id="ollama",
            )
        if mode == "omniroute":
            if not self.settings.omniroute_configured:
                raise _legacy.HinaaError(
                    "PROVIDER_CONFIGURATION_MISSING",
                    "OmniRoute is not enabled. Set HINAA_OMNIROUTE_ENABLED=true and start the "
                    f"local gateway on {self.settings.omniroute_base_url}.",
                    503,
                    user_action_required=True,
                )
            # The gateway stores its own upstream keys and needs no bearer token
            # for loopback access, so an empty key is the expected local case.
            return _legacy.OpenAILLMProvider(
                key=self.settings.active_omniroute_key,
                model=brain_model or self.settings.omniroute_model,
                base_url=self.settings.active_omniroute_base_url,
                provider_id="omniroute",
            )
        if mode == "pgsgrove":
            self._require_pgsgrove_brain()
            active_pgsgrove_key = self.settings.active_pgsgrove_key
            active_pgsgrove_base_url = self.settings.active_pgsgrove_base_url
            assert active_pgsgrove_key and active_pgsgrove_base_url
            try:
                model = self.settings.resolve_pgsgrove_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "PROVIDER_MODEL_NOT_ALLOWED", str(error), 422,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(
                active_pgsgrove_key.get_secret_value(),
                model,
                base_url=active_pgsgrove_base_url,
                provider_id="pgsgrove",
            )
        if mode == "seekai":
            self._require_seekai_brain()
            active_seekai_key = self.settings.active_seekai_key
            active_seekai_base_url = self.settings.active_seekai_base_url
            assert active_seekai_key and active_seekai_base_url
            try:
                model = self.settings.resolve_seekai_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "PROVIDER_MODEL_NOT_ALLOWED", str(error), 422,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(
                active_seekai_key.get_secret_value(),
                model,
                base_url=active_seekai_base_url,
                provider_id="seekai",
            )
        if mode == "tokentable":
            self._require_tokentable_brain()
            active_tokentable_key = self.settings.active_tokentable_key
            active_tokentable_base_url = self.settings.active_tokentable_base_url
            assert active_tokentable_key and active_tokentable_base_url
            try:
                model = self.settings.resolve_tokentable_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "PROVIDER_MODEL_NOT_ALLOWED", str(error), 422,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(
                active_tokentable_key.get_secret_value(),
                model,
                base_url=active_tokentable_base_url,
                provider_id="tokentable",
            )
        if mode == "xkiro":
            self._require_xkiro_brain()
            active_xkiro_keys = self.settings.active_xkiro_keys
            active_xkiro_base_url = self.settings.active_xkiro_base_url
            assert active_xkiro_keys and active_xkiro_base_url
            try:
                model = self.settings.resolve_xkiro_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "PROVIDER_MODEL_NOT_ALLOWED", str(error), 422,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(
                active_xkiro_keys,
                model,
                base_url=active_xkiro_base_url,
                provider_id="xkiro",
            )
        if mode == "cavoti":
            self._require_cavoti_brain()
            active_cavoti_key = self.settings.active_cavoti_key
            active_cavoti_base_url = self.settings.active_cavoti_base_url
            assert active_cavoti_key and active_cavoti_base_url
            try:
                model = self.settings.resolve_cavoti_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "PROVIDER_MODEL_NOT_ALLOWED", str(error), 422,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(
                active_cavoti_key.get_secret_value(),
                model,
                base_url=active_cavoti_base_url,
                provider_id="cavoti",
            )
        if mode == "apmix":
            self._require_apmix_brain()
            active_apmix_key = self.settings.active_apmix_key
            active_apmix_base_url = self.settings.active_apmix_base_url
            assert active_apmix_key and active_apmix_base_url
            try:
                model = self.settings.resolve_apmix_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "PROVIDER_MODEL_NOT_ALLOWED", str(error), 422,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(
                active_apmix_key.get_secret_value(),
                model,
                base_url=active_apmix_base_url,
                provider_id="apmix",
            )
        if mode == "oxion":
            self._require_oxion_brain()
            active_oxion_key = self.settings.active_oxion_key
            active_oxion_base_url = self.settings.active_oxion_base_url
            assert active_oxion_key and active_oxion_base_url
            try:
                model = self.settings.resolve_oxion_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "PROVIDER_MODEL_NOT_ALLOWED", str(error), 422,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(
                active_oxion_key.get_secret_value(),
                model,
                base_url=active_oxion_base_url,
                provider_id="oxion",
            )
        if mode == "respan":
            self._require_respan_brain()
            active_respan_key = self.settings.active_respan_key
            active_respan_base_url = self.settings.active_respan_base_url
            assert active_respan_key and active_respan_base_url
            try:
                model = self.settings.resolve_respan_model(brain_model)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "PROVIDER_MODEL_NOT_ALLOWED", str(error), 422,
                    user_action_required=True,
                ) from error
            return _legacy.OpenAILLMProvider(
                active_respan_key.get_secret_value(),
                model,
                base_url=active_respan_base_url,
                provider_id="respan",
            )
        if mode == "coarena":
            self._require_coarena_brain()
            active_coarena_key = self.settings.active_coarena_key
            active_coarena_base_url = self.settings.active_coarena_base_url
            assert active_coarena_key and active_coarena_base_url
            try:
                model = self.settings.resolve_coarena_model(brain_model)
            except ValueError as exc:
                raise _legacy.HinaaError("PROVIDER_MODEL_NOT_ALLOWED", str(exc), 422, user_action_required=True) from exc
            return _legacy.OpenAILLMProvider(
                active_coarena_key.get_secret_value(),
                model,
                base_url=active_coarena_base_url,
                provider_id="coarena",
            )
        if mode in {"articul8", "bivia", "ben"}:
            raise _legacy.HinaaError(
                "PROVIDER_CAPABILITY_MISMATCH",
                "Bivia returns bounded decisions, not chat text. Select a chat model; use bivia_decide for decisions.",
                422, user_action_required=True,
            )
        if mode == "real":
            # Text generation depends only on the brain credential. Speech has
            # its own route and fallback; a missing voice must not disable chat.
            if not self.settings.gemini_configured:
                raise _legacy.HinaaError(
                    "PROVIDER_CONFIGURATION_MISSING",
                    "Gemini brain needs GEMINI_API_KEY in the backend.",
                    503,
                    user_action_required=True,
                )

        assert self.settings.gemini_api_key
        try:
            model = self.settings.resolve_gemini_model(brain_model)
        except ValueError as error:
            raise _legacy.HinaaError(
                "GEMINI_MODEL_NOT_ALLOWED",
                str(error),
                422,
                retryable=False,
                user_action_required=True,
            ) from error
        return _legacy.GeminiLLMProvider(self.settings.gemini_api_key.get_secret_value(), model)

    def elevenlabs_config(self) -> _legacy.ElevenLabsConfig:
        """Server-side ElevenLabs config, in one place for every TTS path."""
        assert self.settings.elevenlabs_api_key
        return _legacy.ElevenLabsConfig(
            api_key=self.settings.elevenlabs_api_key.get_secret_value(),
            base_url=self.settings.elevenlabs_base_url,
            voice_id=self.settings.elevenlabs_voice_id,
            model_id=self.settings.elevenlabs_model_id,
            output_format=self.settings.elevenlabs_output_format,
        )

    def tts(self, mode: str, companion_id: _legacy.CompanionId | None = None, voice_engine: str | None = None) -> _legacy.TTSProvider:
        effective_engine = (voice_engine or "").lower().strip()

        # Primary neural voice: ElevenLabs (Aisha / Sweet Girlfriend)
        if self.settings.elevenlabs_configured and (
            effective_engine == "elevenlabs"
            or not effective_engine
            or effective_engine == "auto"
            or self.settings.voice_provider in ("auto", "elevenlabs")
        ):
            return _legacy.make_elevenlabs_provider(
                self.elevenlabs_config(), mode=self.settings.elevenlabs_transport
            )

        if effective_engine.startswith("deepgram") and self.settings.deepgram_configured:
            assert self.settings.deepgram_api_key
            if self._deepgram_tts_provider is None:
                self._deepgram_tts_provider = _legacy.DeepgramTTSProvider(
                    api_key=self.settings.deepgram_api_key.get_secret_value(),
                    base_url=self.settings.deepgram_base_url,
                )
            return self._deepgram_tts_provider
        if effective_engine in ("fish-audio", "fish") and self.settings.fish_audio_configured:
            assert self.settings.fish_audio_api_key
            voice_id = (
                self.settings.fish_audio_hiro_voice_id
                if companion_id == "hiro" and self.settings.fish_audio_hiro_voice_id
                else self.settings.fish_audio_hinaa_voice_id
            )
            return _legacy.FishAudioTTSProvider(
                _legacy.FishAudioConfig(
                    api_key=self.settings.fish_audio_api_key.get_secret_value(),
                    base_url=self.settings.fish_audio_base_url,
                    voice_id=voice_id,
                    model_id=self.settings.fish_audio_model_id,
                    output_format=self.settings.fish_audio_output_format,
                    request_timeout_s=self.settings.fish_audio_timeout_seconds,
                )
            )

        if mode == "mock":
            return self.mock_tts
        if mode == "local":
            return self.local_tts

        # Deepgram Aura fallback when ElevenLabs is unconfigured
        if (
            self.settings.voice_provider == "deepgram"
            or (self.settings.deepgram_configured and not self.settings.elevenlabs_configured)
        ) and self.settings.deepgram_configured:
            assert self.settings.deepgram_api_key
            if self._deepgram_tts_provider is None:
                self._deepgram_tts_provider = _legacy.DeepgramTTSProvider(
                    api_key=self.settings.deepgram_api_key.get_secret_value(),
                    base_url=self.settings.deepgram_base_url,
                )
            return self._deepgram_tts_provider
        if (
            self.settings.voice_provider == "fish-audio"
            or (self.settings.fish_audio_configured and self.settings.fish_audio_voice_ids[0] and not self.settings.elevenlabs_configured)
        ) and self.settings.fish_audio_configured:
            assert self.settings.fish_audio_api_key
            voice_id = (
                self.settings.fish_audio_hiro_voice_id
                if companion_id == "hiro" and self.settings.fish_audio_hiro_voice_id
                else self.settings.fish_audio_hinaa_voice_id
            )
            return _legacy.FishAudioTTSProvider(
                _legacy.FishAudioConfig(
                    api_key=self.settings.fish_audio_api_key.get_secret_value(),
                    base_url=self.settings.fish_audio_base_url,
                    voice_id=voice_id,
                    model_id=self.settings.fish_audio_model_id,
                    output_format=self.settings.fish_audio_output_format,
                    request_timeout_s=self.settings.fish_audio_timeout_seconds,
                )
            )
        # Fish Audio is the preferred multilingual TTS (Nepali/English)
        # when configured WITH a voice id; ElevenLabs and Azure remain
        # fallbacks when the key exists but no voice is chosen yet.
        if self.settings.fish_audio_configured and self.settings.fish_audio_voice_ids[0]:
            assert self.settings.fish_audio_api_key
            voice_id = (
                self.settings.fish_audio_hiro_voice_id
                if companion_id == "hiro" and self.settings.fish_audio_hiro_voice_id
                else self.settings.fish_audio_hinaa_voice_id
            )
            return _legacy.FishAudioTTSProvider(
                _legacy.FishAudioConfig(
                    api_key=self.settings.fish_audio_api_key.get_secret_value(),
                    base_url=self.settings.fish_audio_base_url,
                    voice_id=voice_id,
                    model_id=self.settings.fish_audio_model_id,
                    output_format=self.settings.fish_audio_output_format,
                    request_timeout_s=self.settings.fish_audio_timeout_seconds,
                )
            )
        if self.settings.elevenlabs_configured:
            assert self.settings.elevenlabs_api_key
            config = _legacy.ElevenLabsConfig(
                api_key=self.settings.elevenlabs_api_key.get_secret_value(),
                base_url=self.settings.elevenlabs_base_url,
                voice_id=self.settings.elevenlabs_voice_id,
                model_id=self.settings.elevenlabs_model_id,
                output_format=self.settings.elevenlabs_output_format,
            )
            return _legacy.ElevenLabsHTTPStreamingProvider(config)
        if self.settings.azure_configured:
            assert self.settings.azure_speech_key and self.settings.azure_speech_region
            return _legacy.AzureSpeechProvider(
                self.settings.azure_speech_key.get_secret_value(),
                self.settings.azure_speech_region,
            )
        return self.local_tts
