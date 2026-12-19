"""ConversationService domain methods; public exports remain at hinaa_api.services."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.services")

class BrainSelection:
    def _xkiro_auth_rejection(self, request, error):
        """A typed 401, or the same credential's known 401 during its bench."""
        if request.providerMode != "xkiro":
            return False
        status = getattr(error, "upstream_status", None)
        fingerprint = _legacy.fingerprint_for(self.settings, _legacy.row_for_brain("xkiro"))
        now = _legacy.time.monotonic()
        cached = getattr(self, "_free_auth_rejection", None)
        if status == 401:
            self._free_auth_rejection = (fingerprint, now + 180)
            return True
        if status is not None:
            self._free_auth_rejection = None
            return False
        return bool(
            cached and cached[0] == fingerprint and cached[1] > now
            and error.code in {"PROVIDER_TIMEOUT", "PROVIDER_KEY_INVALID", "PROVIDER_UNAVAILABLE"}
            and self._primary_cooloff_remaining("xkiro") > 0
        )

    def _free_auth_fallback_modes(self, request, error):
        """Only owner-declared free accounts may answer an xKiro HTTP401."""
        if not self._xkiro_auth_rejection(request, error):
            return []
        # Pricing/account tier cannot be inferred from an API key. An empty
        # declaration fails closed rather than spending on another account.
        declared = [mode.strip() for mode in self.settings.free_auth_fallbacks.split(",")]
        modes = []
        for mode in declared:
            if mode == "gemini-live" and self.settings.gemini_configured:
                modes.append((mode, self.settings.gemini_model))
            elif mode == "groq" and self.settings.groq_configured and not request.attachments:
                modes.append((mode, self.settings.groq_model))
        return list(dict.fromkeys(modes))
    def _fast_key_bad(self, provider_id: str) -> bool:
        return self._fast_key_bad_until.get(provider_id, 0.0) > _legacy.time.monotonic()
    def _mark_fast_key_bad(self, provider_id: str) -> None:
        # 10-minute negative cache: a dead key is retried only after the window
        # lapses (in case the user fixes their account mid-session).
        self._fast_key_bad_until[provider_id] = _legacy.time.monotonic() + 600
    def _record_brain_call(
        self,
        brain_id: str | None,
        *,
        ok: bool,
        error: Exception | None = None,
        model: str = "",
    ) -> None:
        """Note what a real attempt proved, for the health badges.

        Every provider class answers for itself: some hold a circuit breaker,
        others raise straight through. Recording at the turn layer is the one
        place that sees the outcome of every brain, so the badge can never be
        greener than the call that actually happened.
        """
        if not brain_id:
            return
        if ok and brain_id == "xkiro":
            self._free_auth_rejection = None
        try:
            code = str(getattr(error, "code", "") or "")
            if not code and isinstance(error, (TimeoutError, _legacy.asyncio.TimeoutError)):
                code = "PROVIDER_TIMEOUT"
            detail = str(getattr(error, "message", "") or error or "")[:300]
            row_id = _legacy.row_for_brain(brain_id)
            _legacy.record_call(
                brain_id,
                ok=ok,
                code=code,
                detail=detail,
                model=model,
                fingerprint=_legacy.fingerprint_for(self.settings, row_id),
            )
        except Exception:  # a badge is never worth failing a turn over
            _legacy.logger.debug("Brain ledger write refused", exc_info=True)
        # The badge ledger above is cosmetic; this is the load-bearing half.
        # Providers record their own HTTP failures into their breaker, but a
        # hung gateway is killed by the turn-layer ``asyncio.timeout`` and the
        # provider never learns of it — without this, a dead primary hangs
        # every single turn for the full timeout instead of being benched.
        # The 2s dedupe window keeps a provider that did record its own
        # outcome from being counted twice for the same call.
        try:
            breaker = _legacy.get_circuit_breaker(brain_id)
            now = _legacy.time.monotonic()
            if ok:
                if now - breaker.last_success_timestamp > 2.0:
                    breaker.record_success()
            elif now - breaker.last_failure_timestamp > 2.0:
                failure_code = code or ("PROVIDER_TIMEOUT" if isinstance(error, (TimeoutError, _legacy.asyncio.TimeoutError)) else "PROVIDER_UNAVAILABLE")
                breaker.record_failure(failure_code, detail)
        except Exception:  # health bookkeeping never fails a turn either
            _legacy.logger.debug("Circuit breaker note refused", exc_info=True)
    def _primary_cooloff_remaining(self, mode: str) -> float:
        """Seconds the requested primary brain is benched for; 0 when it may try.

        A brain whose gateway hangs costs the user a full turn timeout of
        silence every time it is tried. While its breaker is cooling down the
        turn goes straight to the fallback chain instead of paying that again.
        """
        breaker = _legacy.peek_circuit_breaker(mode)
        if breaker is None:
            return 0.0
        return breaker.cooldown_remaining()
    def _primary_probing(self, mode: str) -> bool:
        """True when the primary is past cooloff but not yet proven healthy.

        The probe turn runs on a cheap budget: if the brain still hangs, the
        turn fails over in seconds instead of another full timeout.
        """
        breaker = _legacy.peek_circuit_breaker(mode)
        return (
            breaker is not None
            and breaker.cooldown_remaining() <= 0
            and breaker.state
            not in {_legacy.CircuitBreakerState.READY, _legacy.CircuitBreakerState.DEGRADED}
        )
    def _mark_persisted(self, user_id: str, session_id: str, fact: str) -> None:
        key = (user_id, session_id)
        if key not in self._persisted_facts:
            self._persisted_facts[key] = set()
            while len(self._persisted_facts) > 512:
                self._persisted_facts.popitem(last=False)
        else:
            self._persisted_facts.move_to_end(key)
        self._persisted_facts[key].add(fact)
    def _fast_casual_provider(
        self,
        mode: str,
        text: str,
        history: tuple[tuple[str, str], ...] = (),
    ) -> _legacy.LLMProvider | None:
        """Route short social turns around reasoning brains to a fast model.

        Reasoning brains (cx-gateway / agent-router) spend hidden tokens before
        the first visible one; casual chat does not need that depth. Fast-brain
        order: OpenAI fast model (while its key is healthy) -> Gemini flash
        (working key) -> None, which leaves the turn on the reasoning brain.
        A deactivated OpenAI key therefore never fails a turn: it is negative-
        cached and casual chat silently uses Gemini, and if neither fast brain
        is available the configured reasoning brain answers as before.
        """
        if mode not in {"cx-gateway", "agent-router"}:
            return None
        if not _legacy.is_casual_chat(text, history):
            return None
        # 1) OpenAI fast model while its key is known-good.
        if self.settings.openai_configured and not self._fast_key_bad("openai"):
            key = self.settings.active_openai_key
            if key is not None:
                try:
                    model = self.settings.resolve_openai_model(
                        self.settings.openai_fast_model
                    )
                except ValueError:
                    model = self.settings.openai_model
                _legacy.logger.info(
                    "casual fast path engaged (%s -> openai:%s)",
                    mode,
                    model,
                )
                return _legacy.OpenAILLMProvider(key.get_secret_value(), model)
        # 2) Gemini flash as the fast brain when OpenAI is unavailable (for cx-gateway only;
        # agent-router already runs agnes-2.5-flash and must not stall on 503-unavailable Gemini).
        if mode != "agent-router" and self.settings.gemini_configured and not self._fast_key_bad("gemini"):
            key = self.settings.gemini_api_key
            if key is not None:
                model = self.settings.gemini_model
                _legacy.logger.info(
                    "casual fast path engaged (%s -> gemini:%s)",
                    mode,
                    model,
                )
                return _legacy.GeminiLLMProvider(key.get_secret_value(), model)
        return None
    def validate_model_selection(self, request: _legacy.TurnRequest) -> None:
        """Reject gateway allowlist violations before side effects or SSE headers."""
        resolvers = {
            "xkiro": self.settings.resolve_xkiro_model,
            "pgsgrove": self.settings.resolve_pgsgrove_model,
            "seekai": self.settings.resolve_seekai_model,
            "tokentable": self.settings.resolve_tokentable_model,
            "cavoti": self.settings.resolve_cavoti_model,
        }
        resolver = resolvers.get(request.providerMode)
        if resolver is not None:
            try:
                resolver(request.brainModel)
            except ValueError as error:
                raise _legacy.HinaaError(
                    "PROVIDER_MODEL_NOT_ALLOWED", str(error), 422,
                    user_action_required=True,
                ) from error
    def _brain_model(self, mode: str | None, model: str | None) -> str | None:
        """The model a turn will really use when the caller named none.

        Capability questions have to be asked about this value, not about
        ``request.brainModel``: a turn that names no model still runs on the
        mode's configured default, and treating an unnamed model as unknowable
        would refuse a brain that sees perfectly well.
        """
        if model:
            return model
        return {
            "real": self.settings.gemini_model,
            "gemini": self.settings.gemini_model,
            "claude": self.settings.active_claude_model,
            "openai": self.settings.active_openai_model,
            "qwen": self.settings.qwen_model,
            "custom": self.settings.active_custom_model,
            "cx-gateway": self.settings.cx_gateway_model,
            "codecraft": self.settings.active_codecraft_model,
            "agent-router": self.settings.active_agent_router_model,
            "groq": self.settings.groq_model,
            "experiential": self.settings.active_explabs_model,
            "pgsgrove": self.settings.active_pgsgrove_model,
            "seekai": self.settings.active_seekai_model,
            "tokentable": self.settings.active_tokentable_model,
            "xkiro": self.settings.active_xkiro_model,
            "coarena": self.settings.active_coarena_model,
            "cavoti": self.settings.active_cavoti_model,
            "apmix": self.settings.active_apmix_model,
            "oxion": self.settings.active_oxion_model,
            "articul8": self.settings.active_articul8_model,
            "ollama": self.settings.active_ollama_model,
        }.get(mode or "")
    async def _apply_vision_gate(
        self, request: _legacy.TurnRequest, resolved_media: list[_legacy.Any]
    ) -> tuple[bool, str | None]:
        """Put an image turn on a brain that can actually look at it.

        Returns ``(carries_image, moved_off)``. ``moved_off`` names the brain the
        turn was taken away from, which the caller reports as the turn's
        fallback reason so the answer visibly came from somewhere other than
        what was asked for.

        ``providers/openai_llm.py`` will serialise an ``image_url`` part to any
        endpoint it is pointed at, so a text-only brain does not fail on a photo
        turn. It answers from the caption line in the prompt instead, which is
        how a blind turn comes back as a confident description of a dashboard
        nobody showed her. When nothing configured can see, that is said out loud
        rather than papered over with an invention.
        """
        if not _legacy._turn_has_image(resolved_media):
            return False, None
        mode = request.providerMode
        model = self._brain_model(mode, request.brainModel)
        if _legacy.brain_accepts_images(mode, model):
            return True, None

        if (request.brainModel or "").strip():
            raise _legacy.HinaaError(
                "PROVIDER_CAPABILITY_MISMATCH",
                f"Selected model '{model}' on '{mode}' cannot accept images. "
                "Choose an image-capable model to continue.",
                422, user_action_required=True,
            )
        seeing = await self._fallback_candidate_modes(mode, requires_vision=True)
        if not seeing:
            raise _legacy.HinaaError(
                "PROVIDER_CONFIGURATION_MISSING",
                "You sent a picture and none of the configured brains can look at "
                "one, so I will not guess at what it shows.",
                status_code=503,
                user_action_required=True,
            )
        request.providerMode, request.brainModel = seeing[0]
        _legacy.logger.info(
            "Image turn moved off %s:%s (cannot take image input) to %s:%s",
            mode,
            model,
            request.providerMode,
            request.brainModel,
        )
        return True, f"{mode}:{model}"
    async def _fallback_candidate_modes(
        self, primary_mode: str, *, requires_vision: bool = False
    ) -> list[tuple[str, str | None]]:
        """Configured brains that can take this turn, strongest answer first.

        The point of falling back is to keep the conversation intelligent, but a
        brain that answered minutes ago outranks a nominally stronger brain whose
        last live call was a 403 or a timeout: fresh ledger evidence sorts the
        ready list (healthy, then untested, then degraded, then unavailable), so
        a fallback never walks a row of dead gateways before reaching a healthy
        one. Ties keep the static quality order. Behind all of them sits the
        measured OmniRoute gateway, which only earns a slot while its
        ``/v1/models`` endpoint answers.

        ``requires_vision`` narrows that list to brains that will actually look
        at an attached picture. Without it a fallback lands on whichever brain
        answers, and a text-only endpoint silently discards the image part and
        replies from the caption instead, which reads to the user as invention
        rather than as a failure.
        """
        configured: dict[str, tuple[bool, str | None]] = {
            "coarena": (self.settings.coarena_configured, self.settings.active_coarena_model),
            "xkiro": (self.settings.xkiro_configured, self.settings.active_xkiro_model),
            "real": (self.settings.gemini_configured, self.settings.gemini_model),
            "experiential": (self.settings.explabs_configured, self.settings.active_explabs_model),
            "pgsgrove": (self.settings.pgsgrove_configured, self.settings.active_pgsgrove_model),
            "agent-router": (
                self.settings.agent_router_configured,
                self.settings.active_agent_router_model,
            ),
            "codecraft": (self.settings.codecraft_configured, self.settings.active_codecraft_model),
            "seekai": (self.settings.seekai_configured, self.settings.active_seekai_model),
            "tokentable": (self.settings.tokentable_configured, self.settings.active_tokentable_model),
            "cavoti": (self.settings.cavoti_configured, self.settings.active_cavoti_model),
            "apmix": (self.settings.apmix_configured, self.settings.active_apmix_model),
            "oxion": (self.settings.oxion_configured, self.settings.active_oxion_model),
            "respan": (self.settings.respan_configured, self.settings.active_respan_model),
            "gmi": (self.settings.gmi_configured, self.settings.active_gmi_model),
            "claude": (self.settings.claude_configured, self.settings.active_claude_model),
            "custom": (self.settings.custom_configured, self.settings.active_custom_model),
            "cx-gateway": (self.settings.cx_gateway_configured, self.settings.cx_gateway_model),
            "qwen": (self.settings.qwen_configured, self.settings.qwen_model),
            "openai": (self.settings.openai_configured, self.settings.active_openai_model),
            "groq": (self.settings.groq_configured, self.settings.groq_model),
        }
        primary = "real" if primary_mode == "gemini" else primary_mode

        ready: list[tuple[str, str | None]] = []
        cooling: list[tuple[str, str | None]] = []
        for mode, (is_configured, model) in configured.items():
            if not is_configured or mode == primary:
                continue
            breaker = _legacy.peek_circuit_breaker(mode)
            if breaker is not None and breaker.cooldown_remaining() > 0:
                cooling.append((mode, model))
            else:
                ready.append((mode, model))

        def _health_rank(pair: tuple[str, str | None]) -> int:
            row = _legacy.row_for_brain(pair[0])
            fingerprint = _legacy.fingerprint_for(self.settings, row)
            verdict = _legacy.newest_verdict(
                _legacy.aliases_for(row),
                fingerprints={brain: fingerprint for brain in _legacy.aliases_for(row)},
            )
            if verdict is None:
                return 1  # untested beats known-failing
            if verdict.ok:
                return 0
            if verdict.state == "degraded":
                return 2
            return 3  # unavailable: rejected key or dead endpoint

        # Stable sort: ties keep the static quality order above.
        ready.sort(key=_health_rank)

        last_resort: list[tuple[str, str | None]] = []
        if primary != "omniroute" and self.settings.omniroute_configured:
            # Inline on a live turn, so it gets a sub-second budget rather than
            # the reporting default: this machine takes ~2s to report a refused
            # loopback connection, and a stopped fallback container must not
            # cost a spoken turn that time.
            probe = await _legacy.probe_gateway_models(
                self.settings.active_omniroute_base_url,
                api_key=self.settings.active_omniroute_key,
                timeout=0.6,
            )
            if probe.serving:
                last_resort.append(("omniroute", self.settings.omniroute_model))
            else:
                _legacy.logger.info("OmniRoute fallback skipped: %s", probe.detail)

        # A brain in cooldown is still better than no candidate at all.
        candidates = ready + cooling + last_resort
        if requires_vision:
            seeing = [
                pair for pair in candidates if _legacy.brain_accepts_images(pair[0], pair[1])
            ]
            skipped = [
                f"{mode}:{model}" for mode, model in candidates if (mode, model) not in seeing
            ]
            if skipped:
                _legacy.logger.info(
                    "Image turn: fallback candidates excluded because they cannot take "
                    "image input: %s",
                    ", ".join(skipped),
                )
            return seeing
        return candidates
