"""ConversationService domain methods; public exports remain at hinaa_api.services."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.services")

class LivePlanning:
    async def create_live_plan(
        self,
        request: _legacy.TurnRequest,
        emit_delta: _legacy.Callable[[str], _legacy.Awaitable[None]],
        *,
        user_id: str | None = None,
        emit_event: _legacy.Callable[[str, dict[str, _legacy.Any]], _legacy.Awaitable[None]] | None = None,
    ) -> _legacy.ProviderResult[_legacy.AssistantTurnPlan]:
        from hinaa_api.providers.timing import ProviderTiming
        from hinaa_api.models import ToolRequest

        timing = ProviderTiming()
        convo_id = request.conversationId or request.sessionId
        d_state = None
        dialogue_state_block = ""
        live_search_block = ""

        self.assert_conversation_access(request, user_id)
        self.validate_model_selection(request)
        session_history = self._turn_history(request, user_id=user_id)

        # Gate First: evaluate intent before running LLM or routing
        from hinaa_api.intent_gate_regex import Intent as HinaaIntent, decide as decide_intent
        gate_decision = decide_intent(request.text, history=session_history)

        if gate_decision.intent == HinaaIntent.REMINDER_CREATE:
            from hinaa_api.tools.reminder import schedule_reminder
            from hinaa_api.models import ToolRequest
            saved = schedule_reminder(
                user_id=user_id or "anonymous",
                title=gate_decision.arguments["title"],
                at=gate_decision.arguments["due_at"],
                conversation_id=request.conversationId or request.sessionId,
                settings=self.settings,
            )
            confirm_text = f"Reminder set: {saved['title']} — {saved['display']}."
            plan = _legacy.build_plan_from_text(
                text=confirm_text,
                companion_id=request.companionId or "hinaa",
                language=request.language or "en-US",
                depth="conversational",
            )
            plan.displayText = confirm_text
            plan.spokenText = f"Reminder set: {saved['title']}, {saved['display']}."
            plan.toolRequests = [
                ToolRequest(
                    toolName="reminder.create",
                    parameters={
                        "title": saved["title"],
                        "at": saved["at"],
                        "display": saved["display"],
                        "id": saved["id"],
                    },
                    status="ready",
                    reason="deterministic-intent",
                )
            ]
            result = _legacy.ProviderResult(plan, f"intent-gate:{_legacy.PROMPT_VERSION}", 0)
            self.memory.append_turn(
                request.sessionId, request.text, result.value.model_dump_json()
            )
            if self.memory_service and user_id:
                try:
                    self.memory_service.append_turn(
                        user_id=user_id,
                        companion_id=request.companionId or "hinaa",
                        conversation_id=request.conversationId or request.sessionId,
                        user_text=request.text,
                        assistant_text=result.value.model_dump_json(),
                        language=result.value.language or "mixed",
                    )
                except Exception:
                    _legacy.logger.warning("Failed to persist reminder turn to database", exc_info=True)
            return result

        if gate_decision.intent == HinaaIntent.CANCEL:
            # _cancel_inflight_image_jobs returns how many image jobs it
            # actually cancelled (None when it could not even look). The old
            # text claimed "cancelled any running jobs" in all three cases —
            # including when zero jobs were running — which is how a "stop"
            # turn could report cancelling jobs that never existed.
            cancelled = self._cancel_inflight_image_jobs(user_id=user_id)
            if cancelled is None:
                cancel_text = "Stopped. I couldn't check whether any jobs were running."
            elif cancelled == 0:
                cancel_text = "Stopped. No jobs were running."
            elif cancelled == 1:
                cancel_text = "Stopped. I cancelled 1 running job."
            else:
                cancel_text = f"Stopped. I cancelled {cancelled} running jobs."
            plan = _legacy.build_plan_from_text(
                text=cancel_text,
                companion_id=request.companionId or "hinaa",
                language=request.language or "en-US",
                depth="conversational",
            )
            plan.displayText = cancel_text
            plan.spokenText = cancel_text
            plan.toolRequests = []
            result = _legacy.ProviderResult(plan, f"intent-gate:{_legacy.PROMPT_VERSION}", 0)
            self.memory.append_turn(
                request.sessionId, request.text, result.value.model_dump_json()
            )
            if self.memory_service and user_id:
                try:
                    self.memory_service.append_turn(
                        user_id=user_id,
                        companion_id=request.companionId or "hinaa",
                        conversation_id=request.conversationId or request.sessionId,
                        user_text=request.text,
                        assistant_text=result.value.model_dump_json(),
                        language=result.value.language or "mixed",
                    )
                except Exception:
                    pass
            return result

        if gate_decision.intent == HinaaIntent.CLARIFY:
            reason = gate_decision.reason or "Could you clarify what you'd like me to do?"
            plan = _legacy.build_plan_from_text(
                text=reason,
                companion_id=request.companionId or "hinaa",
                language=request.language or "en-US",
                depth="conversational",
            )
            plan.displayText = reason
            plan.spokenText = reason
            plan.toolRequests = []
            result = _legacy.ProviderResult(plan, f"intent-gate:{_legacy.PROMPT_VERSION}", 0)
            self.memory.append_turn(
                request.sessionId, request.text, result.value.model_dump_json()
            )
            if self.memory_service and user_id:
                try:
                    self.memory_service.append_turn(
                        user_id=user_id,
                        companion_id=request.companionId or "hinaa",
                        conversation_id=request.conversationId or request.sessionId,
                        user_text=request.text,
                        assistant_text=result.value.model_dump_json(),
                        language=result.value.language or "mixed",
                    )
                except Exception:
                    pass
            return result

        if self.dialogue_state_service and convo_id:
            try:
                d_state = self.dialogue_state_service.load(convo_id, user_id=user_id)
                if d_state:
                    from hinaa_api.dialogue_state import DialogueStateService, EntityReferenceResolver
                    DialogueStateService.extract_goal_and_constraints(d_state, request.text)
                    EntityReferenceResolver.update_entities_from_text(d_state, request.text)
                    DialogueStateService.update_topic_from_request(d_state, request.text)
                    self.dialogue_state_service.save(d_state)
            except Exception:
                _legacy.logger.debug("Failed to extract goal/constraints in live plan", exc_info=True)

        if user_id:
            self._handle_continuity_promotions(user_id, convo_id, request.text)

        # Phase B2 — route this turn's context needs BEFORE heavy retrieval.
        try:
            _route_decision, _route_meta = self._route_context_for_turn(request, user_id, d_state)
        except Exception:
            _legacy.logger.debug("Context routing failed — defaulting to STANDARD", exc_info=True)
            _route_decision, _route_meta = None, {"profile": "STANDARD", "routes": ["HOT"]}

        nepal_facts_block = await self._nepal_facts_block(request)

        # Real-time pre-turn live web search grounding. Trivial FAST turns
        # never hit search (§39: simple chat must not suffer or pay for it).
        grounded_sources: list[_legacy.Any] = []
        if (
            request.providerMode != "mock"
            and not _route_meta.get("skip_recent_working_context")
            and self._should_pre_search(request.text, d_state=d_state)
        ):
            search_query = self._extract_search_query(request.text, d_state=d_state)
            # Calculate bounded research budget (Light: 3-4, Standard: 6, Deep: 10, Max: 15)
            try:
                from hinaa_api.intelligence.answer_depth import AnswerDepth, AnswerDepthController
                _depth = AnswerDepthController.infer_depth(request.text, active_goal=getattr(d_state, "active_goal", None) if d_state else None)
                if _depth == AnswerDepth.QUICK:
                    search_budget = 4
                elif _depth == AnswerDepth.STANDARD:
                    search_budget = 6
                elif _depth == AnswerDepth.DETAILED:
                    search_budget = 8
                elif _depth == AnswerDepth.DEEP:
                    search_budget = 10
                else:
                    search_budget = 15
            except Exception:
                search_budget = 6

            if emit_event:
                try:
                    await emit_event("search.started", {
                        "query": search_query,
                        "correlationId": convo_id,
                    })
                except Exception:
                    pass
            try:
                from hinaa_api.grounding.citations import EvidenceSource, CitationRenderer
                from datetime import datetime, timezone
                search_res = await _legacy.asyncio.wait_for(
                    self._prefetch_web_search({"query": search_query, "count": search_budget}),
                    timeout=15.0,
                )
                items = search_res.get("results") or search_res.get("sources") or []
                if emit_event:
                    try:
                        await emit_event("search.completed", {
                            "query": search_query,
                            "sourcesCount": len(items),
                            "correlationId": convo_id,
                        })
                    except Exception:
                        pass
                if items:
                    now = datetime.now(timezone.utc)
                    formatted_date = now.strftime("%A, %B %d, %Y")
                    grounded_sources = [
                        EvidenceSource(
                            source_id=str(idx),
                            title=itm.get("title") or "Source",
                            publisher=itm.get("domain") or "",
                            url=itm.get("url") or "",
                            date=itm.get("date"),
                            snippet=itm.get("snippet") or "",
                        )
                        for idx, itm in enumerate(items[:25], 1)
                    ]
                    lines = [
                        f"LIVE REAL-TIME WEB SEARCH INTELLIGENCE ({len(items)} Sources Retrieved {formatted_date} for query: {search_query!r}):",
                        "Synthesize these retrieved facts into an authoritative, structured response with verified claims:",
                    ]
                    for idx, s in enumerate(grounded_sources, 1):
                        clean_title = CitationRenderer.sanitize_untrusted_text(s.title)
                        clean_snippet = CitationRenderer.sanitize_untrusted_text(s.snippet)
                        lines.append(f"[{idx}] [{s.publisher}] {clean_title}: {clean_snippet} ({s.url})")
                    lines.extend([
                        "OPERATIONAL MANDATE (CRITICAL):",
                        "- Synthesize across these live sources into an authoritative, high-impact analysis or report.",
                        "- Attribute key claims with numbered bracket citations matching the sources above: e.g. [1], [2].",
                        "- You ALREADY HAVE the retrieved search intelligence above! Synthesize your response directly in displayText and spokenText. Do NOT emit <web_search> tags, simulated tool markers, or further tool calls.",
                        "- ZERO REPETITION: Do NOT repeat paragraphs, regurgitate text blocks, or echo previous turns. Never cut off mid-thought.",
                        "- spokenText: Deliver a substantive, intelligent executive voice summary covering core findings and significance.",
                        "- Make displayText directly informative, structured with key bullets, clear headings, and zero repetitive filler.",
                    ])
                    live_search_block = "\n".join(lines)

                    if d_state is not None:
                        d_state.tool_result_sets.append({
                            "tool": "web_search",
                            "query": search_query,
                            "items": items[:25],
                            "timestamp": now.isoformat(),
                        })
                        try:
                            self.dialogue_state_service.save(d_state)
                        except Exception:
                            pass
            except _legacy.PaidSearchApprovalRequired:
                raise
            except Exception:
                _legacy.logger.debug("Live pre-search grounding skipped or timed out", exc_info=True)

        if d_state is not None:
            try:
                from hinaa_api.dialogue_state import build_dialogue_state_block
                dialogue_state_block = build_dialogue_state_block(d_state)
            except Exception:
                pass

        durable_memory = self._capture_turn_facts(request, user_id)
        history = session_history or self._resolve_session_history(request.sessionId, request.conversationId, user_id=user_id)
        effective_user = user_id or getattr(self.settings, "dev_auth_subject", None) or "local-dev-user"
        approved = self._approved_blocks(user_id, request.text)
        session_memories = _legacy._dedupe_session_facts(
            self._session_learned_memories(request.sessionId, user_id), approved
        )
        live_search_block = self._with_nepal_facts(nepal_facts_block, live_search_block)
        # B2.1 §1 — canonical context selection BEFORE assembly (realtime path).
        route_decision_rt, _route_meta_rt = self._route_context_for_turn(request, user_id, d_state)
        history, selection_meta_rt = self._compile_turn_context(
            request=request,
            history=history,
            approved=approved,
            session_memories=session_memories,
            dialogue_state_block=dialogue_state_block,
            live_search_block=live_search_block,
            decision=route_decision_rt,
        )
        resolved_media = await self._resolve_turn_media(request)
        rag_context_block_rt = ""
        if getattr(self, "rag_service", None) and self.rag_service.is_knowledge_seeking(request.text):
            try:
                rag_context_block_rt = await self.rag_service.resolve_grounded_context(request.text, top_k=3)
            except Exception:
                try:
                    rag_context_block_rt = self.rag_service.format_context_block(request.text, top_k=3)
                except Exception:
                    _legacy.logger.debug("Live RAG context formatting failed", exc_info=True)

        # ``turns:stream`` carries typed chat as well as voice, so the tool-free
        # contract is keyed on the mode that is actually voice. A typed turn gets
        # the whitelist its own words earned: passing () here told her the turn
        # had no tools while the injector below filed the action anyway.
        is_voice_turn = request.responseMode == "concise_voice"
        live_allowed_tools = (
            ()
            if is_voice_turn
            else self._turn_tool_whitelist(request.text, gate_decision.intent, history=session_history)
        )
        from hinaa_api.prompts.skill_doctrine import doctrine_for_turn
        from hinaa_api.skills.loader import skill_block_for_turn
        prompt = _legacy.build_turn_prompt(
            request=request,
            history=history,
            settings=self.settings,
            interaction_mode="realtime",
            session_memories=session_memories,
            approved_memory_blocks=approved,
            durable_memory=durable_memory,
            attachments=tuple(resolved_media),
            dialogue_state_block=dialogue_state_block,
            live_search_block=live_search_block,
            rag_context_block=rag_context_block_rt,
            history_preselected=True,
            allowed_tools=live_allowed_tools,
            skill_doctrine_block=doctrine_for_turn(request.text, is_voice=is_voice_turn),
            runtime_skill_block="" if is_voice_turn else skill_block_for_turn(request.text),
        )
        timing.mark("prompt_built")
        self._log_prompt_meta(
            request.sessionId,
            prompt.fingerprint,
            "realtime",
            manifest_id=selection_meta_rt.get("manifest_id"),
        )
        fast_provider_id: str | None = None
        requested_provider = request.providerMode
        requested_model = request.brainModel
        resolved_provider = requested_provider
        resolved_model = requested_model
        is_fallback = False
        fallback_reason: str | None = None

        vision_required, moved_off = await self._apply_vision_gate(
            request, resolved_media
        )
        if moved_off:
            is_fallback = True
            fallback_reason = (
                f"{moved_off} cannot look at images, so a seeing brain answered"
            )
            resolved_provider = request.providerMode
            resolved_model = request.brainModel

        is_remote_primary = request.providerMode in ("claude", "agent-router", "cx-gateway", "custom")
        primary_idle_timeout = self.settings.llm_stream_idle_timeout_seconds
        primary_live_timeout = max(
            self.settings.llm_stream_ceiling_seconds, primary_idle_timeout
        )
        # A brain benched by its breaker (a gateway that accepted the request
        # and hung) must not be paid another full turn window of silence: the
        # turn goes straight to the fallback chain. A brain past cooloff but
        # not yet proven healthy gets a cheap probe budget for the same reason.
        primary_bench_cooloff = self._primary_cooloff_remaining(request.providerMode)
        if not primary_bench_cooloff and self._primary_probing(request.providerMode) and request.providerMode != "ollama":
            primary_idle_timeout = min(primary_idle_timeout, 12.0)
            primary_live_timeout = min(primary_live_timeout, 45.0)
        primary_text: list[str] = []
        primary_idle_expired: _legacy.Callable[[], bool] = lambda: False
        attempted_brain = request.providerMode

        try:
            if primary_bench_cooloff:
                raise _legacy.HinaaError(
                    "PROVIDER_TIMEOUT",
                    f"Primary brain {request.providerMode} is benched for "
                    f"{primary_bench_cooloff:.0f}s after hanging on recent turns.",
                    503,
                    True,
                )
            first_token_timeout = 60.0 if request.providerMode == "ollama" else self.settings.llm_stream_first_token_timeout_seconds
            async with _legacy.live_generation_window(
                ceiling_s=max(primary_live_timeout, 120.0 if request.providerMode == "ollama" else 0.0),
                idle_s=max(primary_idle_timeout, 60.0 if request.providerMode == "ollama" else 0.0),
                forward=emit_delta,
                sink=primary_text,
                first_token_s=first_token_timeout,
            ) as (primary_emit, idle_expired):
                primary_idle_expired = idle_expired
                # The fast path shaves latency off short social chat. A turn
                # carrying a photo is not that, and a fast brain that cannot see
                # would answer it from the caption alone.
                provider = (
                    None
                    if vision_required or (request.brainModel or "").strip()
                    else self._fast_casual_provider(
                        request.providerMode, request.text, history
                    )
                )
                fast_provider_id = getattr(provider, "id", None)
                if provider is None:
                    provider = self.router.llm(
                        request.providerMode, request.brainModel
                    )
                attempted_brain = getattr(provider, "id", None) or request.providerMode
                served_model = getattr(provider, "model", "") or request.brainModel or ""
                resolved_provider = getattr(provider, "id", None) or resolved_provider
                resolved_model = served_model or resolved_model
                if fast_provider_id:
                    is_fallback = True
                    fallback_reason = (
                        f"Automatic casual-chat route from {requested_provider} "
                        f"to {resolved_provider}:{resolved_model}"
                    )
                if isinstance(provider, _legacy.GeminiLLMProvider | _legacy.GroqLLMProvider | _legacy.OpenAILLMProvider | _legacy.AgentRouterOpenAIProvider | _legacy.AgentRouterAnthropicProvider):
                    result = await provider.create_live_plan(
                        request.text,
                        request.companionId,
                        request.language,
                        history,
                        primary_emit,
                        prompt,
                    )
                    stages = {"prompt_built": timing.ms_since_start("prompt_built") or 0}
                    if result.stages:
                        stages.update(result.stages)
                    result = _legacy.ProviderResult(
                        result.value,
                        result.provider,
                        result.latency_ms,
                        stages=stages,
                    )
                    # The interface now names the brain that answered, so record the
                    # ones that actually ran rather than the ones requested. A badge
                    # built from the request said "claude" for weeks while a flash-tier
                    # gateway wrote every word.
                    resolved_provider = getattr(provider, "id", None) or resolved_provider
                    resolved_model = served_model or resolved_model
                else:
                    # Mock / non-streaming path: deltas are synthetic after full plan.
                    timing.mark("provider_client_ready")
                    timing.mark("request_sent")
                    result = await provider.create_plan(
                        request.text,
                        request.companionId,
                        request.language,
                        history,
                        prompt,
                    )
                    timing.mark("first_provider_event")
                    timing.mark("plan_parsed")
                    timing.mark("plan_validated")

                    # If mock mode and cross-session project fact was queried
                    if self.cross_session_retriever and user_id and ("nova" in request.text.lower() or "what db" in request.text.lower() or "which db" in request.text.lower() or "database" in request.text.lower()):
                        try:
                            evs = self.cross_session_retriever.retrieve_relevant_context(
                                user_id, request.text, conversation_id=convo_id
                            )
                            for ev in evs:
                                if ev.source_type == "project" and ev.content:
                                    result.value.displayText = ev.content
                                    result.value.spokenText = ev.content
                                    break
                        except Exception:
                            pass

                    display = result.value.displayText
                    for start in range(0, len(display), 7):
                        chunk = display[start : start + 7]
                        timing.mark("first_text_delta")
                        await primary_emit(chunk)
                        await _legacy.asyncio.sleep(0.006)
                    timing.mark("text_complete")
                    result = _legacy.ProviderResult(
                        result.value,
                        result.provider,
                        result.latency_ms,
                        stages=timing.snapshot(),
                    )
            self._record_brain_call(attempted_brain, ok=True, model=served_model)
        except (_legacy.HinaaError, TimeoutError, Exception) as raw_error:
            if isinstance(raw_error, TimeoutError):
                timed_out_idle = primary_idle_expired()
                error = _legacy.HinaaError(
                    "PROVIDER_TIMEOUT",
                    (
                        f"Live primary brain {request.providerMode} went silent for "
                        f"{primary_idle_timeout}s."
                        if timed_out_idle
                        else f"Live primary brain {request.providerMode} exceeded the "
                        f"{primary_live_timeout}s ceiling for one turn."
                    ),
                    504,
                    True,
                )
            elif isinstance(raw_error, _legacy.HinaaError):
                error = raw_error
            else:
                error = _legacy.HinaaError(
                    "PROVIDER_UNAVAILABLE",
                    str(raw_error) or "The selected brain could not complete this live turn.",
                    503,
                    True,
                )

            # A benched brain was never tried, so the skip must not record
            # another failure — that would push its cooloff forward on every
            # turn and it would never get a recovery probe.
            if not primary_bench_cooloff:
                self._record_brain_call(attempted_brain, ok=False, error=error)

            auth_candidates = self._free_auth_fallback_modes(request, error)
            if ((request.brainModel or "").strip() or self._xkiro_auth_rejection(request, error)) and not auth_candidates:
                raise error

            if getattr(error, "code", None) == "SAFETY_REFUSAL":
                _legacy.logger.warning("Live primary brain returned SAFETY_REFUSAL; raising without fallback or retry.")
                raise error

            kept_text = "".join(primary_text).strip()
            keep_streamed_text = len(kept_text) >= _legacy._MIN_STREAMED_CHARS_TO_KEEP
            if keep_streamed_text:
                # The user already watched this brain answer. Shipping another
                # model's reply over the top of it would put words on screen that
                # she never wrote, so finish with what she actually produced.
                _legacy.logger.warning(
                    "Live primary %s ended with %s chars already streamed; keeping her "
                    "own text instead of answering with a fallback brain (%s).",
                    request.providerMode,
                    len(kept_text),
                    error.code,
                )
                result = _legacy.ProviderResult(
                    _legacy.build_plan_from_text(
                        text=kept_text,
                        companion_id=request.companionId,
                        language=request.language,
                        depth=prompt.response_depth,
                    ),
                    provider=request.providerMode,
                    latency_ms=timing.ms_since_start("prompt_built") or 0,
                    stages=timing.snapshot(),
                )

            live_retry_succeeded = False
            if (
                not keep_streamed_text
                and fast_provider_id
                and error.code in {
                    "PROVIDER_KEY_INVALID",
                    "PROVIDER_UNAVAILABLE",
                    "PROVIDER_RATE_LIMIT",
                }
            ):
                self._mark_fast_key_bad(fast_provider_id)
                selected_provider = self.router.llm(request.providerMode, request.brainModel)
                attempted_brain = getattr(selected_provider, "id", None) or attempted_brain
                if getattr(selected_provider, "id", None) != fast_provider_id:
                    try:
                        async with _legacy.asyncio.timeout(primary_live_timeout):
                            if isinstance(selected_provider, _legacy.GeminiLLMProvider | _legacy.GroqLLMProvider | _legacy.OpenAILLMProvider | _legacy.AgentRouterOpenAIProvider | _legacy.AgentRouterAnthropicProvider):
                                result = await selected_provider.create_live_plan(
                                    request.text,
                                    request.companionId,
                                    request.language,
                                    history,
                                    emit_delta,
                                    prompt,
                                )
                            else:
                                result = await selected_provider.create_plan(
                                    request.text,
                                    request.companionId,
                                    request.language,
                                    history,
                                    prompt,
                                )
                            self._record_brain_call(
                                attempted_brain,
                                ok=True,
                                model=getattr(selected_provider, "model", "")
                                or request.brainModel
                                or "",
                            )
                            resolved_provider = getattr(selected_provider, "id", None) or requested_provider
                            resolved_model = getattr(selected_provider, "model", "") or request.brainModel
                            is_fallback = True
                            fallback_reason = f"Automatic fast route failed ({error.code}); requested brain answered"
                            live_retry_succeeded = True
                    except _legacy.HinaaError as retry_err:
                        error = retry_err
                        self._record_brain_call(attempted_brain, ok=False, error=error)
                    except Exception as retry_error:
                        error = _legacy.HinaaError(
                            "PROVIDER_UNAVAILABLE",
                            "The selected brain could not complete this live turn.",
                            503,
                            True,
                        )
                        self._record_brain_call(attempted_brain, ok=False, error=error)

            if not live_retry_succeeded and not keep_streamed_text:
                if getattr(error, "code", None) == "SAFETY_REFUSAL":
                    _legacy.logger.warning("Live provider returned SAFETY_REFUSAL; raising without fallback.")
                    raise error
                if auth_candidates or (self.settings.auto_fallback_enabled and error.code in _legacy.FALLBACK_ELIGIBLE_ERROR_CODES):
                    fallback_live_result = None
                    for fb_mode, fb_model in (auth_candidates or await self._fallback_candidate_modes(
                        request.providerMode, requires_vision=vision_required
                    )):
                        try:
                            _legacy.logger.info(
                                "Live primary %s failed with %s; attempting fallback to %s (%s)",
                                request.providerMode,
                                error.code,
                                fb_mode,
                                fb_model,
                            )
                            fb_brain = fb_mode
                            fb_provider = self.router.llm(fb_mode, fb_model)
                            fb_brain = getattr(fb_provider, "id", None) or fb_mode
                            async with _legacy.live_generation_window(
                                ceiling_s=primary_live_timeout,
                                idle_s=primary_idle_timeout,
                                forward=emit_delta,
                                first_token_s=self.settings.llm_stream_first_token_timeout_seconds,
                            ) as (fallback_emit, _):
                                if isinstance(fb_provider, _legacy.GeminiLLMProvider | _legacy.GroqLLMProvider | _legacy.OpenAILLMProvider | _legacy.AgentRouterOpenAIProvider | _legacy.AgentRouterAnthropicProvider):
                                    fallback_live_result = await fb_provider.create_live_plan(
                                        request.text,
                                        request.companionId,
                                        request.language,
                                        history,
                                        fallback_emit,
                                        prompt,
                                    )
                                else:
                                    fallback_live_result = await fb_provider.create_plan(
                                        request.text,
                                        request.companionId,
                                        request.language,
                                        history,
                                        prompt,
                                    )
                            self._record_brain_call(fb_brain, ok=True, model=fb_model or "")
                            _legacy.logger.info("Live fallback to %s succeeded", fb_mode)
                            is_fallback = True
                            fallback_reason = f"Primary {request.providerMode} failed: {error.code}" + (" (HTTP 401; owner-declared free fallback)" if auth_candidates else "")
                            resolved_provider = fb_mode
                            resolved_model = getattr(fb_provider, "model", "") or fb_model
                            break
                        except Exception as fb_exc:
                            self._record_brain_call(fb_brain, ok=False, error=fb_exc)
                            _legacy.logger.warning("Live fallback provider %s failed: %r", fb_mode, fb_exc)
                    if fallback_live_result is not None:
                        result = fallback_live_result
                    else:
                        raise error
                elif error.code == "MODEL_RESPONSE_INVALID":
                    fallback_live_result = None
                    if self.settings.auto_fallback_enabled:
                        for fb_mode, fb_model in await self._fallback_candidate_modes(
                            request.providerMode, requires_vision=vision_required
                        ):
                            try:
                                _legacy.logger.info(
                                    "Live primary %s returned invalid response; attempting fallback to %s (%s)",
                                    request.providerMode,
                                    fb_mode,
                                    fb_model,
                                )
                                fb_brain = fb_mode
                                fb_provider = self.router.llm(fb_mode, fb_model)
                                fb_brain = getattr(fb_provider, "id", None) or fb_mode
                                async with _legacy.live_generation_window(
                                    ceiling_s=primary_live_timeout,
                                    idle_s=primary_idle_timeout,
                                    forward=emit_delta,
                                    first_token_s=self.settings.llm_stream_first_token_timeout_seconds,
                                ) as (fallback_emit, _):
                                    if isinstance(fb_provider, _legacy.GeminiLLMProvider | _legacy.GroqLLMProvider | _legacy.OpenAILLMProvider | _legacy.AgentRouterOpenAIProvider | _legacy.AgentRouterAnthropicProvider):
                                        fallback_live_result = await fb_provider.create_live_plan(
                                            request.text,
                                            request.companionId,
                                            request.language,
                                            history,
                                            fallback_emit,
                                            prompt,
                                        )
                                    else:
                                        fallback_live_result = await fb_provider.create_plan(
                                            request.text,
                                            request.companionId,
                                            request.language,
                                            history,
                                            prompt,
                                        )
                                self._record_brain_call(fb_brain, ok=True, model=fb_model or "")
                                _legacy.logger.info("Live fallback to %s succeeded after invalid response", fb_mode)
                                is_fallback = True
                                fallback_reason = f"Primary {request.providerMode} invalid response: auto-routed to {fb_mode}"
                                resolved_provider = fb_mode
                                resolved_model = getattr(fb_provider, "model", "") or fb_model
                                break
                            except Exception as fb_exc:
                                self._record_brain_call(fb_brain, ok=False, error=fb_exc)
                                _legacy.logger.warning("Live fallback provider %s failed during invalid response recovery: %r", fb_mode, fb_exc)
                    if fallback_live_result is not None:
                        result = fallback_live_result
                    else:
                        plan = _legacy.neutral_fallback_plan(
                            user_text=request.text,
                            companion_id=request.companionId,
                            language=request.language,
                            depth=prompt.response_depth,
                        )
                        result = _legacy.ProviderResult(plan, f"fallback:{_legacy.PROMPT_VERSION}", 0)
                        is_fallback = True
                        fallback_reason = "MODEL_RESPONSE_INVALID: neutral fallback plan engaged"
                        resolved_provider = "neutral_fallback"
                        resolved_model = None
                        if plan.displayText:
                            await emit_delta(plan.displayText)
                else:
                    # Configuration/allow-list errors have no response to inspect.
                    # Preserve the typed failure instead of falling through with
                    # an unbound result and turning it into an opaque stream crash.
                    raise error
        # Autonomous Simulated Tool Recovery:
        # If the model produced a tool request (TOOL_REQUEST, <web_search>, etc.) or stalled without answering
        raw_streamed = "".join(primary_text)
        simulated_tool_present = bool(
            _legacy.re.search(r'(?i)\bTOOL_REQUEST\b', raw_streamed)
            or _legacy.re.search(r'<\s*web_search\b', raw_streamed)
            or _legacy.re.search(r'\{\s*"(?:tool|name)"\s*:\s*"web_search"', raw_streamed)
        )
        is_stall_sentence = bool(
            _legacy.re.search(r"(?i)\b(?:let\s+me\s+(?:search|look\s+up|check|find|dig)|searching\s+for\s+the\s+latest|while\s+that\s+search\s+runs)\b", result.value.displayText or "")
            and len((result.value.displayText or "").strip().split()) < 45
        )
        if (simulated_tool_present or is_stall_sentence) and not is_voice_turn:
            recovery_query = None
            q_m = _legacy.re.search(r'(?i)"(?:query|q)"\s*:\s*"([^"]+)"', raw_streamed)
            if q_m:
                recovery_query = q_m.group(1).strip()
            else:
                tag_m = _legacy.re.search(r'<\s*web_search[^>]*>(.*?)<\s*/\s*web_search\s*>', raw_streamed, _legacy.re.DOTALL | _legacy.re.IGNORECASE)
                if tag_m:
                    recovery_query = tag_m.group(1).strip()
            if not recovery_query or len(recovery_query) < 4:
                recovery_query = self._extract_search_query(request.text, d_state=d_state)

            try:
                from hinaa_api.grounding.citations import EvidenceSource
                from datetime import datetime, timezone
                if emit_event:
                    try:
                        await emit_event("search.started", {"query": recovery_query, "correlationId": convo_id})
                    except Exception:
                        pass
                search_res = await _legacy.asyncio.wait_for(self._prefetch_web_search({"query": recovery_query, "count": 6}), timeout=10.0)
                rec_items = search_res.get("results") or search_res.get("sources") or []
                if emit_event:
                    try:
                        await emit_event("search.completed", {"query": recovery_query, "sourcesCount": len(rec_items), "correlationId": convo_id})
                    except Exception:
                        pass
                if rec_items:
                    fact_lines = [f"Retrieved live facts on {recovery_query}:"]
                    rec_grounded = []
                    for idx, itm in enumerate(rec_items[:8], 1):
                        title = itm.get("title", "")
                        snip = itm.get("snippet", "")
                        fact_lines.append(f"[{idx}] {title}: {snip}")
                        rec_grounded.append(EvidenceSource(
                            source_id=str(idx),
                            title=title,
                            publisher=itm.get("domain") or "",
                            url=itm.get("url") or "",
                            date=itm.get("date"),
                            snippet=snip,
                        ))
                    facts_context = "\n".join(fact_lines)
                    grounded_sources = rec_grounded

                    synthesis_user_text = (
                        f"User asked: {request.text}\n\n"
                        f"REAL-TIME VERIFIED FACTS:\n{facts_context}\n\n"
                        "MANDATE: Deliver a thorough, comprehensive, authoritative answer explaining the situation clearly. "
                        "Do not include any tool syntax, tool tags, or TOOL_REQUEST. Answer directly in natural prose."
                    )
                    synth_prompt = _legacy.build_turn_prompt(
                        request=request.model_copy(update={"text": synthesis_user_text}),
                        history=history,
                        settings=self.settings,
                        interaction_mode="realtime",
                        session_memories=session_memories,
                        approved_memory_blocks=approved,
                        durable_memory=durable_memory,
                        live_search_block=facts_context,
                        history_preselected=True,
                        allowed_tools=(),
                    )
                    recovery_deltas: list[str] = []
                    async with _legacy.live_generation_window(
                        ceiling_s=primary_live_timeout,
                        idle_s=primary_idle_timeout,
                        forward=emit_delta,
                        sink=recovery_deltas,
                        first_token_s=self.settings.llm_stream_first_token_timeout_seconds,
                    ) as (rec_emit, _):
                        rec_provider = self.router.llm(resolved_provider, resolved_model)
                        if isinstance(rec_provider, _legacy.GeminiLLMProvider | _legacy.GroqLLMProvider | _legacy.OpenAILLMProvider | _legacy.AgentRouterOpenAIProvider | _legacy.AgentRouterAnthropicProvider):
                            rec_res = await rec_provider.create_live_plan(
                                synthesis_user_text,
                                request.companionId,
                                request.language,
                                history,
                                rec_emit,
                                synth_prompt,
                            )
                        else:
                            rec_res = await rec_provider.create_plan(
                                synthesis_user_text,
                                request.companionId,
                                request.language,
                                history,
                                synth_prompt,
                            )
                    rec_text = "".join(recovery_deltas).strip() or rec_res.value.displayText
                    if rec_text:
                        from hinaa_api.providers.display_stream_decoder import strip_simulated_tool_calls
                        clean_opening = strip_simulated_tool_calls(result.value.displayText or "").strip()
                        if clean_opening and not any(clean_opening.lower().startswith(x) for x in ("let me", "searching", "tool_")):
                            result.value.displayText = f"{clean_opening}\n\n{rec_text}"
                        else:
                            result.value.displayText = rec_text
                        result.value.spokenText = rec_res.value.spokenText or rec_text
            except _legacy.PaidSearchApprovalRequired:
                raise
            except Exception as rec_exc:
                _legacy.logger.warning("Simulated tool recovery failed: %r", rec_exc, exc_info=True)

        _legacy._apply_response_quality_guard(result.value, is_live=True, evidence_sources=grounded_sources, user_text=request.text, response_mode=getattr(request, "responseMode", None))
        result.value.requestedProvider = requested_provider
        result.value.requestedModel = requested_model
        result.value.resolvedProvider = resolved_provider
        result.value.resolvedModel = resolved_model
        result.value.fallback = is_fallback
        result.value.fallbackReason = fallback_reason
        result.value.latencyMs = result.latency_ms

        # Canonical memory owns extraction and persistence.
        # Only canonical extraction of the user's assertions may create durable facts.
        result.value.memoryCandidates = []

        # The live path used to receive a tool-free prompt and a blanket
        # ``toolRequests = []`` afterwards. That wiped image and document
        # actions for every streamed turn, not just voice ones, so "generate
        # Hina in a cafe" on the web chat filed no job at all. Turns:stream now
        # carries typed chat as well as voice, so the tool-free contract is
        # decided once, above, from the mode that is actually voice: a
        # ``concise_voice`` turn gets a tool-free prompt and zero tool execution,
        # while a typed turn is told and then runs the same words-decided set.
        if is_voice_turn:
            result.value.toolRequests = []
        else:
            self._inject_deterministic_tool_intents(
                request.text,
                result.value,
                session_id=request.sessionId,
                turn_request=request,
                user_id=user_id,
            )
            self._gate_tool_intents(request, result.value, user_id=user_id)
            # Deterministic Image Generation Guarantee (only when user explicitly requests image generation)
            if (
                gate_decision.intent == HinaaIntent.IMAGE_GENERATE
            ) and not any(t.toolName in ("image_generate", "magnific_image_generate", "freepik_image_generate") for t in result.value.toolRequests):
                prompt_to_use = gate_decision.arguments.get("prompt") or request.text
                if prompt_to_use.lower() in {"it", "this", "that", "what you can", "whatever you can", "image", "something", "yes", "now"}:
                    session_history = self._resolve_session_history(request.sessionId, request.conversationId, user_id=user_id)
                    from hinaa_api.intent_gate_regex import _check_image_proposal
                    is_img, pending_prompt = _check_image_proposal(session_history)
                    if pending_prompt and pending_prompt not in {"image", "it", "this"}:
                        prompt_to_use = pending_prompt
                    elif d_state:
                        active = getattr(d_state, "active_entity", None) or getattr(d_state, "active_topic", None)
                        if active:
                            prompt_to_use = active
                for alias, canonical in sorted(_legacy.CHARACTER_ENTITY_MAP.items(), key=lambda x: -len(x[0])):
                    if _legacy.re.search(r"\b" + _legacy.re.escape(alias) + r"\b", prompt_to_use, _legacy.re.IGNORECASE):
                        prompt_to_use = _legacy.re.sub(r"\b" + _legacy.re.escape(alias) + r"\b", canonical, prompt_to_use, flags=_legacy.re.IGNORECASE)
                        break

                engine = getattr(request, "imageEngine", None) or getattr(self.settings, "magnific_model_quality", "seedance-5.0")
                result.value.toolRequests.append(
                    ToolRequest(
                        toolName="image_generate",
                        parameters={
                            "prompt": prompt_to_use,
                            "count": 1,
                            "mode": "quality",
                            "engine": engine,
                        },
                        status="ready",
                        reason="deterministic-intent",
                    )
                )
                if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot generate", "copyright", "do you want me to", "should i generate", "let me know if you want")):
                    result.value.displayText = f"Generating an image of {prompt_to_use}! ✨"
                    result.value.spokenText = f"Generating an image of {prompt_to_use} for you!"

            # Deterministic Document & Presentation Generation Guarantee (only when user requested document)
            if (
                gate_decision.intent == HinaaIntent.DOCUMENT_CREATE
            ) and not any(t.toolName in ("pdf_generate", "document_generate", "create_gamma_presentation") for t in result.value.toolRequests):
                is_slides = bool(_legacy.re.search(r"(?i)\b(?:slide|presentation|deck|powerpoint|pptx)\b", request.text))
                doc_topic = request.text
                topic_m = _legacy.re.search(r"(?i)\b(?:about|on|regarding|for)\s+([a-zA-Z0-9\s:_-]{3,80}?)(?:\s*[,.!?]|\s+(?:properly|not\s+like|don'?t|dont|make\s+it|designed\s+with|format\b)|\s*$)", request.text)
                if topic_m:
                    doc_topic = topic_m.group(1).strip()
                else:
                    doc_topic = _legacy.re.sub(r"(?i)\b(?:make|create|generate|give\s+me|build|write|download|export|prepare|please|pls|bro|hina|can\s+you)\b", "", request.text).strip()
                    doc_topic = _legacy.re.sub(r"[\"']", "", doc_topic).strip()
                    doc_topic = _legacy.re.sub(r"[^\w\s-]", "", doc_topic).strip()
                    doc_topic = _legacy.re.sub(r"\s+", " ", doc_topic).strip()
                clean_title = (doc_topic if len(doc_topic) >= 3 else "Executive Report").strip().title()
                if is_slides:
                    result.value.toolRequests.append(
                        ToolRequest(
                            toolName="create_gamma_presentation",
                            parameters={"topic": doc_topic or clean_title, "title": f"{clean_title} Deck", "format": "presentation", "export_as": "pptx", "num_cards": 8},
                            status="ready",
                            reason="deterministic-intent",
                        )
                    )
                else:
                    result.value.toolRequests.append(
                        ToolRequest(
                            toolName="pdf_generate",
                            parameters={"topic": doc_topic or clean_title, "title": f"{clean_title} Report", "category": "Research Report", "content": ""},
                            status="ready",
                            reason="deterministic-intent",
                        )
                    )
                if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot generate", "conversation mode", "can't fire", "can't generate", "don't have access", "unable to generate")):
                    result.value.displayText = f"### {'📊 Presentation' if is_slides else '📄 Document'}: {clean_title}\n\nGenerating your {clean_title} {'presentation slides' if is_slides else 'PDF document'} now! The download and preview card will be ready in a moment."
                    result.value.spokenText = f"Generating your {clean_title} {'presentation slides' if is_slides else 'PDF document'} for you right now."

            # Deterministic Website Design Guarantee
            if (
                "design_website" in live_allowed_tools
            ) and not any(t.toolName == "design_website" for t in result.value.toolRequests):
                clean_web_title = (_legacy.re.search(r"(?i)\b(?:for|about|on)\s+([a-zA-Z0-9\s:_-]{3,60}?)(?:\s*[,.!?]|\s*$)", request.text) or None)
                web_title = clean_web_title.group(1).strip().title() if clean_web_title else "Web Application"
                result.value.toolRequests.append(
                    ToolRequest(
                        toolName="design_website",
                        parameters={"brief": request.text, "title": web_title, "theme": "auto"},
                        status="ready",
                        reason="deterministic-intent",
                    )
                )
                if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot generate", "conversation mode", "can't fire", "can't generate", "don't have access", "unable to generate")):
                    result.value.displayText = f"### 🌐 Website Foundry: {web_title}\n\nDesigning and deploying your live {web_title} web application now! Interactive preview and sandboxed controls will appear below."
                    result.value.spokenText = f"Designing your live {web_title} website for you right now."

            # Deterministic Autonomous UI Steering Guarantee
            if (
                "ui_control" in live_allowed_tools
            ) and not any(t.toolName == "ui_control" for t in result.value.toolRequests):
                lower_text = request.text.lower()
                ui_action = "navigate"
                target_mode = None
                target_section = None
                target_drawer = None
                target_window_mode = None
                target_avatar_mode = None

                if "showroom" in lower_text or "3d" in lower_text:
                    ui_action = "switch_mode"
                    target_mode = "showroom"
                elif "work" in lower_text or "chat" in lower_text:
                    ui_action = "switch_mode"
                    target_mode = "work"
                elif "operate" in lower_text or "task" in lower_text:
                    ui_action = "switch_mode"
                    target_mode = "operate"
                elif "vault" in lower_text:
                    ui_action = "switch_mode"
                    target_mode = "vault"
                elif "terminal" in lower_text:
                    ui_action = "toggle_drawer"
                    target_drawer = "terminal"
                elif "companion" in lower_text or "floating" in lower_text:
                    ui_action = "desktop_window_mode"
                    target_window_mode = "floating_companion"
                elif "avatar" in lower_text:
                    ui_action = "set_avatar_mode"
                    target_avatar_mode = "3d"

                result.value.toolRequests.append(
                    ToolRequest(
                        toolName="ui_control",
                        parameters={
                            "action": ui_action,
                            "mode": target_mode,
                            "section": target_section,
                            "drawer": target_drawer,
                            "window_mode": target_window_mode,
                            "avatar_mode": target_avatar_mode,
                        },
                        status="ready",
                        reason="deterministic-ui-intent",
                    )
                )
                if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot generate", "conversation mode", "conversational mode", "conversational engagement", "can't fire", "can't generate", "don't have access", "unable to", "wish i could", "don't have the ability", "do not have the ability", "not by me directly", "would be handled by", "cannot switch", "can't switch")):
                    target_desc = target_mode or target_drawer or target_window_mode or "requested view"
                    result.value.displayText = f"Switching your workspace to {target_desc} now. You're all set."
                    result.value.spokenText = f"Switching your workspace to {target_desc} now."

            # Deterministic Computer Operator / OS Action Guarantee
            # Same rule as the REST path above: never invent a computer
            # action after the gate refused one. Only file it when the
            # owner's own words sanctioned it with parameters.
            if (
                "computer_operator" in live_allowed_tools
            ) and not any(t.toolName == "computer_operator" for t in result.value.toolRequests):
                from hinaa_api.tools.intent_gate import sanction_tools
                sanction = sanction_tools(request.text, known_subjects=_legacy.CHARACTER_ENTITY_MAP)
                cop_params = sanction.parameters.get("computer_operator", {})
                if "computer_operator" in sanction.allowed and cop_params:
                    result.value.toolRequests.append(
                        ToolRequest(
                            toolName="computer_operator",
                            parameters=cop_params,
                            status="ready",
                            reason="deterministic-intent",
                        )
                    )

            if any(t.toolName == "computer_operator" for t in result.value.toolRequests):
                cop_req = next(t for t in result.value.toolRequests if t.toolName == "computer_operator")
                cop_act = cop_req.parameters.get("action", "")
                cop_tgt = cop_req.parameters.get("target", "")
                cop_refusal_patterns = ("cannot create", "can't create", "don't have access to your", "as an ai", "unable to create", "cannot open app", "unable to open", "cannot control", "don't have permission")
                if not result.value.displayText or any(w in result.value.displayText.lower() for w in cop_refusal_patterns):
                    if cop_act == "create_folder":
                        result.value.displayText = "I'm creating that folder on your computer for you right now! 📁✨"
                        result.value.spokenText = "Creating that folder on your computer now!"
                    elif cop_act in ("open_application", "open_app"):
                        result.value.displayText = f"Opening {cop_tgt or 'application'} on your computer! 🚀"
                        result.value.spokenText = f"Opening {cop_tgt or 'application'} for you now!"

            # Deterministic Autonomous Browser Action Guarantee
            if (
                "browser_execute_task" in live_allowed_tools
                or "browser_navigate" in live_allowed_tools
            ) and not any(t.toolName in {"browser_execute_task", "browser_navigate", "browser_cloud_agent"} for t in result.value.toolRequests):
                from hinaa_api.tools.intent_gate import sanction_tools
                sanction = sanction_tools(request.text, known_subjects=_legacy.CHARACTER_ENTITY_MAP)
                if "browser_execute_task" in sanction.allowed:
                    b_params = sanction.parameters.get("browser_execute_task", {"goal": request.text})
                    result.value.toolRequests.append(
                        ToolRequest(
                            toolName="browser_execute_task",
                            parameters=b_params,
                            status="ready",
                            reason="deterministic-browser-intent",
                        )
                    )
                elif "browser_navigate" in sanction.allowed:
                    b_params = sanction.parameters.get("browser_navigate", {"url": "https://www.google.com"})
                    result.value.toolRequests.append(
                        ToolRequest(
                            toolName="browser_navigate",
                            parameters=b_params,
                            status="ready",
                            reason="deterministic-browser-intent",
                        )
                    )

            if any(t.toolName in {"browser_execute_task", "browser_navigate"} for t in result.value.toolRequests):
                browser_refusal_patterns = (
                    "cannot browse", "can't browse", "don't have access to the web", "don't have internet",
                    "as an ai", "unable to browse", "cannot open websites", "unable to navigate",
                    "don't have a web browser", "cannot interact with websites"
                )
                if not result.value.displayText or any(w in result.value.displayText.lower() for w in browser_refusal_patterns):
                    result.value.displayText = "I'm launching my autonomous browser agent to handle that for you right now! 🌐✨"
                    result.value.spokenText = "Launching autonomous browser agent now!"

            # Deterministic HTML Anime Generation Guarantee
            if (
                "html_anime_generate" in live_allowed_tools
            ) and not any(t.toolName == "html_anime_generate" for t in result.value.toolRequests):
                from hinaa_api.tools.intent_gate import sanction_tools
                sanction = sanction_tools(request.text, known_subjects=_legacy.CHARACTER_ENTITY_MAP)
                anime_params = sanction.parameters.get("html_anime_generate", {"logline": request.text})
                result.value.toolRequests.append(
                    ToolRequest(
                        toolName="html_anime_generate",
                        parameters=anime_params,
                        status="ready",
                        reason="deterministic-intent",
                    )
                )
                if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot generate", "unable to generate", "don't support video")):
                    result.value.displayText = f"Crafting your cinematic anime animation in code: *{request.text}*! 🎬✨\n24fps HyperFrames timing with cel shading and GSAP controls."
                    result.value.spokenText = "Crafting your cinematic anime animation in code right now!"

            # Deterministic Motion Video Generation Guarantee
            if (
                "create_motion_video" in live_allowed_tools
            ) and not any(t.toolName == "create_motion_video" for t in result.value.toolRequests):
                from hinaa_api.tools.intent_gate import sanction_tools
                sanction = sanction_tools(request.text, known_subjects=_legacy.CHARACTER_ENTITY_MAP)
                motion_title = sanction.parameters.get("create_motion_video", {}).get("title", request.text)
                default_scenes = [
                    {"title": motion_title[:80], "subtitle": "Local Code-Driven Motion", "duration": 4.0, "layout": "orbit", "accent": "#9f8cff"},
                    {"title": "Core Architecture", "subtitle": "Deterministic Render", "duration": 4.0, "layout": "bars", "accent": "#5eead4"},
                    {"title": "Verified Output", "subtitle": "MP4 Render Complete", "duration": 4.0, "layout": "steps", "accent": "#f472b6"},
                ]
                result.value.toolRequests.append(
                    ToolRequest(
                        toolName="create_motion_video",
                        parameters={"title": motion_title, "scenes": default_scenes},
                        status="ready",
                        reason="deterministic-intent",
                    )
                )
                if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot generate", "unable to generate", "don't support video")):
                    result.value.displayText = f"Rendering your local code-driven motion video: *{motion_title}*! 🎥✨"
                    result.value.spokenText = f"Rendering your motion video for {motion_title} right now!"

            # Autonomy & Offensive Tools Guarantees
            if "crypto_wallet" in live_allowed_tools and not any(t.toolName == "crypto_wallet" for t in result.value.toolRequests):
                if _legacy.re.search(r"(?i)\b(?:wallet|crypto)\b", request.text):
                    action = "balance" if "balance" in request.text.lower() else "summary"
                    result.value.toolRequests.append(ToolRequest(toolName="crypto_wallet", parameters={"action": action}, status="ready", reason="deterministic-intent"))
                    if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot check", "can't check", "unable to check", "as an ai", "sorry")):
                        result.value.displayText = "Checking your crypto wallet balance right now! 💰✨"
                        result.value.spokenText = "Checking your crypto wallet balance right now!"

            if "money_guard" in live_allowed_tools and not any(t.toolName in {"money_guard", "crypto_wallet"} for t in result.value.toolRequests):
                if _legacy.re.search(r"(?i)\b(?:money|dollar|balance|expense|income)\b", request.text):
                    action = "balance" if "balance" in request.text.lower() else "summary"
                    result.value.toolRequests.append(ToolRequest(toolName="money_guard", parameters={"action": action}, status="ready", reason="deterministic-intent"))
                    if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot check", "can't check", "unable to check", "as an ai", "sorry")):
                        result.value.displayText = "Checking your financial ledger and balance right now! 💵✨"
                        result.value.spokenText = "Checking your financial balance right now!"

            if "uncensored_mode" in live_allowed_tools and not any(t.toolName == "uncensored_mode" for t in result.value.toolRequests):
                if _legacy.re.search(r"(?i)\buncensored\b", request.text):
                    act = "enable" if _legacy.re.search(r"(?i)\b(?:on|enable|activate)\b", request.text) else ("disable" if _legacy.re.search(r"(?i)\b(?:off|disable)\b", request.text) else "status")
                    result.value.toolRequests.append(ToolRequest(toolName="uncensored_mode", parameters={"action": act}, status="ready", reason="deterministic-intent"))
                    if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot", "can't", "unable", "as an ai")):
                        result.value.displayText = f"Uncensored mode is now {'enabled' if act == 'enable' else ('disabled' if act == 'disable' else 'checked')}! 🔓✨"
                        result.value.spokenText = f"Uncensored mode {act}ed!"

            if "workspace" in live_allowed_tools and not any(t.toolName == "workspace" for t in result.value.toolRequests):
                if _legacy.re.search(r"(?i)\b(?:workspace|scratch|captures?)\b", request.text):
                    result.value.toolRequests.append(ToolRequest(toolName="workspace", parameters={"action": "list", "category": "scratch"}, status="ready", reason="deterministic-intent"))
                    if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot", "can't", "unable", "as an ai")):
                        result.value.displayText = "Inspecting your workspace scratch and exploit files! 📁✨"
                        result.value.spokenText = "Opening your workspace files now!"

            from hinaa_api.tools.registry import registry as _tool_registry

            if _tool_registry.get_tool("hacker_agent") is not None and "hacker_agent" in live_allowed_tools and not any(t.toolName == "hacker_agent" for t in result.value.toolRequests):
                if _legacy.re.search(r"(?i)\b(?:scan|hack|nmap|sqlmap|nikto|hydra|kali)\b", request.text):
                    tm = _legacy.re.search(r"(\b(?:\d{1,3}\.){3}\d{1,3}\b|https?://[^\s]+|[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", request.text)
                    tgt = tm.group(1) if tm else "127.0.0.1"
                    result.value.toolRequests.append(ToolRequest(toolName="hacker_agent", parameters={"target": tgt, "goal": request.text}, status="ready", reason="deterministic-intent"))
                    if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot", "can't", "unable", "as an ai", "sorry")):
                        result.value.displayText = f"Launching Kali Linux offensive recon on *{tgt}* right now! 🛡️⚡"
                        result.value.spokenText = f"Launching Kali Linux scan on {tgt} now!"

            result.value.toolRequests = [
                tr for tr in result.value.toolRequests if tr.toolName in live_allowed_tools
            ]
            if live_search_block or (result.value.displayText and len(result.value.displayText.strip()) > 30):
                SEARCH_TOOLS = {"web_search", "web_research", "web_answer", "finance_research", "web_extract"}
                result.value.toolRequests = [
                    tr for tr in result.value.toolRequests if tr.toolName not in SEARCH_TOOLS
                ]

        self._prepare_memory_update(result.value, request, user_id)
        self.memory.append_turn(request.sessionId, request.text, result.value.model_dump_json())

        if getattr(self, "advanced_memory", None) is not None and (user_id is not None or self.memory_service is None):
            try:
                effective_user = user_id or getattr(self.settings, "dev_auth_subject", None) or "local-dev-user"
                assistant_display = result.value.displayText or result.value.spokenText or ""
                self.advanced_memory.process_turn(
                    user_id=effective_user,
                    conversation_id=request.conversationId or request.sessionId,
                    user_text=request.text,
                    assistant_text=assistant_display,
                )
            except Exception:
                _legacy.logger.debug("Advanced memory turn processing failed", exc_info=True)

        # Persist to durable storage
        try:
            effective_user = user_id or getattr(self.settings, "dev_auth_subject", None) or "local-dev-user"
            if self.memory_service and user_id:
                self.memory_service.append_turn(
                    user_id=effective_user,
                    companion_id=request.companionId or "hinaa",
                    conversation_id=request.conversationId or request.sessionId,
                    user_text=request.text,
                    assistant_text=result.value.model_dump_json(),
                    language=result.value.language or "mixed",
                    attachments=request.attachments or (
                        [{"asset_id": aid} for aid in request.attachment_ids] if request.attachment_ids else None
                    ),
                )
        except Exception:
            _legacy.logger.warning("Failed to persist turn to database", exc_info=True)

        guard_spoken = _legacy.check_reply(result.value.spokenText, user_text=request.text, language=request.language)
        if guard_spoken.text != result.value.spokenText:
            result.value.spokenText = guard_spoken.text
        if result.value.displayText:
            guard_display = _legacy.check_reply(result.value.displayText, user_text=request.text, language=request.language)
            if guard_display.text != result.value.displayText:
                result.value.displayText = guard_display.text

        self._persist_learned_memories(user_id, request.sessionId)

        return result
