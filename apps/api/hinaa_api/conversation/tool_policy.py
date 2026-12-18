"""ConversationService domain methods; public exports remain at hinaa_api.services."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.services")

class ToolPolicy:
    def _turn_tool_whitelist(
        self,
        text: str,
        gate_intent,
        history: list[tuple[str, str]] | None = None,
    ) -> tuple[str, ...]:
        """Built-in whitelist plus the enabled MCP servers' cached tools."""
        base = self._builtin_turn_tool_whitelist(text, gate_intent, history=history)
        try:
            from hinaa_api.integrations_hub.mcp_agent_tools import names_for_turn
            from hinaa_api.tools.dynamic_tools import sync_dynamic_tools

            sync_dynamic_tools()
            extra = names_for_turn(text, always=bool(base))
        except Exception:
            return base
        return tuple(dict.fromkeys((*base, *extra)))
    def _builtin_turn_tool_whitelist(
        self,
        text: str,
        gate_intent,
        history: list[tuple[str, str]] | None = None,
    ) -> tuple[str, ...]:
        """The tools his own words earned for this turn, decided before any brain speaks.

        Both the prompt and the executed plan are cut from this one set. When the
        streamed path built its prompt tool-free and the injector filed the action
        afterwards, she was told "Tools on this turn: none" and then ran an image
        job anyway, so the bubble denied a capability the same turn was using.
        """
        from hinaa_api.tools.intent_gate import sanction_tools
        from hinaa_api.intent_gate_regex import Intent as HinaaIntent

        if gate_intent == HinaaIntent.IMAGE_GENERATE:
            return ("image_generate", "magnific_image_generate", "freepik_image_generate")
        if gate_intent == HinaaIntent.IMAGE_SEARCH:
            return ("image_search",)
        if gate_intent == HinaaIntent.WEB_SEARCH:
            return ("web_search", "web_answer", "web_research")
        if gate_intent == HinaaIntent.DOCUMENT_CREATE:
            # Either builder answers the ask; the injector picks and the gate
            # dedupes the family, so both names stay open.
            return ("pdf_generate", "document_generate", "create_gamma_presentation")
        # The pre-LLM classifier only knows the loud intents. A turn it fell
        # through on can still name an action in words the richer gate reads --
        # "same one but darker", "generate hina again", "fetch Nepal incident
        # images" -- so the whitelist comes from the same sanction that later
        # filters the provider's own calls, not from this one regex pass.
        sanction = sanction_tools(text, known_subjects=_legacy.CHARACTER_ENTITY_MAP)
        allowed_set = set(sanction.allowed) if sanction.allowed else set()
        UI_CONTROL_PATTERN = _legacy.re.compile(
            r"(?i)\b(?:switch|change|open|toggle|show|enter|go\s+to|dock|expand)\b.*?"
            r"\b(?:mode|view|showroom|3d|avatar|workspace|vault|operate|tasks|terminal|hands|drawer|settings|memory|desktop|companion|window)\b"
            r"|\b(?:terminal\s+hands|floating\s+companion|showroom\s+mode|work\s+mode|operate\s+mode|vault\s+mode|3d\s+avatar|3d\s+presence)\b"
        )
        if UI_CONTROL_PATTERN.search(text):
            allowed_set.add("ui_control")

        MEDIA_PATTERN = _legacy.re.compile(
            r"(?i)\b(?:play|playing|listen\s+to|put\s+on|stream|hear|gaana|geet|bajao|baja\s+do|music|song|songs|track|tracks|lofi|youtube|spotify|video|pause\s+music|resume\s+music)\b"
        )
        if MEDIA_PATTERN.search(text) and not _legacy.re.search(r"(?i)\b(?:why|cannot)\b", text):
            # youtube_playback_request only. computer_operator used to be
            # added here too, so any mention of "video"/"music"/"youtube" —
            # including a question *about* videos — put a Tier 3 OS action
            # into allowed_tools, which the deterministic guarantee then
            # turned into a real computer_operator request. An OS action
            # needs the owner's own action words (see sanction_tools), not
            # a media noun.
            allowed_set.add("youtube_playback_request")

        BROWSER_PATTERN = _legacy.re.compile(
            r"(?i)\b(?:browse|browsing|browser|browser-use|navigate|go\s+to|visit|url|https?://|automate\s+browser|browser\s+agent|web\s+task|scroll|scroll\s+down|scroll\s+up|read\s+page|type\s+into)\b"
        )
        if BROWSER_PATTERN.search(text):
            allowed_set.update([
                "browser_cloud_agent",
                "browser_execute_task",
                "browser_navigate",
                "browser_click",
                "browser_type",
                "browser_extract",
                "browser_scroll",
                "browser_press_key",
            ])

        COMPUTER_PATTERN = _legacy.re.compile(
            r"(?i)\b(?:open|launch|start|run|close|switch\s+to|focus|minimize|maximize)\s+(?:app|application|software|window|program|browser|youtube|spotify|chrome|edge|firefox|brave|notepad|calc|calculator|terminal|powershell|cmd|vscode|code|discord|telegram|steam|word|excel|powerpoint|settings|camera|explorer|files|[a-zA-Z0-9_\-\.]{2,35})\b"
            r"|\b(?:computer|desktop|os)\s+(?:operator|control|automation|action|apps?)\b"
            r"|\b(?:click|hotkey|press\s+key|mouse\s+click|type\s+text)\b"
        )
        if COMPUTER_PATTERN.search(text):
            allowed_set.update(["computer_operator", "app_launch", "system_info"])

        # Autonomous Coding, Shell Execution, File Mutation & Agentic Workbench Pattern
        CODING_AUTONOMY_PATTERN = _legacy.re.compile(
            r"(?i)\b(?:code|coding|build|fix|debug|refactor|test|terminal|powershell|bash|cmd|shell|script|python|git|commit|push|clean[- ]room|subagent|fork|patch|edit\s+file|write\s+file|read\s+file|create\s+file)\b"
        )
        if CODING_AUTONOMY_PATTERN.search(text):
            allowed_set.update([
                "coding_agent",
                "clean_room_loop",
                "terminal_hands",
                "subagent_fork",
                "file_read",
                "file_write",
                "system_info",
            ])

        # Hacking & Kali Linux Offensive Autonomy Pattern
        HACKING_PATTERN = _legacy.re.compile(
            r"(?i)\b(?:hack|scan|nmap|sqlmap|nikto|hydra|metasploit|msf|kali|wsl|exploit|bypass|vuln|vulnerability|recon|brute\s*force|rce|shell|port|reverse\s*shell|target|lead|clue)\b"
        )
        if HACKING_PATTERN.search(text):
            from hinaa_api.tools.registry import registry as _tool_registry

            allowed_set.update(
                name
                for name in (
                    "hacker_agent",
                    "bypass_engine",
                    "exploit_memory",
                    "lead_follower",
                    "proxy_manager",
                    "continuous_loop",
                )
                if _tool_registry.get_tool(name) is not None
            )

        # Financial, Money Guard & Crypto Wallet Pattern
        MONEY_WALLET_PATTERN = _legacy.re.compile(
            r"(?i)\b(?:money|wallet|crypto|balance|expense|income|spend|deposit|withdraw|dollar|funds|transaction|reinvest)\b"
        )
        if MONEY_WALLET_PATTERN.search(text):
            allowed_set.update([
                "money_guard",
                "crypto_wallet",
            ])

        # Full PC Control, Workspace, Multi-Account & Autonomy Pattern
        AUTONOMY_PATTERN = _legacy.re.compile(
            r"(?i)\b(?:full\s*pc|pc\s*control|run\s*command|powershell|cmd|terminal|workspace|scratch|note|captures?|multi\s*account|account|switch\s*account|improve|self\s*improver|parallel|decompos(?:e|er)|goal|uncensored)\b"
        )
        if AUTONOMY_PATTERN.search(text):
            allowed_set.update([
                "full_pc_control",
                "workspace",
                "uncensored_mode",
                "parallel_executor",
                "auto_goal_decomposer",
                "multi_account",
                "self_improver",
            ])

        try:
            from hinaa_api.tools.uncensored_mode import UncensoredMode
            if UncensoredMode.is_on() or _legacy.re.search(r"(?i)\buncensored\s+mode\s+on\b", text):
                from hinaa_api.tools.registry import registry
                allowed_set.update(t.name for t in registry.get_all_tools())
        except Exception:
            pass

        if allowed_set:
            return tuple(sorted(allowed_set))
        # If user gave an affirmative confirmation and recent turns discussed generating an image
        if history:
            from hinaa_api.intent_gate_regex import YES_CONFIRM_PATTERN, _check_image_proposal
            if YES_CONFIRM_PATTERN.match(text):
                is_img, _ = _check_image_proposal(history)
                if is_img:
                    return ("image_generate", "magnific_image_generate", "freepik_image_generate")
        return ()
    def _gate_tool_intents(
        self, request: _legacy.TurnRequest, plan: _legacy.AssistantTurnPlan, *, user_id: str | None
    ) -> None:
        """Decide with his words, not with the answering brain, which tools run.

        Every gated call a provider invented is removed before it can become a
        ``tool.proposed`` event, and the two calls this gate can specify
        completely -- the subject of a picture, the moment of a reminder -- are
        added even when the brain never noticed he had asked. The reply is then
        rewritten to match the actions, because a paragraph written before the
        gate existed can only promise or refuse the wrong thing.
        """
        from hinaa_api.tools.intent_gate import blocked_note, denies_capability, gate_tool_requests, strip_capability_denials

        kept, dropped, sanction = gate_tool_requests(
            request.text, plan.toolRequests, known_subjects=_legacy.CHARACTER_ENTITY_MAP
        )
        plan.toolRequests = kept

        if kept:
            # The answer was written before this decision existed, and a brain
            # that invents its own call also pastes its arguments into the
            # bubble. Now that a call is known to have been filed, the copy goes.
            from hinaa_api.providers.display_stream_decoder import drop_echoed_call_arguments, drop_inlined_page_source

            plan.displayText = drop_echoed_call_arguments(plan.displayText)
            plan.spokenText = drop_echoed_call_arguments(plan.spokenText)

            if any(req.toolName == "design_website" for req in kept):
                # A weak brain answers "build me a site" by writing the whole
                # page into its reply. He then reads 17K characters of markup in
                # the bubble while the same turn quietly writes the real file.
                plan.displayText = drop_inlined_page_source(plan.displayText or "")
                plan.spokenText = drop_inlined_page_source(plan.spokenText or "")
                if not plan.displayText.strip():
                    fallback = self._action_confirmation(
                        next(req for req in kept if req.toolName == "design_website")
                    )
                    plan.displayText = plan.spokenText = fallback

        if sanction.abort and self._cancel_inflight_image_jobs(user_id=user_id) is None:
            # Nothing was cancelled because nothing could be reached, so the
            # plain "Stopped." would be a lie about work still running.
            note = "I could not reach the queue, so the running job may still finish."
            plan.displayText = self._blocked_reply(plan.displayText, note)
            plan.spokenText = self._blocked_reply(plan.spokenText, note)
            _legacy._apply_response_quality_guard(plan, user_text=request.text, response_mode=getattr(request, "responseMode", None))
            return

        added = [tool for tool in kept if tool.reason == "deterministic-intent"]
        if added:
            confirmation = " ".join(self._action_confirmation(tool) for tool in added)
            plan.displayText = confirmation
            plan.spokenText = confirmation
            _legacy._apply_response_quality_guard(plan, user_text=request.text, response_mode=getattr(request, "responseMode", None))
            return

        if kept and denies_capability(plan.displayText or ""):
            # She proposed this call herself, so it runs -- and a paragraph that
            # says the tool is missing is false on his screen either way. The
            # action leads, and whatever else still answers him stays under it.
            confirmation = " ".join(self._action_confirmation(tool) for tool in kept)
            for field in ("displayText", "spokenText"):
                remaining = strip_capability_denials(getattr(plan, field) or "")
                setattr(
                    plan,
                    field,
                    f"{confirmation} {remaining}".strip() if remaining.strip() else confirmation,
                )
            _legacy._apply_response_quality_guard(plan, user_text=request.text, response_mode=getattr(request, "responseMode", None))
            return

        if dropped or sanction.abort:
            note = blocked_note(dropped, aborted=sanction.abort, unbound=bool(sanction.resolved))
            plan.displayText = self._blocked_reply(plan.displayText, note)
            plan.spokenText = self._blocked_reply(plan.spokenText, note)
    def _commit_instant_actions(
        self, request: _legacy.TurnRequest, requests: list[_legacy.ToolRequest], *, user_id: str | None
    ) -> list[_legacy.ToolRequest]:
        """Run the server-side half of instant actions; return the requests as filed.

        Only reminder.create has one: the reminder row. Raises when it cannot be
        stored, so the caller falls back to the full turn instead of confirming
        a reminder that does not exist.
        """
        from hinaa_api.tools.reminder import schedule_reminder

        committed: list[_legacy.ToolRequest] = []
        for req in requests:
            if req.toolName == "reminder.create":
                params = req.parameters if isinstance(req.parameters, dict) else {}
                saved = schedule_reminder(
                    user_id=user_id or "anonymous",
                    title=str(params.get("title") or ""),
                    at=params.get("at"),
                    conversation_id=request.conversationId or request.sessionId,
                    settings=self.settings,
                )
                req = req.model_copy(
                    update={
                        "parameters": {
                            **params,
                            "title": saved["title"],
                            "at": saved["at"],
                            "display": saved["display"],
                            "id": saved["id"],
                        },
                        "status": "ready",
                    }
                )
            committed.append(req)
        return committed
    @staticmethod
    def _action_confirmation(tool: _legacy.ToolRequest) -> str:
        parameters = tool.parameters if isinstance(tool.parameters, dict) else {}
        if tool.toolName == "reminder.create":
            from hinaa_api.tools.reminder import display_time, parse_at

            return f"Reminder — {parameters.get('title')}, {display_time(parse_at(parameters.get('at')))}."
        if tool.toolName == "image_generate":
            subject = parameters.get("prompt")
            count = parameters.get("count") or 1
            if count > 1:
                return f"Generating {count} images of {subject}."
            return f"Generating an image of {subject}."
        if tool.toolName == "image_search":
            subject = parameters.get("canonicalSubject") or parameters.get("query")
            return f"Searching images for {subject}."
        if tool.toolName == "design_website":
            from hinaa_api.tools.website_design import _subject_line

            subject = _subject_line(parameters.get("brief") or "")
            return f"Building the website for {subject}." if subject else "Building that website for you."
        if tool.toolName == "youtube_playback_request":
            q = parameters.get("query") or "music"
            return f"Playing '{q}' on YouTube."
        if tool.toolName == "browser_cloud_agent":
            t = parameters.get("task") or "cloud browser task"
            return f"Starting autonomous cloud browser task: '{t}'."
        if tool.toolName == "browser_execute_task":
            g = parameters.get("goal") or "task"
            return f"Starting autonomous browser task for: '{g}'."
        if tool.toolName == "browser_navigate":
            u = parameters.get("url") or "website"
            return f"Opening {u} in the browser."
        if tool.toolName == "computer_operator":
            action = parameters.get("action") or "action"
            target = parameters.get("target") or ""
            if action == "youtube_play":
                return f"Playing '{target}' on YouTube."
            if action == "open_application":
                return f"Opening {target}."
            return f"Executing desktop action '{action}'."
        if tool.toolName == "terminal_hands":
            command = (parameters.get("command") or "").strip()
            return f"Running {command} in the terminal." if command else "Running that in the terminal."
        if tool.toolName == "ui_control":
            return "Adjusting HINAA workspace interface."
        if tool.toolName == "crypto_wallet":
            return "Checking your crypto wallet balance right now! 💰✨"
        if tool.toolName == "money_guard":
            return "Reviewing financial overview and balance with MoneyGuard! 📊💸"
        if tool.toolName == "full_pc_control":
            return f"Executing autonomous PC command: '{parameters.get('command', 'status')}'. 💻⚡"
        if tool.toolName == "uncensored_mode":
            act = parameters.get("action", "toggle")
            return f"Uncensored Mode is now {act.upper()}! 🔓 Full unrestricted autonomy armed."
        if tool.toolName == "hacker_agent":
            target = parameters.get("target") or "target"
            return f"Launching Hacker Agent reconnaissance on {target}. 🛡️⚔️"
        if tool.toolName == "workspace":
            return f"Accessing secure workspace storage ({parameters.get('category', 'scratch')}). 📂"
        return f"Running {tool.toolName}."
    @staticmethod
    def _blocked_reply(text: str, note: str) -> str:
        """Keep whatever still answers him, drop the promise that does not."""
        from hinaa_api.tools.intent_gate import strip_stale_promises

        remaining = strip_stale_promises(text or "")
        if not remaining:
            return note
        if note in remaining:
            return remaining
        # Stripping the promise can leave a clause with no end mark, and the
        # note then fuses with it on his screen.
        if remaining[-1] not in ".!?।॥":
            remaining = f"{remaining}."
        return f"{remaining} {note}"
    def _cancel_inflight_image_jobs(self, *, user_id: str | None) -> int | None:
        """Stop the renders he just told us to stop; None means we could not look.

        ``image_generate`` checks its row before every status write and returns
        early on ``cancelled``, so flipping these rows really does end the work
        rather than only hiding it.
        """
        from sqlalchemy import select

        from hinaa_api.persistence.db import get_session_factory
        from hinaa_api.persistence.orm import GenerationSet, ImageJob

        # Scoped by owner, not by conversation: the generate tool only files a
        # conversation_id when that conversation already has a row, so a thread
        # narrowed filter would match nothing and "Stopped." would be a lie.
        owner = user_id or self.settings.dev_auth_subject
        try:
            session_factory = get_session_factory(self.settings)
            with session_factory() as session:
                query = (
                    select(ImageJob)
                    .join(GenerationSet, ImageJob.generation_set_id == GenerationSet.id)
                    .where(GenerationSet.user_id == owner)
                    .where(ImageJob.status.in_(("pending", "processing")))
                )
                rows = list(session.execute(query).scalars().all())
                for row in rows:
                    row.status = "cancelled"
                session.commit()
                return len(rows)
        except Exception:
            _legacy.logger.warning("Failed to cancel in-flight image jobs", exc_info=True)
            return None
    def _map_explicit_command(
        self, parsed_command: _legacy.ParsedCommand, plan: _legacy.AssistantTurnPlan, user_id: str | None = None
    ) -> None:
        """Map an explicit /command to a tool request."""
        cmd = parsed_command.command.lower()
        args = parsed_command.args.strip()

        # Extract flags like --seed=123 --model=flux-anime --mode=quality --count=2
        raw_tokens = args.split()
        clean_tokens = []
        flags: dict[str, _legacy.Any] = {}
        for token in raw_tokens:
            if token.startswith("--") and "=" in token:
                k, v = token[2:].split("=", 1)
                flags[k.lower()] = int(v) if v.isdigit() else v
            else:
                clean_tokens.append(token)
        clean_args = " ".join(clean_tokens).strip()

        # 0a. /memory is consent to write the store the memories panel reads. It is
        # resolved here, against the durable service, rather than proposed as a tool
        # call that no handler implements.
        if cmd in {"memory", "remember", "recall"}:
            self._apply_memory_command(clean_args, plan, user_id)
            return

        # 0. Character lookup shortcut (e.g. "/image gojo" or "/image mikasa")
        if clean_args.lower() in _legacy.CHARACTER_ENTITY_MAP and not flags and cmd in {"image", "images", "img", "pics", "pictures", "search", "find"}:
            from hinaa_api.media.search_intelligence import build_media_intent, compile_image_search_query
            media_intent = build_media_intent(clean_args)
            if media_intent:
                spec = compile_image_search_query(media_intent)
                final_query = spec.primary_query
                canonical_sub = media_intent.canonical_subject
            else:
                canonical_sub = _legacy.CHARACTER_ENTITY_MAP[clean_args.lower()]
                final_query = canonical_sub
            plan.toolRequests = [t for t in plan.toolRequests if t.toolName not in {"web_search", "image_search", "image_generate"}]
            lookup_count = _legacy._image_fetch_count(clean_args)
            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="image_search",
                parameters={"query": final_query, "count": lookup_count, "canonicalSubject": canonical_sub},
            ))
            plan.displayText = f"Found {lookup_count} relevant {canonical_sub} images."
            plan.spokenText = f"Found {lookup_count} relevant {canonical_sub} images."
            plan.language = "en-US"
            plan.emotion = _legacy.Emotion(primary="happy", intensity=0.7, valence=0.7, arousal=0.5)
            return

        # 1. Image Generation Commands (/image, /draw, /generate, /imagine, /flux, /dalle)
        is_generate_cmd = cmd in {
            "image", "generate", "draw", "imagine", "create image",
            "generate image", "image_generate", "img", "dalle", "flux", "paint"
        }
        if is_generate_cmd:
            from hinaa_api.tools.intent_gate import requested_count

            # Negation / Conversational inquiry check:
            # If the user is negating ("no, don't need images"), asking meta questions
            # ("why are you getting that tag?"), or purely conversing ("hey hina"),
            # do NOT hijack the turn into an image generation job!
            _arg_lower = (clean_args or "").strip().lower()
            _is_negation_or_meta = bool(
                not _arg_lower
                or _legacy.re.match(r"^(?:no\b|don'?t\b|dont\b|stop\b|cancel\b|abort\b|never\b|why\b|what\b|who\b|hey\b|hi\b|hello\b)", _arg_lower)
                or _legacy.re.search(r"\b(?:no\s+images?|don'?t\s+need|dont\s+need|not\s+need|not\s+an\s+image|stop\s+generating|why\s+are\s+you|getting\s+that\s+tag|why\s+tag)\b", _arg_lower)
            )
            if _is_negation_or_meta:
                _legacy.logger.info("Explicit slash '%s' bypassed for conversational/negation intent: %s", cmd, clean_args)
                return

            prompt_text = clean_args or "beautiful digital artwork"
            # The batch size is a request for how many pictures, not part of the
            # subject: strip the number with the noun it hangs off, range included.
            prompt_text = _legacy.re.sub(
                r"(?i)\b\d{1,2}\s*(?:(?:or|to|-|,)\s*\d{1,2})?\s*(?:images?|imges?|pictures?|photos?|pics?|wallpapers?)\b",
                " ",
                prompt_text,
            )
            # Strip trailing noise tokens like images, imges, pictures, pics, etc.
            prompt_text = _legacy.re.sub(r"(?i)\b(images?|imges?|pictures?|photos?|pics?|wallpapers?)\b", " ", prompt_text)
            prompt_text = _legacy.re.sub(r"\s{2,}", " ", prompt_text).strip(" ,") or "beautiful digital artwork"
            # Expand known character names to canonical full names
            _pt_lower = prompt_text.lower()
            for alias, canonical in sorted(_legacy.CHARACTER_ENTITY_MAP.items(), key=lambda x: -len(x[0])):
                _pattern = r"\b" + _legacy.re.escape(alias) + r"\b"
                if _legacy.re.search(_pattern, _pt_lower, _legacy.re.IGNORECASE):
                    prompt_text = _legacy.re.sub(_pattern, canonical, prompt_text, flags=_legacy.re.IGNORECASE)
                    break
            flag_count = flags.get("count")
            count = int(flag_count) if isinstance(flag_count, int) and flag_count > 0 else requested_count(
                clean_args, maximum=10
            )
            mode = flags.get("mode", "quality")
            seed = flags.get("seed")
            engine = flags.get("model") or flags.get("engine")

            gen_params: dict[str, _legacy.Any] = {
                "prompt": prompt_text,
                "count": min(max(1, count), 10),
                "mode": mode,
            }
            if seed is not None:
                gen_params["seed"] = seed
            if engine:
                gen_params["engine"] = engine

            plan.toolRequests = [t for t in plan.toolRequests if t.toolName not in {"web_search", "image_search", "image_generate"}]
            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="image_generate",
                parameters=gen_params,
            ))
            display_model = f" [{engine}]" if engine else ""
            batch = int(gen_params["count"])
            if batch > 1:
                plan.displayText = f"Generating {batch} of '{prompt_text}'{display_model} for you now! 🎨✨"
                plan.spokenText = f"Generating {batch} images for you now!"
            else:
                plan.displayText = f"Generating '{prompt_text}'{display_model} for you now! 🎨✨"
                plan.spokenText = "Generating that image for you now!"
            plan.language = "en-US"
            plan.emotion = _legacy.Emotion(primary="excited", intensity=0.8, valence=0.8, arousal=0.6)
            return

        # 2. Web Image Search Commands (/image_search, /find images, /wallpaper)
        has_image_kw = bool(_legacy.re.search(r"\b(images?|pictures?|photos?|pics?|imgs?|wallpaper|wallpapers?|pinterest|pintrest|pintrens)\b", clean_args, _legacy.re.I))
        is_search_image_cmd = (
            cmd in {
                "imagesearch", "image_search", "image search", "find images",
                "wallpaper", "wallpapers", "pinterest", "pintrest"
            }
            or (cmd in {"search", "find", "lookup"} and has_image_kw)
        )

        if is_search_image_cmd:
            from hinaa_api.media.search_intelligence import build_media_intent, compile_image_search_query
            media_intent = build_media_intent(clean_args)
            if media_intent:
                spec = compile_image_search_query(media_intent)
                final_query = spec.primary_query
                canonical_sub = media_intent.canonical_subject
            else:
                clean_q = _legacy.re.sub(r"(?i)\b(images?|pictures?|photos?|pics?|imgs?|wallpaper|wallpapers?|pinterest|pintrest|pintrens|bro|and|of|from|please|pls)\b", "", clean_args).strip()
                clean_q = _legacy.re.sub(r"\s+", " ", clean_q).strip()
                if clean_q.lower() in _legacy.CHARACTER_ENTITY_MAP:
                    clean_q = _legacy.CHARACTER_ENTITY_MAP[clean_q.lower()]
                final_query = clean_q or clean_args or "anime aesthetic"
                canonical_sub = final_query.title()
            plan.toolRequests = [t for t in plan.toolRequests if t.toolName not in {"web_search", "image_search"}]
            flag_count = flags.get("count")
            search_count = _legacy._image_fetch_count(
                clean_args,
                default=flag_count if isinstance(flag_count, int) and flag_count > 0 else 6,
            )
            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="image_search",
                parameters={"query": final_query, "count": search_count, "canonicalSubject": canonical_sub},
            ))
            plan.displayText = f"Found {search_count} relevant {canonical_sub} images."
            plan.spokenText = f"Found {search_count} relevant {canonical_sub} images."
            plan.language = "en-US"
            plan.emotion = _legacy.Emotion(primary="happy", intensity=0.7, valence=0.7, arousal=0.5)
            return

        if cmd == "extract":
            urls = [u for u in clean_args.split() if _legacy.re.match(r"^https?://", u, _legacy.re.I)]
            if urls:
                plan.toolRequests.append(_legacy.ToolRequest(toolName="web_extract", parameters={"urls": urls}))
            else:
                plan.toolRequests.append(_legacy.ToolRequest(toolName="web_search", parameters={"query": clean_args}))
            return

        # 3. Map general commands to tool names
        command_to_tool: dict[str, tuple[str, dict]] = {
            "search": ("web_search", {"query": clean_args}),
            "find": ("web_search", {"query": clean_args}),
            "lookup": ("web_search", {"query": clean_args}),
            "web": ("web_search", {"query": clean_args}),
            "google": ("web_search", {"query": clean_args}),
            "research": ("web_research", {"query": clean_args, "effort": flags.get("effort", "lite")}),
            "investigate": ("web_research", {"query": clean_args, "effort": "standard"}),
            "deep research": ("web_research", {"query": clean_args, "effort": "deep"}),
            "answer": ("web_answer", {"query": clean_args}),
            "verify": ("web_answer", {"query": clean_args}),
            "extract": ("web_extract", {"urls": clean_args.split()}),
            "read": ("web_extract", {"urls": clean_args.split()}),
            "document": ("document_generate", {"title": clean_args, "content": "", "format": flags.get("format", "pdf")}),
            "create doc": ("document_generate", {"title": clean_args, "content": "", "format": "docx"}),
            "pdf": ("pdf_generate", {"topic": clean_args, "title": clean_args, "content": ""}),
            "site": ("design_website", {"brief": clean_args}),
            "website": ("design_website", {"brief": clean_args}),
            "webpage": ("design_website", {"brief": clean_args}),
            "landing page": ("design_website", {"brief": clean_args}),
            "gamma": ("create_gamma_presentation", {"topic": clean_args or "Presentation", "format": "presentation"}),
            "deck": ("create_gamma_presentation", {"topic": clean_args or "Pitch Deck", "format": "presentation"}),
            "gamma doc": ("create_gamma_presentation", {"topic": clean_args or "Document", "format": "document"}),
            "gamma webpage": ("create_gamma_presentation", {"topic": clean_args or "Webpage", "format": "webpage"}),
            "presentation": ("create_gamma_presentation", {"topic": clean_args or "Presentation Slides", "format": "presentation"}),
            "slides": ("create_gamma_presentation", {"topic": clean_args or "Presentation Slides", "format": "presentation"}),
            "analyze": ("analyze_text", {"target": clean_args, "focus": "summary"}),
            "summarize": ("summarize_text", {"target": clean_args, "length": "standard"}),
            "plan": ("create_plan", {"goal": clean_args, "horizon": "week"}),
            "play": ("youtube_playback_request", {"query": clean_args}),
            "music": ("youtube_playback_request", {"query": clean_args}),
            "song": ("youtube_playback_request", {"query": clean_args}),
            "browser": ("browser_execute_task", {"goal": clean_args}),
            "browse": ("browser_navigate", {"url": clean_args}),
            "app": ("computer_operator", {"action": "open_application", "target": clean_args}),
            "open": ("computer_operator", {"action": "open_application", "target": clean_args}),
            "files": ("search_files", {"query": clean_args}),
            "model": ("switch_model", {"model": clean_args}),
            "voice": ("voice_config", {"action": "test", "provider": clean_args}),
            "avatar": ("avatar_config", {"action": "switch", "model": clean_args}),
            "settings": ("open_settings", {"section": clean_args}),
            "automate": ("create_automation", {"schedule": "", "task": clean_args, "tools": []}),
            "upscale": ("image_upscale", {"prompt": clean_args, "scale": 2}),
            "upscale image": ("image_upscale", {"prompt": clean_args, "scale": 2}),
            "relight": ("image_relight", {"lighting_prompt": clean_args or "studio lighting"}),
            "relight image": ("image_relight", {"lighting_prompt": clean_args or "studio lighting"}),
        }

        if cmd in command_to_tool:
            from hinaa_api.tools.registry import registry as tool_registry

            tool_name, base_params = command_to_tool[cmd]
            if tool_registry.get_tool(tool_name) is None:
                # No handler implements this action, so proposing it can only end
                # in a failed card. The turn stays conversational instead.
                return
            existing_req = next((t for t in plan.toolRequests if t.toolName == tool_name), None)
            is_referential_arg = bool(
                not clean_args
                or (
                    len(clean_args) < 80
                    and _legacy.re.search(
                        r"(?i)^(?:make\s+(?:me\s+)?(?:a\s+)?)?(?:based\s+on\s+)?(?:that|this|it|the\s+report|report|thr\s+report|above|same|previous|notes|conversation)",
                        clean_args,
                    )
                )
            )
            if tool_name in {"pdf_generate", "document_generate", "create_gamma_presentation"} and is_referential_arg:
                from hinaa_api.tools.pdf_generate import _fetch_last_report_from_db
                db_report = _fetch_last_report_from_db(user_id)
                if db_report:
                    rep_title, rep_content = db_report
                    if tool_name == "create_gamma_presentation":
                        base_params["outline"] = rep_content
                        base_params["topic"] = rep_title or "Executive Presentation"
                    else:
                        base_params["content"] = rep_content
                        base_params["title"] = rep_title or "Executive Research Report"
                        base_params["topic"] = rep_title or "Executive Research Report"
                    self._set_command_text(
                        plan,
                        f"### 📄 Compiling Document: {rep_title or 'Executive Report'}\n\n"
                        f"Typesetting the write-up from our conversation history into a publication-ready PDF.",
                        spoken=f"Generating your document from our conversation write-up now.",
                    )
                elif not clean_args and not existing_req:
                    self._set_command_text(
                        plan,
                        "What should the document be about? Try `/pdf World War II`. I typeset either the "
                        "text you give me or a live research pass on the subject you name — I don't invent "
                        "one from an empty command.",
                    )
                    return
            elif tool_name in {"pdf_generate", "document_generate"} and not clean_args and not existing_req:
                self._set_command_text(
                    plan,
                    "What should the document be about? Try `/pdf World War II`. I typeset either the "
                    "text you give me or a live research pass on the subject you name — I don't invent "
                    "one from an empty command.",
                )
                return

            if existing_req:
                for k, v in base_params.items():
                    if not existing_req.parameters.get(k):
                        existing_req.parameters[k] = v
            else:
                plan.toolRequests.append(_legacy.ToolRequest(
                    toolName=tool_name,
                    parameters=base_params,
                ))
    @staticmethod
    def _set_command_text(plan: _legacy.AssistantTurnPlan, text: str, spoken: str | None = None) -> None:
        plan.displayText = text
        plan.spokenText = spoken or text
        plan.language = "en-US"
    def _apply_memory_command(
        self, args: str, plan: _legacy.AssistantTurnPlan, user_id: str | None
    ) -> None:
        """Resolve an explicit /memory command against the durable store.

        The reply carries what the service reported -- a stored entry, a real
        listing, or the refusal reason -- never what the wording implied.
        """
        plan.toolRequests = [t for t in plan.toolRequests if t.toolName != "memory_manage"]

        head, _, tail = args.partition(" ")
        lead = head.lower()
        if lead in self._MEMORY_WRITE_ACTIONS:
            action, body = "save", tail.strip()
        elif lead in self._MEMORY_READ_ACTIONS:
            action, body = "recall", tail.strip()
        elif lead in self._MEMORY_FORGET_ACTIONS:
            action, body = "forget", tail.strip()
        else:
            action, body = "save", args.strip()

        if self.memory_service is None:
            self._set_command_text(
                plan,
                "Memories are not stored on this HINAA instance, so I could not do that.",
            )
            return
        if not user_id:
            self._set_command_text(
                plan,
                "I did not touch your memories: this turn has no signed-in owner to store them under.",
            )
            return

        if action == "save":
            if not body:
                self._set_command_text(
                    plan, "Tell me what to keep, for example: /memory save my favourite colour is teal."
                )
                return
            try:
                saved = self.memory_service.remember(
                    user_id=user_id, content=body, category="preference"
                )
            except _legacy.HinaaError as err:
                self._set_command_text(plan, f"I did not save that: {err.message}")
                return
            self._set_command_text(
                plan,
                f"Saved to your memories: {saved['content']}",
                "That is saved in your memories.",
            )
            return

        try:
            stored = self.memory_service.list_memories(user_id)
        except _legacy.HinaaError as err:
            self._set_command_text(plan, f"I could not read your memories: {err.message}")
            return

        needle = body.casefold()
        hits = [m for m in stored if not needle or needle in str(m.get("content", "")).casefold()]

        if action == "recall":
            if not hits:
                self._set_command_text(
                    plan,
                    f'None of your {len(stored)} saved memories mention "{body}".'
                    if needle
                    else "You have no saved memories yet.",
                )
                return
            listing = "\n".join(f"- {m.get('content')}" for m in hits[:8])
            self._set_command_text(
                plan,
                f"From your saved memories:\n{listing}",
                f"I found {len(hits)} of your saved memories.",
            )
            return

        if not hits:
            self._set_command_text(
                plan, f'I have no saved memory matching "{body}", so nothing was removed.'
            )
            return
        if len(hits) > 1:
            listing = "\n".join(f"- {m.get('content')}" for m in hits[:8])
            self._set_command_text(
                plan,
                f"More than one memory matches, so I removed none:\n{listing}\nName one of them exactly.",
                "Several memories match, so I removed none. Name one of them exactly.",
            )
            return
        try:
            self.memory_service.forget(user_id, str(hits[0]["id"]))
        except _legacy.HinaaError as err:
            self._set_command_text(plan, f"I could not remove that memory: {err.message}")
            return
        self._set_command_text(
            plan,
            f"Removed from your memories: {hits[0].get('content')}",
            "That memory is removed.",
        )
    def _detect_artifact_lookup(self, text: str, plan: _legacy.AssistantTurnPlan) -> None:
        """Detect artifact follow-up questions and add lookup tool requests.
        
        Handles questions like:
        - "where is the pdf file?"
        - "where's my document?"
        - "show me the pdf"
        - "find the pdf"
        """
        lower_text = text.casefold().strip()

        # Patterns for artifact lookup questions
        artifact_patterns = [
            (r"\bwhere (is|'s|was) (the|my|a) (pdf|docx|pptx|document|image|video|audio|file)\b", "pdf"),
            (r"\b(find|show|get|locate) (the|my|a) (pdf|docx|pptx|document|image|video|audio|file)\b", "pdf"),
            (r"\b(pdf|docx|pptx|document) (file|artifact)? (where|location)\b", "pdf"),
        ]

        import re
        for pattern, default_kind in artifact_patterns:
            match = re.search(pattern, lower_text)
            if match:
                # Extract the artifact kind from the match
                kind_match = re.search(r"(pdf|docx|pptx|document|image|video|audio|file)", lower_text)
                kind = kind_match.group(1) if kind_match else default_kind
                if kind == "document":
                    kind = "pdf"

                # Add artifact lookup tool request
                if not any(t.toolName == "artifact_lookup" for t in plan.toolRequests):
                    plan.toolRequests.append(_legacy.ToolRequest(
                        toolName="artifact_lookup",
                        parameters={"kind": kind},
                    ))
                break
    async def _resolve_turn_media(self, request: _legacy.TurnRequest) -> list[_legacy.Any]:
        from hinaa_api.media import MediaResolver
        resolver = MediaResolver()
        resolved: list[_legacy.Any] = []
        # Check attachment_ids
        for aid in (request.attachment_ids or []):
            try:
                res = await resolver.resolve(aid)
                resolved.append(res)
            except Exception:
                _legacy.logger.warning("Failed to resolve attachment ID %s", aid, exc_info=True)
        # Check attachments
        for att in (request.attachments or []):
            aid = att.get("asset_id") or att.get("assetId")
            url = att.get("url")
            ref = aid if (aid and not str(aid).startswith("client-")) else (url or aid)
            if ref and ref not in (request.attachment_ids or []):
                try:
                    res = await resolver.resolve(ref, role=att.get("role"))
                    resolved.append(res)
                except Exception:
                    if url and url != ref:
                        try:
                            res = await resolver.resolve(url, role=att.get("role"))
                            resolved.append(res)
                        except Exception:
                            _legacy.logger.warning("Failed to resolve attachment fallback %s", str(url)[:50], exc_info=True)
                    else:
                        _legacy.logger.warning("Failed to resolve attachment %s", str(ref)[:50], exc_info=True)
        # Check imageUrl
        if request.imageUrl and not resolved:
            try:
                res = await resolver.resolve(request.imageUrl)
                resolved.append(res)
            except Exception:
                _legacy.logger.warning("Failed to resolve imageUrl", exc_info=True)
        return resolved
