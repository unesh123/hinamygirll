"""ConversationService domain methods; public exports remain at hinaa_api.services."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.services")

class MemoryContext:
    async def _prefetch_web_search(self, parameters):
        """Automatic grounding cannot spend credits outside the approved run loop."""
        from hinaa_api.tools.search_policy import active_tool_settings, effective_search_provider
        if effective_search_provider(self.settings) != "free":
            raise _legacy.PaidSearchApprovalRequired()
        from hinaa_api.tools.browser import search_web
        token = active_tool_settings.set(self.settings)
        try:
            return await search_web(parameters)
        finally:
            active_tool_settings.reset(token)
    def _approved_blocks(self, user_id: str | None, query: str | None = None) -> tuple[str, ...]:
        """Durable approved memory blocks for this user, or () when not available."""
        if user_id is None or self.memory_service is None:
            return ()
        effective_user = user_id
        try:
            if query is not None and hasattr(self.memory_service, "retrieve"):
                return tuple(self.memory_service.retrieve(effective_user, query)["blocks"])
            return self.memory_service.approved_memory_blocks(effective_user)
        except Exception:
            # Unknown/disabled user must never break a conversation turn.
            return ()
    def _persist_learned_memories(self, user_id: str | None, session_id: str) -> None:
        """Push this session's self-learned facts into the durable store (best effort).

        Consent contract (ADR-007): the store logs a consent event per write, the
        user's memory toggle is enforced by ``remember()``, sensitive content is
        blocked by the store, and a store failure never fails the live turn.
        """
        if user_id is None or self.memory_service is None:
            return
        if hasattr(self.memory_service, "capture_turn"):
            return
        facts = self.memory.learned_memories(session_id)
        if not facts:
            return
        key = (user_id, session_id)
        persisted = self._persisted_facts.get(key)
        if persisted is None:
            persisted = set()
            self._persisted_facts[key] = persisted
            while len(self._persisted_facts) > 512:
                self._persisted_facts.popitem(last=False)
        else:
            self._persisted_facts.move_to_end(key)
        for fact in facts:
            if fact in persisted:
                continue
            try:
                self.memory_service.remember(
                    user_id,
                    fact,
                    category=_legacy._fact_category(fact),
                    # source_turn_ref column is String(80); session ids may be
                    # up to 80 chars, so bound the ref to never overflow on
                    # PostgreSQL (SQLite ignores length, Postgres does not).
                    source_turn_ref=f"session:{session_id[:60]}",
                    explicit=True,
                )
            except _legacy.HinaaError as error:
                # MEMORY_DISABLED / MEMORY_SENSITIVE_BLOCKED / MEMORY_INVALID:
                # durable memory is best-effort; the conversation continues.
                _legacy.logger.debug("durable memory persist skipped (%s): %r", error.code, fact)
                if error.code != "MEMORY_DISABLED":
                    # Content-level rejections will never succeed on retry;
                    # mark them attempted to avoid re-trying every turn. The
                    # disabled case is left retryable so re-enabling mid-session
                    # still picks up facts.
                    self._mark_persisted(user_id, session_id, fact)
                continue
            except Exception as error:  # pragma: no cover - defensive
                # Any store failure (DB outage, constraint, lock) must never
                # fail the live turn — the docstring guarantee.
                _legacy.logger.warning(
                    "durable memory persist failed unexpectedly (%s): %r",
                    type(error).__name__,
                    fact,
                )
                continue
            self._mark_persisted(user_id, session_id, fact)
    def _capture_turn_facts(self, request: _legacy.TurnRequest, user_id: str | None) -> bool:
        """Preflight memory availability; selected-model extraction runs post-reply."""
        if hasattr(self.memory_service, "capture_turn"):
            from hinaa_api.memory.model_extraction import permitted
            from hinaa_api.memory.extraction import is_casual
            if is_casual(request.text):
                return user_id is not None
            if not user_id or not permitted(request.text):
                return False
            from hinaa_api.memory.identity import lookup_user
            with self.memory_service._factory() as session:
                user = lookup_user(session, user_id)
                return bool(user and user.memory_enabled)
        # user_id is already the dev subject when dev auth is on, so None means an
        # unauthenticated caller; never file their facts under the owner's account.
        owner_id = user_id
        can_keep = user_id is not None and self.memory_service is not None
        try:
            self.memory.learn_from_message(request.sessionId, request.text)
            self._persist_learned_memories(owner_id, request.sessionId)
        except Exception:  # pragma: no cover - a memory failure must not cost the turn
            _legacy.logger.warning("Failed to capture facts from the incoming turn", exc_info=True)
        # Consolidation pass on every real turn: preference extraction with
        # conflict detection and temporal supersession ("I hate React" ->
        # "I like React now" retires the older fact). Best-effort — a
        # consolidation failure must never cost the live turn.
        if can_keep:
            try:
                from hinaa_api.cognitive.consolidation import DurableMemoryAdapter, MemoryConsolidator

                MemoryConsolidator.consolidate_turn(
                    user_id=owner_id,  # type: ignore[arg-type]
                    user_text=request.text,
                    assistant_text="",
                    memory_manager=DurableMemoryAdapter(self.memory_service),
                    conversation_id=f"session:{request.sessionId[:60]}",
                    # SessionMemory already owns identity/biographical facts;
                    # consolidation on this path exists for preference
                    # contradiction resolution, so keep its scope narrow.
                    preference_only=True,
                )
            except Exception:  # pragma: no cover - defensive
                _legacy.logger.debug("turn consolidation skipped", exc_info=True)
        return can_keep
    def _handle_continuity_promotions(self, user_id: str, convo_id: str | None, text: str) -> None:
        """Promote approved assets and project architecture facts to cross-session continuity."""
        from hinaa_api.memory.model_extraction import permitted
        if not permitted(text):
            return
        if hasattr(self.memory_service, "capture_turn"):
            from hinaa_api.memory.identity import lookup_user
            with self.memory_service._factory() as session:
                owner = lookup_user(session, user_id)
                if not owner or not owner.memory_enabled:
                    return
        # 1. Approved face/character reference (e.g. "My approved Hina face is IMG_24")
        face_match = _legacy.re.search(
            r"approved\s+(?:([A-Za-z0-9_]+)\s+)?face\s+(?:is\s+|:\s*)?([A-Za-z0-9_]+)",
            text,
            _legacy.re.IGNORECASE,
        ) or _legacy.re.search(
            r"\b([A-Za-z0-9_]+)\s+is\s+(?:my\s+)?approved\s+(?:([A-Za-z0-9_]+)\s+)?face",
            text,
            _legacy.re.IGNORECASE,
        )
        if face_match and self.promotion_service:
            entity = face_match.group(1) or "Hina"
            asset_id = face_match.group(2)
            try:
                self.promotion_service.promote_approved_asset(
                    user_id,
                    entity_name=entity.title(),
                    asset_id=asset_id,
                    conversation_id=convo_id,
                )
            except Exception:
                _legacy.logger.debug("Failed to promote approved face %s", asset_id, exc_info=True)

        # 2. Project architecture / database facts (e.g. "Nova project uses PostgreSQL.")
        proj_match = _legacy.re.search(
            r"\b([A-Za-z0-9_]+)\s+project\s+uses\s+([A-Za-z0-9_]+)",
            text,
            _legacy.re.IGNORECASE,
        ) or _legacy.re.search(
            r"\b([A-Za-z0-9_]+)\s+(?:stack|architecture|database|db)\s+(?:is|uses)\s+([A-Za-z0-9_]+)",
            text,
            _legacy.re.IGNORECASE,
        )
        if proj_match:
            p_name = proj_match.group(1)
            try:
                if self.memory_service and not hasattr(self.memory_service, "capture_turn"):
                    self.memory_service.remember(
                        user_id=user_id,
                        content=text.strip(),
                        category="project",
                        source_turn_ref=f"convo:{convo_id}" if convo_id else None,
                        explicit=True,
                    )
                if self.cross_session_retriever:
                    with self.cross_session_retriever._factory() as session:
                        from hinaa_api.persistence.orm import UserContinuityState
                        from sqlalchemy import select
                        import json
                        st = session.scalar(select(UserContinuityState).where(UserContinuityState.owner_id == user_id))
                        if not st:
                            st = UserContinuityState(owner_id=user_id)
                            session.add(st)
                            session.flush()
                        projs = []
                        try:
                            projs = json.loads(st.important_projects_json) if st.important_projects_json else []
                        except Exception:
                            pass
                        if p_name not in projs:
                            projs.append(p_name)
                            st.important_projects_json = json.dumps(projs)
                            session.commit()
            except Exception:
                _legacy.logger.debug("Failed to record project fact", exc_info=True)
    async def _nepal_facts_block(self, request: _legacy.TurnRequest) -> str:
        """Official NRB exchange rates when he asks about currency; '' otherwise or when NRB is unreachable."""
        if request.providerMode == "mock":
            return ""
        try:
            from hinaa_api.nepal_forex import nepal_forex_block

            return await _legacy.asyncio.wait_for(nepal_forex_block(request.text), timeout=8.0)
        except Exception:
            _legacy.logger.debug("NRB forex grounding skipped", exc_info=True)
            return ""
    @staticmethod
    def _with_nepal_facts(nepal_facts: str, live_search_block: str) -> str:
        # Official figures lead so they outrank conflicting search snippets.
        if not nepal_facts:
            return live_search_block
        return f"{nepal_facts}\n\n{live_search_block}" if live_search_block else nepal_facts
    def _session_learned_memories(self, session_id: str | None, user_id: str | None) -> list:
        """Facts learned in this session's RAM cache, under the same rules as
        the session history: never for a session bound to another user, and
        never for an unidentified caller while persistence is on."""
        if not session_id or self._session_owner_conflict(session_id, user_id):
            return []
        if user_id is None and self.memory_service is not None:
            return []
        if hasattr(self.memory_service, "retrieve"):
            return []
        return list(self.memory.learned_memories(session_id) or [])
    def _turn_history(self, request: _legacy.TurnRequest, user_id: str | None = None) -> list[tuple[str, str]]:
        """Conversation context for this turn.

        A client-sent history is authoritative, even when empty: regenerate and
        edit truncate the transcript, so stored turns must not leak back in.
        """
        if request.history is None:
            return self._resolve_session_history(request.sessionId, request.conversationId, user_id=user_id)
        return [
            (
                str(h.get("role") or "user"),
                _legacy.safe_extract_display_text(str(h.get("content") or h.get("text") or "")),
            )
            for h in request.history
            if isinstance(h, dict) and (h.get("content") or h.get("text"))
        ]
    def _session_identity(self, user_id: str | None) -> str | None:
        if user_id:
            return user_id
        return None if self.memory_service is None else self._ANONYMOUS_OWNER
    def _session_owner_conflict(self, session_id: str | None, user_id: str | None) -> bool:
        if not session_id:
            return False
        owner = self._session_owners.get(session_id)
        return owner is not None and owner != self._session_identity(user_id)
    def _bind_session_owner(self, session_id: str | None, user_id: str | None) -> None:
        identity = self._session_identity(user_id)
        if not session_id or not identity:
            return
        current = self._session_owners.get(session_id)
        if current is not None and current != identity:
            return  # first owner wins; never rebind a session to someone else
        self._session_owners[session_id] = identity
        self._session_owners.move_to_end(session_id)
        while len(self._session_owners) > self._SESSION_OWNER_LIMIT:
            self._session_owners.popitem(last=False)
    def assert_conversation_access(self, request: _legacy.TurnRequest, user_id: str | None) -> None:
        """Refuse a turn on a session or conversation that belongs to someone else.

        sessionId and conversationId are client-chosen strings. The in-process
        session cache (history and learned facts) is keyed by sessionId and the
        durable transcript by conversationId, so without this check a caller
        who names another user's id reads that user's history into their own
        prompt and appends to their transcript. The answer for "not yours" is
        the same 404 as for "does not exist", so ids cannot be probed.
        """
        not_found = _legacy.HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)
        if self._session_owner_conflict(request.sessionId, user_id):
            raise not_found
        if self.memory_service is not None and user_id:
            for cid in {request.conversationId or request.sessionId, request.sessionId}:
                try:
                    accessible = self.memory_service.conversation_accessible(user_id, cid)
                except Exception:
                    _legacy.logger.warning("Conversation ownership check failed", exc_info=True)
                    accessible = False
                if not accessible:
                    raise not_found
        self._bind_session_owner(request.sessionId, user_id)
    def _resolve_session_history(
        self,
        session_id: str | None,
        conversation_id: str | None,
        limit: int = 20,
        *,
        user_id: str | None = None,
    ) -> list[tuple[str, str]]:
        """Retrieve conversational history, falling back to persistent database when memory cache is cold.
        This guarantees zero session amnesia across reconnects or tab reloads.

        Both sources are scoped to ``user_id``: the session cache only when the
        session is not bound to another user, the database only for a
        conversation that user owns."""
        if self._session_owner_conflict(session_id, user_id):
            return []
        if user_id is None and self.memory_service is not None:
            # Persistence is on but the caller is unidentified. An anonymous
            # session can't be bound to an owner, so anyone naming the same
            # sessionId would read its cache. The shared cache stays available
            # only in persistence-disabled, single-user local mode.
            return []
        if session_id:
            try:
                self.memory.compact_if_needed(session_id, threshold_ratio=0.75)
            except Exception:
                pass
            cached = list(self.memory.context(session_id))
            if cached:
                return cached

        cid = conversation_id or session_id
        if not cid:
            return []

        factory = (
            getattr(self, "_session_factory", None)
            or (self.memory_service._factory if self.memory_service else None)
            or getattr(self, "session_factory", None)
        )
        if factory and user_id:
            try:
                from hinaa_api.memory import MemorySystem as MemoryService

                owner_scoped = (
                    self.memory_service
                    if self.memory_service is not None and self.memory_service._factory is factory
                    else MemoryService(factory)
                )
                turns = owner_scoped.owned_conversation_messages(user_id, cid, limit * 2)
                if turns and session_id:
                    from collections import deque
                    mem_bucket = self.memory._sessions.setdefault(
                        session_id, deque(maxlen=self.memory._turn_limit)
                    )
                    for r, c in turns:
                        if (r, c) not in mem_bucket:
                            mem_bucket.append((r, c))
                    self._bind_session_owner(session_id, user_id)
                return turns
            except Exception:
                _legacy.logger.debug("Failed to hydrate conversation history from db for %s", cid, exc_info=True)
        return []
    def _capture_memory_receipts(self, request, user_id):
        from hinaa_api.memory.model_extraction import permitted
        if not permitted(request.text):
            return []
        if not user_id or not hasattr(self.memory_service, "capture_turn"):
            return []
        from hinaa_api.memory.system import source_ref
        # Real selected-model extraction is authoritative; regex is its fallback,
        # not a prior write that a later empty extraction cannot retract.
        semantic = getattr(self.settings, "memory_llm_extraction_enabled", True) and (
            request.providerMode != "mock"
            or callable(getattr(self.router.mock_llm, "extract_memory_json", None))
        )
        if not semantic:
            self.memory_service.capture_turn(user_id, request.text, source_ref(request))
        return self.memory_service.turn_receipts(user_id, request)
    def _prepare_memory_update(self, plan, request, user_id):
        plan.memorySource = None
        plan.memoryChanges = self._capture_memory_receipts(request, user_id)
        if user_id and hasattr(self.memory_service, "post_reply"):
            plan.memorySource = self.memory_service.post_reply.prepare(user_id, request)

    async def _process_memory_after_reply(self, request, user_id, *, allow_model=True):
        from hinaa_api.memory.model_extraction import permitted
        if user_id and hasattr(self.memory_service, "post_reply") and permitted(request.text):
            from hinaa_api.memory.system import source_ref
            import hashlib
            token = hashlib.sha256(source_ref(request).encode()).hexdigest()
            prepared = self.memory_service.layers.get(user_id, "memory_job", token)
            # A provider failure never triggers another paid model call.
            await self.memory_service.post_reply.process(request=request, owner=user_id, router=self.router,
                allow_model=allow_model and prepared is not None)

    def _persist_instant_turn(
        self, request: _legacy.TurnRequest, plan: _legacy.AssistantTurnPlan, *, user_id: str | None
    ) -> None:
        """Record an instant turn the way create_live_plan records a full one."""
        self._prepare_memory_update(plan, request, user_id)
        plan_json = plan.model_dump_json()
        self.memory.append_turn(request.sessionId, request.text, plan_json)
        if self.memory_service and user_id:
            try:
                self.memory_service.append_turn(
                    user_id=user_id,
                    companion_id=request.companionId or "hinaa",
                    conversation_id=request.conversationId or request.sessionId,
                    user_text=request.text,
                    assistant_text=plan_json,
                    language=plan.language or "mixed",
                )
            except Exception:
                _legacy.logger.warning("Failed to persist instant turn to database", exc_info=True)
    def _durable_conversation_context(
        self,
        request: _legacy.TurnRequest,
        user_id: str | None,
    ) -> tuple[tuple[tuple[str, str], ...], list[str]]:
        history: list[tuple[str, str]] = []
        blocks: list[str] = []
        convo_id = request.conversationId or request.sessionId
        if not user_id or not self.memory_service or not convo_id:
            return tuple(history), blocks

        try:
            ctx = self.memory_service.recent_working_context(user_id, convo_id, limit=6)
            for msg in ctx.get("recentMessages", []):
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if role and content:
                    history.append((role, content))

            summary = ctx.get("rollingSummary") or {}
            entities = ctx.get("entities") or []
            goal = summary.get("current_goal") or ""
            ent_str = ", ".join(e.get("displayName", "") for e in entities if e.get("displayName"))
            blocks.append(f"conversation_state: goal={goal}; entities={ent_str}")
        except Exception:
            pass

        try:
            res = self.memory_service.resolve_reference_intent(user_id, convo_id, request.text)
            if res and res.get("hasReference"):
                target = (res.get("targetEntity") or {}).get("displayName") or ""
                asset = (res.get("targetAsset") or {}).get("asset_id") or ""
                intent = res.get("intent") or ""
                blocks.append(f"reference_resolution: intent={intent}; target={target}; asset={asset}")
        except Exception:
            pass

        return tuple(history), blocks
    def _route_context_for_turn(
        self,
        request: _legacy.TurnRequest,
        user_id: str | None,
        d_state: _legacy.Any = None,
    ) -> 'tuple[object, dict[str, _legacy.Any]]':
        """Phase B2 — route the turn and decide context behavior.

        Directive §39: trivial turns ("yes", "ok", "hey") route FAST — hot
        context only, no heavy historical/vector retrieval, low latency.
        Directive §37: every turn records a ContextManifest for the developer
        inspector; retrieval work performed is observable per-turn.
        Returns (RouteDecision, metadata) — callers use metadata to skip or
        trim expensive retrieval phases.
        """
        from hinaa_api.agent.context_profiles import ContextProfile

        active_goal = getattr(d_state, "active_goal", None) if d_state is not None else None
        decision = self.context_compiler.router.route(
            request.text or "",
            has_active_task=False,
            has_active_project=False,
            has_selected_asset=bool(getattr(d_state, "selected_asset", None)) if d_state is not None else False,
        )
        meta: dict[str, _legacy.Any] = {
            "profile": decision.profile.value,
            "domain": decision.domain,
            "routes": [r.value for r in decision.routes],
            "skip_recent_working_context": decision.profile is ContextProfile.FAST,
            "skip_history_ranking": False,
        }
        self._context_manifests.append(
            {
                "request_id": getattr(request, "requestId", None) or request.sessionId or "turn",
                "conversation_id": request.conversationId or request.sessionId,
                "profile": decision.profile.value,
                "routes": meta["routes"],
                "reason": decision.reason,
                "active_goal": getattr(active_goal, "goal", None),
            }
        )
        return decision, meta
    def _last_context_manifest(self) -> dict[str, _legacy.Any] | None:
        """Developer inspector hook (§37) — most recent turn routing record."""
        return self._context_manifests[-1] if self._context_manifests else None
    def _compile_turn_context(
        self,
        *,
        request: _legacy.TurnRequest,
        history: tuple[tuple[str, str], ...],
        approved: tuple[str, ...],
        session_memories: tuple[str, ...],
        dialogue_state_block: str,
        live_search_block: str,
        decision: _legacy.Any,
    ) -> 'tuple[tuple[tuple[str, str], ...], dict[str, _legacy.Any]]':
        """B2.1 — canonical context SELECTION for one chat turn (directive §1).

        The ContextCompiler decides WHAT history/memory/live state the model
        receives; assembly and providers only decide HOW it is serialized.

        Returns (selected_history, selection_meta). ``selected_history`` is the
        compiler-ranked, budgeted turn sequence that assembly renders verbatim
        (history_preselected=True) and providers consume without re-slicing.
        Every include decision is recorded in the turn's ContextManifest.
        """
        from hinaa_api.agent.compiler import estimate_tokens
        from hinaa_api.agent.context_items import ContextManifest, ManifestStatus
        from hinaa_api.agent.context_profiles import ContextProfile

        profile = decision.profile
        history_list = [
            {"role": role, "content": content}
            for role, content in history
        ]

        # Canonical selection — ContextCompiler is the single canonical authority (§1/§2/§11)
        # deciding what history, memories, live state, and external evidence reach the model.
        compiled = self.context_compiler.compile(
            system_identity="",  # system identity is owned by assembly layers
            user_query=request.text or "",
            history=history_list,
            memories=[
                {"id": f"sm_{i}", "content": m}
                for i, m in enumerate(session_memories)
            ],
            profile=profile,
            request_id=getattr(request, "requestId", None) or request.sessionId or "turn",
            conversation_id=request.conversationId or request.sessionId,
            dialogue_state=dialogue_state_block or "",
            live_search_evidence=[live_search_block] if live_search_block else None,
            approved_memories=approved,
            model_name=getattr(request, "brainModel", None),
            provider=getattr(request, "provider", None),
        )
        manifest = compiled.manifest
        assert manifest is not None

        # Compiler-selected conversation turns → the tuple assembly renders verbatim.
        selected: list[tuple[str, str]] = [
            (m.get("role", "user"), m.get("content", ""))
            for m in compiled.dialogue_messages
        ]

        # Serializing pre-selected history re-adds role prefixes and the
        # untrusted wrapper — reserve for them so the manifest stays honest.
        serialization_overhead = sum(
            estimate_tokens(f"{r}: {c}") + 8 for r, c in selected
        )
        manifest.token_estimate += serialization_overhead
        manifest.status = ManifestStatus.OK

        meta: dict[str, _legacy.Any] = {
            "manifest_id": manifest.manifest_id,
            "profile": manifest.profile,
            "selected_history_turns": len(selected),
            "selected_history_tokens": sum(estimate_tokens(c) for _, c in selected),
            "compile_ms": manifest.compile_ms,
            "dedup_dropped": manifest.dedup_dropped,
            "excluded_count": len(manifest.excluded_items),
        }

        # Record the full manifest for the developer inspector (§37).
        self._context_manifests.append(manifest.to_dict())
        return tuple(selected), meta
    def _record_episode_turn(
        self,
        *,
        request: _legacy.TurnRequest,
        user_id: str | None,
        assistant_text: str,
    ) -> None:
        """B2 §17–§22 — fold the finished turn into the persistent episode tree.

        Best-effort: episode summarization must never fail a chat turn.
        """
        if self.episode_summarizer is None:
            return
        convo_id = request.conversationId or request.sessionId
        try:
            seq = self._episode_turn_counters.get(convo_id, 0) + 1
            self._episode_turn_counters[convo_id] = seq
            # Keep the counter map bounded.
            if len(self._episode_turn_counters) > 2048:
                self._episode_turn_counters.popitem()
            boundary = self.episode_summarizer.detect_boundary(
                request.text or "",
                previous_turn_text=None,
                seconds_since_last_turn=None,
                current_episode_turns=0,
            )
            self.episode_summarizer.record_turn(
                conversation_id=convo_id,
                user_id=user_id,
                sequence=seq,
                user_text=request.text or "",
                assistant_text=assistant_text[:800],
                force_new_episode=boundary.new_episode,
                boundary_reason=boundary.reason,
            )
        except Exception:
            _legacy.logger.debug("Episode summarization skipped", exc_info=True)
