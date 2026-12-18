"""ConversationService domain methods; public exports remain at hinaa_api.services."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.services")

class Streaming:
    async def stream_turn(
        self, request: _legacy.TurnRequest, correlation_id: str, *, user_id: str | None = None
    ) -> _legacy.AsyncIterator[bytes]:
        import uuid
        start_time = _legacy.time.time()
        # Before any event: a turn on someone else's session/conversation fails
        # whole, it does not stream a partial reply built from their history.
        self.assert_conversation_access(request, user_id)
        yield self._event("thinking", {"correlationId": correlation_id})
        yield self._event("run.started", {
            "runId": correlation_id,
            "providerMode": request.providerMode,
            "brainModel": request.brainModel,
            "imageEngine": request.imageEngine,
            "voiceEngine": request.voiceEngine,
        })
        yield self._event("planning.started", {
            "step": 1,
            "description": "Analyzing context & synthesizing plan",
            "correlationId": correlation_id,
        })

        # True token-by-token streaming and live research event dispatch.
        # Provider deltas and real-time research events are relayed onto the
        # wire the instant they are produced instead of waiting for the whole
        # plan, so the interface reveals web search animations and text continuously.
        queue: _legacy.asyncio.Queue[tuple[str, _legacy.Any] | None] = _legacy.asyncio.Queue()
        # A delta is not a word boundary: `$\text{CO` can arrive as one chunk and
        # `_2}$` as the next. The guard already converted the final text, so the
        # stream holds a trailing open construct back until it resolves, which
        # keeps the typed-out bubble identical to what lands in it.
        notation_stream = _legacy.MathNotationStream()
        # Decided from his words, before the brain speaks, by the same sanction
        # that files the call below: on a turn already building the page, a
        # document typed into the reply is machinery, and the client paints
        # whatever reaches the wire. Prose either side of it still streams.
        from hinaa_api.providers.display_stream_decoder import PageSourceGuard
        from hinaa_api.tools.intent_gate import page_will_be_built, document_will_be_built

        page_active = page_will_be_built(request.text)
        doc_active = document_will_be_built(request.text)
        page_guard = (
            PageSourceGuard(stop_on_document_code=doc_active)
            if (page_active or doc_active)
            else None
        )

        async def emit_delta(delta: str) -> None:
            if page_guard is not None:
                delta = page_guard.feed(delta)
                if not delta:
                    return
            safe = notation_stream.feed(delta)
            if safe:
                await queue.put(("delta", safe))

        async def emit_event(name: str, payload: dict[str, _legacy.Any]) -> None:
            await queue.put(("event", (name, payload)))

        emitted: list[str] = []
        delta_sequence = 0

        def _make_delta_event(delta_text: str, seg_id: int = 0) -> bytes:
            nonlocal delta_sequence
            ev = self._event(
                "text.delta",
                {
                    "delta": delta_text,
                    "streamId": correlation_id,
                    "segmentId": seg_id,
                    "sequence": delta_sequence,
                },
            )
            delta_sequence += 1
            return ev

        # Instant-action path: when his sentence fully specifies the work --
        # "open netflix", "run X in the terminal", "remind me at 6", "build a
        # site for my gym" -- the gate files the same call the slow path would
        # and then replaces the brain's 20-45 second monologue with the action
        # confirmation anyway. Acting immediately turns that wait into an
        # instant answer, and she speaks while the tool runs. A question mark
        # keeps the brain: he asked something, so action alone is not the reply.
        # State-bound tools stay on the slow path: image_generate binds its
        # reference asset from conversation state inside create_live_plan, and
        # an instant filing would lose the picture he pointed at.
        from hinaa_api.prompts.performance import build_plan_from_text
        from hinaa_api.tools.intent_gate import gate_tool_requests

        _INSTANT_ACTION_TOOLS = frozenset({
            "computer_operator",
            "terminal_hands",
            "reminder.create",
            "youtube_playback_request",
            "ui_control",
            "design_website",
            "browser_navigate",
            "browser_execute_task",
            "browser_press_key",
            "browser_scroll",
        })
        instant_requests, _, _instant_sanction = gate_tool_requests(
            request.text, [], known_subjects=_legacy.CHARACTER_ENTITY_MAP
        )
        instant_ready = False
        if (
            instant_requests
            and "?" not in request.text
            and all(getattr(req, "reason", None) == "deterministic-intent" for req in instant_requests)
            and all(req.toolName in _INSTANT_ACTION_TOOLS for req in instant_requests)
        ):
            # The instant path used to return while a full create_live_plan task
            # (started above it) ran on, unowned: an LLM call nobody awaited, and
            # the only thing that actually scheduled "remind me ..." reminders.
            # No task exists on this path now. Its server-side effect (the
            # reminder row) and the turn's persistence happen here, before the
            # first event, so they do not depend on the client staying connected.
            try:
                instant_requests = self._commit_instant_actions(request, list(instant_requests), user_id=user_id)
                instant_ready = True
            except Exception:
                _legacy.logger.warning("Instant action could not be committed; taking the full turn path", exc_info=True)
        if instant_ready:
            confirmation = " ".join(self._action_confirmation(req) for req in instant_requests)
            instant_plan = build_plan_from_text(
                text=confirmation,
                companion_id=request.companionId or "hinaa",
                language=getattr(request, "language", None) or "en-US",
                depth="conversational",
            )
            instant_plan.toolRequests = list(instant_requests)
            self._persist_instant_turn(request, instant_plan, user_id=user_id)
            yield _make_delta_event(confirmation)
            instant_elapsed_ms = int((_legacy.time.time() - start_time) * 1000)
            yield self._event("planning.completed", {
                "step": 1,
                "durationMs": instant_elapsed_ms,
                "correlationId": correlation_id,
            })
            instant_total = len(instant_requests)
            for idx, tool_req in enumerate(instant_requests, 1):
                tool_run_id = str(uuid.uuid4())
                yield self._event("tool.started", {
                    "toolRunId": tool_run_id,
                    "toolName": tool_req.toolName,
                    "step": idx,
                    "totalSteps": instant_total,
                    "parameters": tool_req.parameters,
                    "correlationId": correlation_id,
                })
                yield self._event("tool.progress", {
                    "toolRunId": tool_run_id,
                    "toolName": tool_req.toolName,
                    "message": f"Processing {tool_req.toolName}...",
                })
                yield self._event("tool.proposed", {
                    "toolRunId": tool_run_id,
                    "toolName": tool_req.toolName,
                    "parameters": tool_req.parameters,
                    "correlationId": correlation_id,
                })
                yield self._event("tool.completed", {
                    "toolRunId": tool_run_id,
                    "toolName": tool_req.toolName,
                    "status": "ready",
                })
            yield self._event("plan", {
                "plan": instant_plan.model_dump(),
                "provider": "deterministic-intent",
            })
            yield self._event("usage", {"latencyMs": instant_elapsed_ms})
            yield self._event("run.completed", {
                "runId": correlation_id,
                "status": "completed",
                "latencyMs": instant_elapsed_ms,
                "totalDurationMs": int((_legacy.time.time() - start_time) * 1000),
            })
            return

        # Only the full path starts the brain, and the loop below awaits it.
        turn_task = _legacy.asyncio.create_task(
            self.create_live_plan(request, emit_delta, user_id=user_id, emit_event=emit_event)
        )

        # Slow providers report transport status only. Synthetic acknowledgements
        # must never enter the assistant text or trigger speech synthesis.
        ack_watchdog = _legacy.asyncio.create_task(_legacy.asyncio.sleep(_legacy._SILENCE_ACK_SECONDS))
        ack_retired = False

        try:
            while True:
                getter = _legacy.asyncio.create_task(queue.get())
                wait_set: set[_legacy.asyncio.Task[_legacy.Any]] = {getter, turn_task}
                if not ack_retired:
                    wait_set.add(ack_watchdog)
                done, _ = await _legacy.asyncio.wait(wait_set, return_when=_legacy.asyncio.FIRST_COMPLETED)
                if ack_watchdog in done and not ack_retired:
                    ack_retired = True
                    if not emitted:
                        yield self._event("provider.waiting", {"correlationId": correlation_id})
                    if getter not in done:
                        getter.cancel()
                        continue
                if getter in done:
                    if not ack_retired:
                        ack_retired = True
                        ack_watchdog.cancel()
                    item = getter.result()
                    if item is not None:
                        kind, data = item
                        if kind == "delta":
                            emitted.append(data)
                            yield _make_delta_event(data)
                        elif kind == "event":
                            event_name, payload = data
                            yield self._event(event_name, payload)
                    continue
                getter.cancel()
                ack_watchdog.cancel()
                # The turn finished; drain any deltas/events queued a beat earlier.
                while not queue.empty():
                    item = queue.get_nowait()
                    if item is not None:
                        kind, data = item
                        if kind == "delta":
                            emitted.append(data)
                            yield _make_delta_event(data)
                        elif kind == "event":
                            event_name, payload = data
                            yield self._event(event_name, payload)
                break
            # Anything still held back was never followed by a resolving delta;
            # ship it before the remainder comparison so it cannot be emitted twice.
            held_page = page_guard.flush() if page_guard is not None else ""
            if held_page:
                safe = notation_stream.feed(held_page)
                if safe:
                    emitted.append(safe)
                    yield _make_delta_event(safe)
            tail = notation_stream.flush()
            if tail:
                emitted.append(tail)
                yield _make_delta_event(tail)
            result = await turn_task
            # Guarantee full display text even if a provider finished without
            # streaming (or emitted a different final polish than its deltas).
            full_text = result.value.displayText or ""
            if page_guard is not None and page_guard.closed:
                from hinaa_api.providers.display_stream_decoder import drop_inlined_page_source, drop_inlined_document_code
                full_text = drop_inlined_document_code(drop_inlined_page_source(full_text))
            streamed_so_far = "".join(emitted)
            if not streamed_so_far and full_text:
                # Provider emitted no deltas at all during execution; yield full text once
                yield _make_delta_event(full_text)
            elif streamed_so_far and full_text:
                if full_text.startswith(streamed_so_far):
                    remainder = full_text[len(streamed_so_far):]
                    if remainder:
                        yield _make_delta_event(remainder)
                elif full_text.strip().startswith(streamed_so_far.strip()):
                    s_stripped = streamed_so_far.strip()
                    idx = full_text.find(s_stripped)
                    if idx != -1:
                        remainder = full_text[idx + len(s_stripped):]
                        if remainder:
                            yield _make_delta_event(remainder)
                elif full_text.strip() in streamed_so_far.strip():
                    # full_text is already fully present in what was streamed; never re-emit
                    pass
                elif streamed_so_far.strip().endswith(full_text.strip()[-min(len(full_text.strip()), 40):]):
                    # The tail was already streamed; never re-emit
                    pass
                elif len(streamed_so_far.strip()) >= 30:
                    # Substantial message was already streamed to the client in real-time.
                    # Never re-dump full_text when opening greetings/reflections diverged,
                    # eliminating duplicate response loops.
                    pass
                else:
                    import os
                    common = os.path.commonprefix([full_text, streamed_so_far])
                    remainder = full_text[len(common):] if len(common) > 0 else full_text
                    if remainder:
                        yield _make_delta_event(remainder)
        finally:
            ack_watchdog.cancel()
            if not turn_task.done():
                turn_task.cancel()

        plan_elapsed_ms = int((_legacy.time.time() - start_time) * 1000)
        yield self._event("planning.completed", {
            "step": 1,
            "durationMs": plan_elapsed_ms,
            "correlationId": correlation_id,
        })

        # Emit tool events for each tool request
        total_tools = len(result.value.toolRequests)
        for idx, tool_req in enumerate(result.value.toolRequests, 1):
            if tool_req.toolName in {"image_search", "web_search"} and isinstance(tool_req.parameters, dict):
                # Whatever planned this call, the vendor gets a subject rather
                # than the sentence he typed, and the card shows the same thing.
                from hinaa_api.media.search_intelligence import (
                    compiled_image_query_parameters,
                    compiled_web_query_parameters,
                )

                compile_query = (
                    compiled_image_query_parameters
                    if tool_req.toolName == "image_search"
                    else compiled_web_query_parameters
                )
                tool_req.parameters = compile_query(tool_req.parameters)
            tool_run_id = str(uuid.uuid4())
            yield self._event("tool.started", {
                "toolRunId": tool_run_id,
                "toolName": tool_req.toolName,
                "step": idx,
                "totalSteps": total_tools,
                "parameters": tool_req.parameters,
                "correlationId": correlation_id,
            })
            yield self._event("tool.progress", {
                "toolRunId": tool_run_id,
                "toolName": tool_req.toolName,
                "message": f"Processing {tool_req.toolName}...",
            })
            yield self._event("tool.proposed", {
                "toolRunId": tool_run_id,
                "toolName": tool_req.toolName,
                "parameters": tool_req.parameters,
                "correlationId": correlation_id,
            })
            yield self._event("tool.completed", {
                "toolRunId": tool_run_id,
                "toolName": tool_req.toolName,
                "status": "ready",
            })
        # Self-check before she speaks. The generator occasionally leaves its
        # own diagnostics in the text, or a fence it opened and never closed;
        # he should never read either. Repairs are conservative and logged.
        guard_spoken = _legacy.check_reply(
            result.value.spokenText, user_text=request.text, language=request.language
        )
        if guard_spoken.text != result.value.spokenText:
            result.value.spokenText = guard_spoken.text

        if result.value.displayText:
            guard_display = _legacy.check_reply(
                result.value.displayText, user_text=request.text, language=request.language
            )
            if guard_display.text != result.value.displayText:
                result.value.displayText = guard_display.text
        plan_payload: dict[str, object] = {
            "plan": result.value.model_dump(),
            "provider": result.provider,
        }
        if self.settings.prompt_debug_metadata:
            plan_payload["promptVersion"] = _legacy.PROMPT_VERSION
        yield self._event("plan", plan_payload)
        yield self._event("usage", {"latencyMs": result.latency_ms})
        yield self._event("run.completed", {
            "runId": correlation_id,
            "status": "completed",
            "latencyMs": result.latency_ms,
            "totalDurationMs": int((_legacy.time.time() - start_time) * 1000),
        })
    def _log_prompt_meta(
        self, session_id: str, fingerprint: str, mode: str, *, manifest_id: str | None = None
    ) -> None:
        # B2.1 §7: every model invocation carries a context_manifest_id trace.
        # A missing manifest_id on a production turn is a selection-bypass bug.
        _legacy.logger.info(
            "prompt_assembled",
            extra={
                "session_id": session_id,
                "prompt_version": _legacy.PROMPT_VERSION,
                "fingerprint": fingerprint,
                "interaction_mode": mode,
                "context_manifest_id": manifest_id,
            },
        )
    @staticmethod
    def _event(event_type: str, payload: dict[str, object]) -> bytes:
        return (_legacy.json.dumps({"type": event_type, **payload}, ensure_ascii=False) + "\n").encode()
