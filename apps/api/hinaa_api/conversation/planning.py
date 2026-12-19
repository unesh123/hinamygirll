"""ConversationService domain methods; public exports remain at hinaa_api.services."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.services")

class Planning:
    def _should_pre_search(self, text: str, d_state: _legacy.Any = None) -> bool:
        """True when the user query explicitly or implicitly asks for current/real-time facts."""
        if not text or len(text.strip()) < 4:
            return False
        lowered = text.strip().lower()

        # Suppress commands and generative tool requests
        if lowered.startswith(("/", "!", "\\")):
            return False
        if _legacy.re.search(r"^\s*(?:please\s+)?(?:can\s+you\s+)?(generate|create|make|draw|paint|sketch|build|write\s+(?:a|me|an)?\s*(?:code|script|doc|pdf|essay|story|poem))\b", lowered):
            return False
        # Suppress standalone persona/chit-chat queries with no substantive research subject
        if _legacy.re.search(r"^\s*(?:can\s+you\s+)?(?:who\s+are\s+you|what\s+is\s+your\s+name|do\s+you\s+love\s+me|tell\s+me\s+a\s+joke|say\s+something)\s*[!., ]*$", lowered):
            return False
        # Suppress greetings, check-ins, and personal relational queries when purely conversational
        is_substantive = bool(
            _legacy.re.search(
                r"\b(?:situation|politics|political|party|nepal|nepali|minister|government|election|crisis|leader|news|updates?|today|latest|current|what\s+is|who\s+is|why|how|present|status|stock|weather|score|price|release|event|fact)\b",
                lowered,
            )
        )
        if not is_substantive and _legacy.re.search(
            r"\b(how\s+are\s+you|how\s+are\s+you\s+doing|how\s+do\s+you\s+feel|how\'?s\s+it\s+going|"
            r"how\s+are\s+things|how\s+is\s+your\s+day|how\s+was\s+your\s+day|"
            r"are\s+you\s+there|can\s+you\s+hear\s+me|can\s+you\s+listen|"
            r"can\s+you\s+talk|can\s+you\s+speak|talk\s+in\s+english|talk\s+in\s+hindi|"
            r"kya\s+haal|kaise\s+ho|kaisi\s+ho|kya\s+kar\s+rahi\s+ho|suno\s+na|suno)\b",
            lowered,
        ):
            return False

        if _legacy.re.search(r"^(?:hi|hello|hey|yo|namaste|good\s+(?:morning|evening|afternoon|night)|k\s+cha|kasto\s+cha)(?:\s+(?:hina|hinaa|babe|bro|dear))?[!., ]*$", lowered):
            return False

        # CRITICAL: She must not Google herself.
        # "What is the current state of Hina?" contains "current", which the
        # temporal indicators below treat as a live-facts signal. The search then
        # returns anime characters named Hina, and because retrieved web context is
        # declared authoritative she answers about One Piece instead of her own
        # runtime. Questions about her are answered from MEASURED SELF STATE.
        _SELF_TOPIC = (
            r"(?:system|state|status|architecture|subsystem|capabilit\w*|memory|memories|"
            r"tool\w*|brain|model|provider|limit\w*|feature\w*|voice|ability|abilities|dashboard|well[- ]being|health)"
        )
        is_about_herself = bool(
            _legacy.re.search(rf"\b(?:your|her)\s+{_SELF_TOPIC}\b", lowered)
            or _legacy.re.search(rf"\bhinaa?'s\s+{_SELF_TOPIC}\b", lowered)
            or _legacy.re.search(rf"\b{_SELF_TOPIC}\s+of\s+hinaa?\b", lowered)
            or _legacy.re.search(r"\bhow\s+(?:do|does)\s+(?:you|she|hinaa?)\s+work\b", lowered)
            or _legacy.re.search(r"\bhow\s+are\s+you\b", lowered)
            or _legacy.re.search(r"\bhinaa?\b[^?.]{0,40}\bexplain\b", lowered)
        )
        if is_about_herself:
            _legacy.logger.info("Pre-search suppressed: the question is about her own runtime.")
            return False

        # CRITICAL: Referent-Before-Research Guard.
        # If the user utterance is anaphoric/pronoun-based ("tell me more details about her", "who is she",
        # "tell me about him") without a concrete named entity in this turn, AND dialogue state has NO
        # active entity or topic antecedent, we MUST NOT fire an ungrounded web search!
        try:
            from hinaa_api.dialogue_state import build_semantic_turn_frame
            frame = build_semantic_turn_frame(text, d_state)
            if not frame.referent_resolved:
                _legacy.logger.info("Pre-search suppressed: referent ungrounded for %r", text)
                return False
        except Exception:
            pass

        # Explicit search intent
        if _legacy.re.search(r"\b(search\s+(?:the\s+)?web|search\s+online|google|look\s+up\s+online|check\s+online|browse)\b", lowered):
            return True

        # Real-time / temporal indicators requiring up-to-date knowledge
        temporal_indicators = [
            r"\blatest\b",
            r"\bcurrent(?:ly)?\b",
            r"\bnews\b",
            r"\btoday(?:'s)?\b",
            r"\byesterday\b",
            r"\btonight\b",
            r"\bright\s+now\b",
            r"\bthis\s+(?:week|month|year)\b",
            r"\brecent(?:ly)?\b",
            r"\bbreaking\b",
            r"\bupdates?\b",
            r"\bsituation\b",
            r"\bdetails?\s+(?:about|on|of)\b",
            r"\binfo(?:rmation)?\s+(?:about|on|regarding)\b",
            r"\bwho\s+is\s+(?:the\s+)?(?:current|new|present)\b",
            r"\bwhat\s+(?:is|are)\s+the\s+(?:latest|current|recent)\b",
            r"\bwhat(?:'s|\s+is)\s+happening\b",
            r"\bwhat\s+happened\s+(?:today|recently|in\s+202[4-9])\b",
            r"\bweather\s+(?:in|for|today|forecast)\b",
            r"\blive\s+score\b",
            r"\bstock\s+price\b",
            r"\b202[5-9]\b",
        ]
        # Follow-up research queries when an active topic exists in dialogue state
        if d_state and getattr(d_state, "active_topic", None):
            active_top = getattr(d_state, "active_topic", "").strip()
            if active_top and active_top.lower() not in {"general", "chat", "anime", "image", "something"}:
                if _legacy.re.search(r"\b(?:tf|data|the\s+data|results?|details?|what\s+about|what\s+happened|who\s+won|who\s+is\s+winning|status|update|tell\s+more|continue|k\s+bhyo)\b", lowered):
                    return True

        try:
            from hinaa_api.intelligence.research_detector import ResearchNeedDetector
            needs_res, _ = ResearchNeedDetector.needs_research(text)
            if needs_res:
                return True
        except Exception:
            pass
        return any(_legacy.re.search(pat, lowered) for pat in temporal_indicators)
    def _extract_search_query(self, text: str, d_state: _legacy.Any = None) -> str:
        """Normalize user text to an effective search query with antecedent resolution."""
        lowered = text.strip().lower()
        if d_state and getattr(d_state, "active_topic", None):
            active_top = getattr(d_state, "active_topic", "").strip()
            if active_top and active_top.lower() not in {"general", "chat", "anime", "image", "something"}:
                if _legacy.re.search(r"^(?:tf(?:\s+is)?(?:\s+the)?\s+data|continue|tell\s+me|what\s+happened|what\s+about\s+it)\b", lowered):
                    return f"{active_top} latest news status updates"

        query = _legacy.re.sub(
            r"(?i)\b(?:(?:hey|hi|hello)\s+(?:hinaa?|dude|bro|babe|yaar)\b|"
            r"what'?s\s+up\b|"
            r"dude\b|"
            r"bro\b|"
            r"babe\b|"
            r"yaar\b|"
            r"i\s+(?:want|would\s+like)\s+to\s+(?:say\s+something|tell\s+you\s+something|ask(?:\s+you)?(?:\s+something)?)\b|"
            r"i\s+(?:like|want|need)\s+to\s+know\s+(?:about)?\b|"
            r"can\s+you\s+(?:tell\s+me|check|search|find)\b|"
            r"tell\s+me\s+(?:about)?\b)\s*[ ,!.:?-]*",
            " ",
            text.strip(),
        )
        query = _legacy.re.sub(
            r"(?i)^\s*(?:(?:hey\s+)?hinaa?\b|babe\b|bro\b|please\b|can\s+you\b|could\s+you\b|tell\s+me\b|check\b|search(?:\s+for)?\b|look\s+up\b|what\s+is\b|what\s+are\b|what's\b|find(?:\s+me)?\b|send(?:\s+me)?\b|show(?:\s+me)?\b|give(?:\s+me)?\b|fetch(?:\s+me)?\b|bring(?:\s+me)?\b|[ ,!.-])+",
            "",
            query.strip(),
        ).strip(" ?!.,;:")
        query = _legacy.re.sub(
            r"(?i)^\s*(?:some\s+|a\s+few\s+|any\s+)?(?:images?|pictures?|photos?|pics?|imgs?|wallpaper)?\s*(?:of|for|about|on)?\s*",
            "",
            query,
        ).strip(" ?!.,;:")
        # Strip trailing companion address names & conversational demands (e.g. "... Tell", "... batao")
        query = _legacy.re.sub(
            r"(?i)\s+(?:hina|hinaa|babe|bro|please|pls|tell|tell\s+me|batao|bata\s+de)$",
            "",
            query,
        ).strip(" ?!.,;:")
        # Strip conversational connective clauses in compound queries
        query = _legacy.re.sub(
            r"(?i)\b(?:what\'?s\s+the\s+(?:current|present)\s+situation\s+(?:about\s+it\s+)?(?:right\s+now|today)?|and\s+what\'?s\s+the\s+present\s+situation\s+of)\b",
            " ",
            query,
        )
        query = _legacy.re.sub(r"(?i)\b(?:it\s+is\s+going\s+to\s+have|and\s+it\'?s\s+having\s+to\s+heal)\b", " ", query)
        query = _legacy.re.sub(r"\s+", " ", query).strip(" .,!?:;-")

        # Resolve referential pronouns / anaphoric phrases using active dialogue state
        if d_state:
            topic = getattr(d_state, "active_topic", None)
            if not topic and getattr(d_state, "active_entities", None):
                for ent in d_state.active_entities:
                    if ent.get("name"):
                        topic = ent["name"]
                        break
            if topic and topic.strip().lower() not in {"anime", "image", "images", "general", "something", "chat"}:
                if _legacy.re.search(r"(?i)\b(?:about|of|on|regarding)\s+(?:it|this|that|her|him|them|those|these)\b", query):
                    query = _legacy.re.sub(r"(?i)\b(?:about|of|on|regarding)\s+(?:it|this|that|her|him|them|those|these)\b", f"about {topic}", query)
                elif _legacy.re.search(r"(?i)\b(?:those|these|that|this|the)\s+(?:anime|shows?|series|movies?|characters?|titles?|ones?|things?)\b", query):
                    query = _legacy.re.sub(r"(?i)\b(?:those|these|that|this|the)\s+(?:anime|shows?|series|movies?|characters?|titles?|ones?|things?)\b", topic, query)
                elif query.strip().lower() in {"it", "this", "that", "them", "those", "these", "her", "him", "details", "more details", "news", "those anime", "these anime", "anime", "send anime"}:
                    query = f"{topic} latest {query}".strip()
                elif _legacy.re.search(r"(?i)\b(?:data|the\s+data|results?|status|update)\b", query):
                    query = f"{topic} latest status news updates".strip()
        return query if len(query) >= 3 else text.strip()
    async def create_plan(
        self, request: _legacy.TurnRequest, *, user_id: str | None = None
    ) -> _legacy.ProviderResult[_legacy.AssistantTurnPlan]:
        from hinaa_api.models import ToolRequest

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


        allowed_tools = self._turn_tool_whitelist(request.text, gate_decision.intent, history=session_history)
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
                _legacy.logger.debug("Failed to extract goal/constraints in plan", exc_info=True)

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
        search_query = ""
        if (
            request.providerMode != "mock"
            and not _route_meta.get("skip_recent_working_context")
            and (self._should_pre_search(request.text, d_state=d_state) or gate_decision.intent == HinaaIntent.WEB_SEARCH)
        ):
            search_query = (
                gate_decision.arguments.get("query")
                if gate_decision.intent == HinaaIntent.WEB_SEARCH
                else None
            ) or self._extract_search_query(request.text, d_state=d_state)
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

            try:
                from hinaa_api.grounding.citations import EvidenceSource, CitationRenderer
                from datetime import datetime, timezone
                search_res = await _legacy.asyncio.wait_for(
                    self._prefetch_web_search({"query": search_query, "count": search_budget}),
                    timeout=15.0,
                )
                items = search_res.get("results") or search_res.get("sources") or []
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
                elif gate_decision.intent == HinaaIntent.WEB_SEARCH:
                    offline_text = "Search is offline: You.com key or API tunnel is not on production."
                    plan = _legacy.build_plan_from_text(
                        text=offline_text,
                        companion_id=request.companionId or "hinaa",
                        language=request.language or "en-US",
                        depth="conversational",
                    )
                    plan.displayText = offline_text
                    plan.spokenText = offline_text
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
            except _legacy.PaidSearchApprovalRequired:
                raise
            except Exception:
                _legacy.logger.debug("Pre-search grounding skipped or timed out", exc_info=True)
                if gate_decision.intent == HinaaIntent.WEB_SEARCH:
                    offline_text = "Search is offline: You.com key or API tunnel is not on production."
                    plan = _legacy.build_plan_from_text(
                        text=offline_text,
                        companion_id=request.companionId or "hinaa",
                        language=request.language or "en-US",
                        depth="conversational",
                    )
                    plan.displayText = offline_text
                    plan.spokenText = offline_text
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

        if d_state is not None:
            try:
                from hinaa_api.dialogue_state import build_dialogue_state_block
                dialogue_state_block = build_dialogue_state_block(d_state)
            except Exception:
                pass

        durable_memory = self._capture_turn_facts(request, user_id)
        history = self._turn_history(request, user_id=user_id)
        effective_user = user_id or getattr(self.settings, "dev_auth_subject", None) or "local-dev-user"
        approved = self._approved_blocks(user_id, request.text)
        session_memories = _legacy._dedupe_session_facts(
            self._session_learned_memories(request.sessionId, user_id), approved
        )
        live_search_block = self._with_nepal_facts(nepal_facts_block, live_search_block)
        # B2.1 §1 — canonical context selection BEFORE assembly. The compiler
        # (not the assembler/providers) decides which turns reach the model.
        route_decision, _route_meta = self._route_context_for_turn(request, user_id, d_state)
        history, selection_meta = self._compile_turn_context(
            request=request,
            history=history,
            approved=approved,
            session_memories=session_memories,
            dialogue_state_block=dialogue_state_block,
            live_search_block=live_search_block,
            decision=route_decision,
        )
        resolved_media = await self._resolve_turn_media(request)
        rag_context_block = ""
        if getattr(self, "rag_service", None) and self.rag_service.is_knowledge_seeking(request.text):
            try:
                rag_context_block = await self.rag_service.resolve_grounded_context(request.text, top_k=3)
            except Exception:
                try:
                    rag_context_block = self.rag_service.format_context_block(request.text, top_k=3)
                except Exception:
                    _legacy.logger.debug("RAG context formatting failed in create_plan", exc_info=True)

        from hinaa_api.prompts.skill_doctrine import doctrine_for_turn
        from hinaa_api.skills.loader import skill_block_for_turn
        skill_doctrine_block = doctrine_for_turn(
            request.text,
            is_voice=request.responseMode == "concise_voice",
        )

        prompt = _legacy.build_turn_prompt(
            request=request,
            history=history,
            settings=self.settings,
            interaction_mode="rest",
            session_memories=session_memories,
            approved_memory_blocks=approved,
            durable_memory=durable_memory,
            attachments=tuple(resolved_media),
            dialogue_state_block=dialogue_state_block,
            live_search_block=live_search_block,
            rag_context_block=rag_context_block,
            history_preselected=True,
            allowed_tools=allowed_tools,
            skill_doctrine_block=skill_doctrine_block,
            runtime_skill_block=(
                "" if request.responseMode == "concise_voice" else skill_block_for_turn(request.text)
            ),
        )
        self._log_prompt_meta(
            request.sessionId,
            prompt.fingerprint,
            "rest",
            manifest_id=selection_meta.get("manifest_id"),
        )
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
        # Use the configured LLM timeout for all providers. The old 2.5s was far
        # too short for mwapi.dev (which needs 3-8s cold) and caused constant
        # timeouts. HINAA_LLM_TIMEOUT_SECONDS=90 from .env.local applies here.
        primary_plan_timeout = max(self.settings.llm_timeout_seconds, 60.0 if request.providerMode == "ollama" else 0.0)
        # Same bench rule as the streaming path: a brain whose gateway hangs
        # must not be paid another full timeout of silence on every turn, and
        # a brain past cooloff proves recovery on a cheap probe budget.
        primary_bench_cooloff = self._primary_cooloff_remaining(request.providerMode)
        if not primary_bench_cooloff and self._primary_probing(request.providerMode) and request.providerMode != "ollama":
            primary_plan_timeout = min(primary_plan_timeout, 12.0)
        attempted_brain = request.providerMode
        fast_provider_id = None

        try:
            if primary_bench_cooloff:
                raise _legacy.HinaaError(
                    "PROVIDER_TIMEOUT",
                    f"Primary brain {request.providerMode} is benched for "
                    f"{primary_bench_cooloff:.0f}s after hanging on recent turns.",
                    503,
                    True,
                )
            async with _legacy.asyncio.timeout(primary_plan_timeout):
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
                # The router resolves aliases and allow-lists to a concrete model id,
                # so the instance — not the request — is the only honest source of
                # what went over the wire.
                served_model = getattr(provider, "model", "") or request.brainModel or ""
                resolved_provider = getattr(provider, "id", None) or resolved_provider
                resolved_model = served_model or resolved_model
                if fast_provider_id:
                    is_fallback = True
                    fallback_reason = (
                        f"Automatic casual-chat route from {requested_provider} "
                        f"to {resolved_provider}:{resolved_model}"
                    )
                result = await provider.create_plan(
                    request.text,
                    request.companionId,
                    request.language,
                    history,
                    prompt,
                )
                resolved_model = served_model or resolved_model
                self._record_brain_call(attempted_brain, ok=True, model=served_model)
                if request.providerMode == "mock" and self.cross_session_retriever and user_id:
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
        except (_legacy.HinaaError, TimeoutError, Exception) as raw_error:
            if isinstance(raw_error, TimeoutError):
                error = _legacy.HinaaError(
                    "PROVIDER_TIMEOUT",
                    f"Primary brain {request.providerMode} timed out after {primary_plan_timeout}s.",
                    504,
                    True,
                )
            elif isinstance(raw_error, _legacy.HinaaError):
                error = raw_error
            else:
                error = _legacy.HinaaError(
                    "PROVIDER_UNAVAILABLE",
                    str(raw_error) or "The selected brain could not complete this turn.",
                    503,
                    True,
                )

            # A benched brain was never tried; recording the skip as a fresh
            # failure would push its cooloff forward forever.
            if not primary_bench_cooloff:
                self._record_brain_call(attempted_brain, ok=False, error=error)

            auth_candidates = self._free_auth_fallback_modes(request, error)
            if ((request.brainModel or "").strip() or self._xkiro_auth_rejection(request, error)) and not auth_candidates:
                raise error

            if getattr(error, "code", None) == "SAFETY_REFUSAL":
                _legacy.logger.warning("Primary brain returned SAFETY_REFUSAL; raising without fallback or retry.")
                raise error

            retry_succeeded = False
            if fast_provider_id and error.code in {
                "PROVIDER_KEY_INVALID",
                "PROVIDER_UNAVAILABLE",
                "PROVIDER_RATE_LIMIT",
            }:
                # The fast brain (e.g. a deactivated key or schema failure) must
                # never fail the turn: negative-cache its key and retry
                # once with the configured reasoning brain.
                self._mark_fast_key_bad(fast_provider_id)
                _legacy.logger.warning(
                    "casual fast provider %s failed (%s); retrying with %s",
                    fast_provider_id,
                    error.code,
                    request.providerMode,
                )
                provider = self.router.llm(
                    request.providerMode, request.brainModel
                )
                attempted_brain = getattr(provider, "id", None) or request.providerMode
                served_model = getattr(provider, "model", "") or request.brainModel or ""
                resolved_provider = getattr(provider, "id", None) or resolved_provider
                resolved_model = served_model or resolved_model
                try:
                    async with _legacy.asyncio.timeout(primary_plan_timeout):
                        result = await provider.create_plan(
                            request.text,
                            request.companionId,
                            request.language,
                            history,
                            prompt,
                        )
                    resolved_model = served_model or resolved_model
                    self._record_brain_call(attempted_brain, ok=True, model=served_model)
                    resolved_provider = getattr(provider, "id", None) or requested_provider
                    is_fallback = True
                    fallback_reason = f"Automatic fast route failed ({error.code}); requested brain answered"
                    retry_succeeded = True
                except Exception as retry_err:
                    if isinstance(retry_err, _legacy.HinaaError):
                        error = retry_err
                    else:
                        error = _legacy.HinaaError("PROVIDER_UNAVAILABLE", str(retry_err), 503, True)
                    self._record_brain_call(attempted_brain, ok=False, error=error)

            if not retry_succeeded:
                if getattr(error, "code", None) == "SAFETY_REFUSAL":
                    _legacy.logger.warning("Provider returned SAFETY_REFUSAL; raising without fallback.")
                    raise error
                if auth_candidates or (self.settings.auto_fallback_enabled and error.code in _legacy.FALLBACK_ELIGIBLE_ERROR_CODES):
                    fallback_result = None
                    for fb_mode, fb_model in (auth_candidates or await self._fallback_candidate_modes(
                        request.providerMode, requires_vision=vision_required
                    )):
                        try:
                            _legacy.logger.info(
                                "Primary brain %s failed with %s; falling back to %s (%s)",
                                request.providerMode,
                                error.code,
                                fb_mode,
                                fb_model,
                            )
                            fb_brain = fb_mode
                            fb_provider = self.router.llm(fb_mode, fb_model)
                            fb_brain = getattr(fb_provider, "id", None) or fb_mode
                            async with _legacy.asyncio.timeout(max(45.0, primary_plan_timeout)):  # Enough for Gemini/other fallbacks
                                fallback_result = await fb_provider.create_plan(
                                    request.text,
                                    request.companionId,
                                    request.language,
                                    history,
                                    prompt,
                                )
                            self._record_brain_call(fb_brain, ok=True, model=fb_model or "")
                            _legacy.logger.info("Fallback to %s succeeded", fb_mode)
                            is_fallback = True
                            fallback_reason = f"Primary {request.providerMode} failed: {error.code}" + (" (HTTP 401; owner-declared free fallback)" if auth_candidates else "")
                            resolved_provider = fb_mode
                            resolved_model = getattr(fb_provider, "model", "") or fb_model
                            break
                        except Exception as fb_exc:
                            self._record_brain_call(fb_brain, ok=False, error=fb_exc)
                            _legacy.logger.warning("Fallback provider %s failed: %r", fb_mode, fb_exc)
                    if fallback_result is not None:
                        result = fallback_result
                    else:
                        if auth_candidates:
                            raise error
                        plan = _legacy.neutral_fallback_plan(
                            user_text=request.text,
                            companion_id=request.companionId,
                            language=request.language,
                            depth=prompt.response_depth,
                        )
                        result = _legacy.ProviderResult(plan, f"fallback:{_legacy.PROMPT_VERSION}", 0)
                        is_fallback = True
                        fallback_reason = f"Candidate fallbacks exhausted ({error.code}): neutral fallback engaged"
                        resolved_provider = "neutral_fallback"
                        resolved_model = None
                elif error.code == "MODEL_RESPONSE_INVALID":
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
                else:
                    raise error
        _legacy._apply_response_quality_guard(result.value, evidence_sources=grounded_sources, user_text=request.text, response_mode=getattr(request, "responseMode", None))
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

        if allowed_tools == ():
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
            if gate_decision.intent == HinaaIntent.WEB_SEARCH and not any(t.toolName in ("web_search", "web_answer", "web_research") for t in result.value.toolRequests):
                if not live_search_block:
                    result.value.toolRequests.append(
                        ToolRequest(
                            toolName="web_search",
                            parameters={"query": search_query or request.text},
                            status="ready",
                            reason="deterministic-intent",
                        )
                    )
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
                "design_website" in allowed_tools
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
                "ui_control" in allowed_tools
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
            # This runs AFTER _gate_tool_intents, so it must not re-invent a
            # call the gate just refused. Previously it appended a
            # computer_operator request whenever "computer_operator" was in
            # allowed_tools, defaulting to {"action": "create_folder",
            # "target": <the user's whole message>} when the sanction had no
            # parameters — so a complaint/question ("why are you
            # hallucinating...") became a Tier 3 computer action with the
            # complaint text as its target, failed the approval gate, and was
            # then announced as "I'm creating that folder...". Only file the
            # call when the owner's own words sanctioned it with parameters.
            if (
                "computer_operator" in allowed_tools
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
                "browser_execute_task" in allowed_tools
                or "browser_navigate" in allowed_tools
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
                "html_anime_generate" in allowed_tools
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
                "create_motion_video" in allowed_tools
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
            if "crypto_wallet" in allowed_tools and not any(t.toolName == "crypto_wallet" for t in result.value.toolRequests):
                if _legacy.re.search(r"(?i)\b(?:wallet|crypto)\b", request.text):
                    action = "balance" if "balance" in request.text.lower() else "summary"
                    result.value.toolRequests.append(ToolRequest(toolName="crypto_wallet", parameters={"action": action}, status="ready", reason="deterministic-intent"))
                    if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot check", "can't check", "unable to check", "as an ai", "sorry")):
                        result.value.displayText = "Checking your crypto wallet balance right now! 💰✨"
                        result.value.spokenText = "Checking your crypto wallet balance right now!"

            if "money_guard" in allowed_tools and not any(t.toolName in {"money_guard", "crypto_wallet"} for t in result.value.toolRequests):
                if _legacy.re.search(r"(?i)\b(?:money|dollar|balance|expense|income)\b", request.text):
                    action = "balance" if "balance" in request.text.lower() else "summary"
                    result.value.toolRequests.append(ToolRequest(toolName="money_guard", parameters={"action": action}, status="ready", reason="deterministic-intent"))
                    if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot check", "can't check", "unable to check", "as an ai", "sorry")):
                        result.value.displayText = "Checking your financial ledger and balance right now! 💵✨"
                        result.value.spokenText = "Checking your financial balance right now!"

            if "uncensored_mode" in allowed_tools and not any(t.toolName == "uncensored_mode" for t in result.value.toolRequests):
                if _legacy.re.search(r"(?i)\buncensored\b", request.text):
                    act = "enable" if _legacy.re.search(r"(?i)\b(?:on|enable|activate)\b", request.text) else ("disable" if _legacy.re.search(r"(?i)\b(?:off|disable)\b", request.text) else "status")
                    result.value.toolRequests.append(ToolRequest(toolName="uncensored_mode", parameters={"action": act}, status="ready", reason="deterministic-intent"))
                    if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot", "can't", "unable", "as an ai")):
                        result.value.displayText = f"Uncensored mode is now {'enabled' if act == 'enable' else ('disabled' if act == 'disable' else 'checked')}! 🔓✨"
                        result.value.spokenText = f"Uncensored mode {act}ed!"

            if "workspace" in allowed_tools and not any(t.toolName == "workspace" for t in result.value.toolRequests):
                if _legacy.re.search(r"(?i)\b(?:workspace|scratch|captures?)\b", request.text):
                    result.value.toolRequests.append(ToolRequest(toolName="workspace", parameters={"action": "list", "category": "scratch"}, status="ready", reason="deterministic-intent"))
                    if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot", "can't", "unable", "as an ai")):
                        result.value.displayText = "Inspecting your workspace scratch and exploit files! 📁✨"
                        result.value.spokenText = "Opening your workspace files now!"

            from hinaa_api.tools.registry import registry as _tool_registry

            if _tool_registry.get_tool("hacker_agent") is not None and "hacker_agent" in allowed_tools and not any(t.toolName == "hacker_agent" for t in result.value.toolRequests):
                if _legacy.re.search(r"(?i)\b(?:scan|hack|nmap|sqlmap|nikto|hydra|kali)\b", request.text):
                    tm = _legacy.re.search(r"(\b(?:\d{1,3}\.){3}\d{1,3}\b|https?://[^\s]+|[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", request.text)
                    tgt = tm.group(1) if tm else "127.0.0.1"
                    result.value.toolRequests.append(ToolRequest(toolName="hacker_agent", parameters={"target": tgt, "goal": request.text}, status="ready", reason="deterministic-intent"))
                    if not result.value.displayText or any(w in result.value.displayText.lower() for w in ("cannot", "can't", "unable", "as an ai", "sorry")):
                        result.value.displayText = f"Launching Kali Linux offensive recon on *{tgt}* right now! 🛡️⚡"
                        result.value.spokenText = f"Launching Kali Linux scan on {tgt} now!"

            result.value.toolRequests = [
                tr for tr in result.value.toolRequests if tr.toolName in allowed_tools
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

        # B2 summary tree (§17–§24): fold the finished turn into the open
        # episode. Incremental — only this turn's sequence is summarized.
        self._record_episode_turn(
            request=request,
            user_id=user_id,
            assistant_text=result.value.displayText or result.value.spokenText or "",
        )

        guard_spoken = _legacy.check_reply(result.value.spokenText, user_text=request.text, language=request.language)
        if guard_spoken.text != result.value.spokenText:
            result.value.spokenText = guard_spoken.text
        if result.value.displayText:
            guard_display = _legacy.check_reply(result.value.displayText, user_text=request.text, language=request.language)
            if guard_display.text != result.value.displayText:
                result.value.displayText = guard_display.text

        self._persist_learned_memories(user_id, request.sessionId)

        return result
