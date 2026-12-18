"""ConversationService domain methods; public exports remain at hinaa_api.services."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.services")

class ToolIntents:
    @classmethod
    def _direct_web_destination(cls, text: str) -> str | None:
        """URL for "open <known site | url>" commands, else None.

        A desktop application name ("open Google Chrome") is not a destination.
        """
        lowered = _legacy.re.sub(r"[\"'“”‘’][^\"'“”‘’]*[\"'“”‘’]", "", (text or "").casefold()).strip()
        lead = r"^\s*(?:please\s+)?(?:open|navigate to|go to|browse to|launch|खोलो|खोल्नुहोस्)\s+"
        if not _legacy.re.search(lead, lowered):
            return None
        if not _legacy.re.search(r"\b(https?://\S+|website|url|page|site|netflix|youtube|google)\b", lowered):
            return None
        target = _legacy.re.sub(r"(?i)^\s*(?:please\s+)?(?:open|navigate to|go to|browse to|launch)\s+", "", text or "").strip()
        explicit_url = _legacy.re.search(r"https?://[^\s]+", target)
        if explicit_url:
            return explicit_url.group(0)
        if _legacy.re.search(r"\b(?:chrome|edge|firefox|brave|opera|app|application|desktop)\b", target, _legacy.re.I):
            return None
        return next(
            (url for name, url in cls._WEB_DESTINATIONS.items() if _legacy.re.search(rf"\b{name}\b", target, _legacy.re.IGNORECASE)),
            None,
        )
    def _inject_deterministic_tool_intents(
        self,
        text: str,
        plan: _legacy.AssistantTurnPlan,
        session_id: str | None = None,
        turn_request: _legacy.Any = None,
        user_id: str | None = None,
    ) -> None:
        """Add only unambiguous, imperative local tool requests.

        This deliberately does not behave like a keyword detector.  Explanations,
        negations, quoted examples, capability questions, and historical wording
        remain conversational text.  Ambiguous requests are left to the selected
        model rather than causing an unexpected side effect.
        """
        # First, parse explicit commands from composer
        plain_text, parsed_contexts, parsed_command = _legacy.parse_composer_input(text)

        uid = user_id  # server-resolved only; TurnRequest.userId is client-supplied
        convo_id = getattr(turn_request, "conversationId", None) or session_id
        d_state = None
        if self.dialogue_state_service and convo_id:
            try:
                d_state = self.dialogue_state_service.load(convo_id, user_id=uid)
            except Exception:
                pass

        # If there's an explicit command, map it to a tool request
        if parsed_command:
            self._map_explicit_command(parsed_command, plan, user_id=uid)

        # Detect artifact follow-up questions (e.g., "where is the pdf file?")
        self._detect_artifact_lookup(plain_text, plan)

        # Explanations, negations, quoted examples and capability questions are
        # conversation, never a work order -- decided before any local action
        # is injected from this sentence.
        lower_text = plain_text.casefold().strip()
        unquoted = _legacy.re.sub(r"[\"'“”‘’][^\"'“”‘’]*[\"'“”‘’]", "", lower_text).strip()
        is_meta_inquiry = bool(
            _legacy.re.search(
                r"^\s*(?:explain|why\s+did|how\s+does|how\s+to|can\s+hinaa|is\s+it\s+possible)\b",
                lower_text,
                _legacy.re.I,
            )
        )
        is_local_action_negated = bool(
            _legacy.re.search(
                r"\b(?:do\s+not|don'?t|dont|never|stop|cancel|abort)\s+(?:you\s+)?(?:please\s+)?"
                r"(?:open|launch|start|run|close|navigate|browse|go\s+to)\b",
                unquoted,
            )
        )
        # A command that only exists inside quotes ("the phrase 'open X' is an
        # example") is a mention; one that leads the sentence is an order.
        is_quoted_mention = (
            unquoted != lower_text
            and not _legacy.re.match(
                r"^\s*(?:(?:hey\s+)?hinaa?[\s,]+)?(?:please\s+|pls\s+|kindly\s+)?"
                r"(?:open|launch|start|run|close|navigate|browse|go\s+to|switch\s+to)\b",
                lower_text,
            )
        )
        is_local_action_conversational = (
            is_meta_inquiry
            or is_local_action_negated
            or is_quoted_mention
            or bool(_legacy.re.search(r"\b(?:may|might|maybe|perhaps|someday|later)\b", unquoted))
        )
        direct_web_destination = (
            None if is_local_action_conversational else self._direct_web_destination(plain_text)
        )

        # Deterministic OS / Computer Operator Action Injection
        if (
            not is_local_action_conversational
            and direct_web_destination is None
            and not any(t.toolName == "computer_operator" for t in plan.toolRequests)
        ):
            from hinaa_api.tools.intent_gate import sanction_tools
            sanction = sanction_tools(plain_text, known_subjects=_legacy.CHARACTER_ENTITY_MAP)
            if sanction.allowed and "computer_operator" in sanction.allowed:
                params = sanction.parameters.get("computer_operator", {})
                if not params:
                    params = {"action": "create_folder", "target": plain_text}
                plan.toolRequests.append(_legacy.ToolRequest(
                    toolName="computer_operator",
                    parameters=params,
                    status="ready",
                    reason="deterministic-intent",
                ))

        # Deterministic Autonomous Browser Task / Navigation Injection
        if (
            not is_local_action_conversational
            and not any(t.toolName in {"browser_execute_task", "browser_navigate", "browser_cloud_agent"} for t in plan.toolRequests)
        ):
            from hinaa_api.tools.intent_gate import sanction_tools
            sanction = sanction_tools(plain_text, known_subjects=_legacy.CHARACTER_ENTITY_MAP)
            if sanction.allowed and "browser_execute_task" in sanction.allowed:
                b_params = sanction.parameters.get("browser_execute_task", {"goal": plain_text})
                plan.toolRequests.append(_legacy.ToolRequest(
                    toolName="browser_execute_task",
                    parameters=b_params,
                    status="ready",
                    reason="deterministic-browser-intent",
                ))
            elif sanction.allowed and "browser_navigate" in sanction.allowed:
                b_params = sanction.parameters.get("browser_navigate", {"url": "https://www.google.com"})
                plan.toolRequests.append(_legacy.ToolRequest(
                    toolName="browser_navigate",
                    parameters=b_params,
                    status="ready",
                    reason="deterministic-browser-intent",
                ))

        # Forward any turn attachments and image engine to image-related tool requests
        if turn_request:
            has_attachment = bool(
                getattr(turn_request, "attachment_ids", None)
                or getattr(turn_request, "reference_images", None)
                or getattr(turn_request, "imageUrl", None)
                or getattr(turn_request, "attachments", None)
            )
            image_engine = getattr(turn_request, "imageEngine", None)
            att_ids = getattr(turn_request, "attachment_ids", [])
            ref_imgs = getattr(turn_request, "reference_images", [])
            img_url = getattr(turn_request, "imageUrl", None)
            raw_atts = getattr(turn_request, "attachments", [])

            for tr in plan.toolRequests:
                if tr.toolName in ("image_generate", "image_upscale", "image_relight"):
                    if image_engine and "engine" not in tr.parameters:
                        tr.parameters["engine"] = image_engine
                    if has_attachment:
                        if att_ids and "attachment_ids" not in tr.parameters:
                            tr.parameters["attachment_ids"] = att_ids
                        if ref_imgs and "reference_images" not in tr.parameters:
                            tr.parameters["reference_images"] = ref_imgs
                        if img_url and "imageUrl" not in tr.parameters:
                            tr.parameters["imageUrl"] = img_url
                        if raw_atts and "references" not in tr.parameters:
                            tr.parameters["references"] = raw_atts

        # Continue with existing deterministic intent detection on plain text
        is_tool_aborted = bool(
            _legacy.re.search(
                r"""(?ix)
                \b(?:do\s+not|don'?t|dont|never)\s+
                (?:
                    (?:generate|create|make|draw|build|write|search|fetch)\s+(?:a\s+|an\s+|the\s+|any\s+)?(?:pdfs?|docx?|documents?|reports?|images?|pictures?|photos?|slides?|presentations?|decks?|files?)\b
                  | (?:generate|create|make|draw|search|fetch)\s+(?:anything|it|that|this)\s*(?:[.,!?]|\s*$)
                  | (?:generate|create|search|fetch|draw)\s*(?:[.,!?]|\s*$)
                  | (?:search(?:\s+the\s+web|\s+online)?|google)\s+for\b
                )
                | \b(?:stop|cancel|abort)\s+(?:generating|creating|making|drawing|searching|fetching|this|it)\b
                | \b(?:i\s+)?(?:don'?t|do\s+not|did\s+not)\s+(?:want|need|ask\s+for)\s+(?:a\s+|an\s+|the\s+|any\s+)?(?:pdfs?|docx?|documents?|reports?|images?|pictures?|photos?|slides?|decks?|pics?)\b
                """,
                unquoted,
            )
        )
        if is_tool_aborted:
            return

        if is_meta_inquiry:
            return

        # Explicit slash commands bypass keyword heuristics entirely: the user
        # already typed the verb the system would otherwise have to infer.
        slash = _legacy.re.match(r"^\s*/(research|deep|image|draw|generate|img)\b\s*(.*)$", text, _legacy.re.IGNORECASE | _legacy.re.DOTALL)
        if slash:
            command, rest = slash.group(1).casefold(), slash.group(2).strip(" :.!?")
            if command in {"research", "deep"}:
                if rest and not any(t.toolName == "deep_research" for t in plan.toolRequests):
                    plan.toolRequests.append(_legacy.ToolRequest(
                        toolName="deep_research",
                        parameters={"topic": rest, "depth": 20},
                    ))
                return
            if command in {"image", "draw", "generate", "img"} and rest and not any(
                t.toolName == "image_generate" for t in plan.toolRequests
            ):
                _lower_check = rest.casefold().strip()
                if (
                    not _lower_check
                    or _legacy.re.match(r"^(?:no\b|don'?t\b|dont\b|stop\b|cancel\b|abort\b|never\b|why\b|what\b|who\b|hey\b|hi\b|hello\b)", _lower_check)
                    or _legacy.re.search(r"\b(?:no\s+images?|don'?t\s+need|dont\s+need|not\s+need|not\s+an\s+image|stop\s+generating|why\s+are\s+you|getting\s+that\s+tag|why\s+tag)\b", _lower_check)
                ):
                    return
                image_parameters: dict[str, object] = {
                    "prompt": rest,
                    "count": 1,
                    "mode": "quality",
                    "strategy": "variations",
                }
                lower_rest = rest.casefold()
                if _legacy.re.search(r"\b(ultra|wallpaper|poster|print|8k)\b", lower_rest):
                    image_parameters["mode"] = "ultra"
                elif _legacy.re.search(r"\b(fast|quick|draft|sketch)\b", lower_rest):
                    image_parameters["mode"] = "fast"
                for style_name in ("anime", "realistic", "cinematic", "watercolor"):
                    if style_name in lower_rest:
                        image_parameters["style"] = style_name
                        break
                if _legacy.re.search(r"\b\d+\s+(?:images?|variants?|versions?)\b", lower_rest):
                    image_parameters["count"] = min(int(_legacy.re.search(r"\b(\d+)\s+(?:images?|variants?|versions?)", lower_rest).group(1)), 4)
                plan.toolRequests.append(_legacy.ToolRequest(toolName="image_generate", parameters=image_parameters))
                return

        def is_command(patterns: list[str], *, target: str) -> bool:
            if not _legacy.re.search(target, unquoted, _legacy.re.IGNORECASE):
                return False
            return any(_legacy.re.search(pattern, unquoted, _legacy.re.IGNORECASE) for pattern in patterns)

        # Flexible, natural image search trigger supporting prefixes, typos (sho/show), and mid-sentence entities
        has_image_kw = bool(_legacy.re.search(r"\b(images?|imges?|pictures?|photos?|pics?|imgs?|wallpaper|wallpapers?|तस्वीरें|चित्र|फोटो)\b", unquoted, _legacy.re.I))
        has_fetch_verb = bool(_legacy.re.search(r"\b(show|sho|display|find|search|get|fetch|bring|see|load|look\s+for|ढूँढ|खोज|दिखा|लाओ)\b", unquoted, _legacy.re.I))
        # Saying she should get them is a fetch even without a fetch verb: "i want
        # pics of tokyo ghoul" used to fall through to a prose apology that began
        # by claiming images were being fetched.
        has_visual_request = bool(
            has_image_kw
            and _legacy.re.search(r"\b(want|wanna|need|gimme|give\s+me|send\s+me|looking\s+for|chahe|chahiye)\b", unquoted, _legacy.re.I)
            and not _legacy.re.search(r"\b(?:don'?t|didn'?t|do\s+not|no)\s+(?:want|need|asked|ask)\b", unquoted, _legacy.re.I)
        )
        is_followup_fetch = bool(_legacy.re.search(r"\b(?:fetch|show|sho|get|see|display|load|bring)\s+(?:them|it|these|those)\b", unquoted, _legacy.re.I))
        is_generate_action = bool(_legacy.re.search(r"\b(generate|genrate|fenerate|generat|create|creat|make|draw|paint|render|बनाओ|बनाऊ|बनाइदेऊ|गर)\b", unquoted, _legacy.re.I))
        has_reference_intent = bool(_legacy.re.search(r"\b(reference|refrence|referance|as\s+ref|referencing|refer to)\b", unquoted, _legacy.re.I))
        has_art_platform = bool(_legacy.re.search(r"\b(pinterest|pintrest|pintrens|deviantart|safebooru|danbooru|pixiv|artstation)\b", unquoted, _legacy.re.I))
        has_conversational_question = bool(_legacy.re.search(
            r"\b(tell\s+me\s+about|who\s+is|what\s+is|explain|describe|remember|article|bio|why|how|wtf|didn'?t\s+ask\s+for\s+pictures|not\s+pictures|information\s+about|history\s+of)\b",
            unquoted,
            _legacy.re.I,
        ))
        is_character_visual = bool(
            (has_fetch_verb or has_image_kw)
            and any(k in unquoted.lower().split() or k in unquoted.lower() for k in _legacy.CHARACTER_ENTITY_MAP)
            and not is_generate_action
            and not has_reference_intent
            and not has_conversational_question
            and not bool(_legacy.re.search(r"\b(search the web|google search|information about|article|who is|wiki|history)\b", unquoted, _legacy.re.I))
        )

        has_research_or_web_intent = bool(_legacy.re.search(
            r"\b(research|investigate|study|paper|quantum|breakthrough|overview|summarize|documentation|tutorial|learn about|news about|latest development)\b",
            unquoted,
            _legacy.re.I,
        ))

        is_image_refinement = False
        if session_id and not has_research_or_web_intent:
            try:
                history = self.memory.context(session_id)
                for role, content in reversed(history):
                    if content.strip().casefold() == plain_text.strip().casefold():
                        continue
                    if role == "user":
                        if _legacy.re.search(r"\b(images?|pictures?|photos?|pics?|wallpaper|pinterest|pintrest|pintrens)\b", content, _legacy.re.I):
                            # Must be a short refinement asking for different/more visual items
                            is_image_refinement = (
                                len(unquoted.split()) <= 7
                                and bool(_legacy.re.search(r"\b(different|more|another|instead|next|pinterest|pintrest|wallpaper)\b", unquoted, _legacy.re.I))
                            )
                        break
            except Exception:
                pass

        speech_text = str(getattr(plan, "speech", "") or "")
        speech_promised_images = False
        if _legacy.re.search(r"(?:image results?|तस्वीरें|ढूँढ रही हूँ|खोज रही हूँ|searching for (?:public )?images?|here are (?:some )?images?)", speech_text, _legacy.re.I):
            speech_promised_images = True

        image_search_command = (
            not is_generate_action
            and not has_reference_intent
            and not has_conversational_question
            and not (has_research_or_web_intent and not has_image_kw and not has_art_platform)
            and (
                is_character_visual
                or (has_image_kw and (has_fetch_verb or has_visual_request or len(unquoted.split()) <= 4))
                or is_followup_fetch
                or has_art_platform
                or is_image_refinement
                or speech_promised_images
            )
        )

        if image_search_command and not any(t.toolName == "image_search" for t in plan.toolRequests):
            from hinaa_api.media.search_intelligence import (
                build_media_intent,
                compile_image_search_query,
                compiled_image_query_parameters,
                canonical_entity_from_text,
            )

            active_subject = None
            if self.dialogue_state_service is not None and session_id:
                try:
                    d_state = self.dialogue_state_service.load(
                        session_id, user_id
                    )
                    if d_state:
                        # Prioritize active character entity if present, fallback to topic
                        from hinaa_api.dialogue_state import EntityReferenceResolver
                        active_char = EntityReferenceResolver.get_active_character(d_state)
                        if active_char:
                            active_subject = active_char
                        elif d_state.active_topic and d_state.active_topic.strip().lower() not in ("anime", "image", "images", "general", "something", "chat"):
                            active_subject = d_state.active_topic
                except Exception:
                    pass

            if not active_subject and session_id:
                try:
                    history = self.memory.context(session_id)
                    recent_user_turns = [c for r, c in reversed(history) if r == "user"][:3]
                    for content in recent_user_turns:
                        if content.strip().casefold() == plain_text.strip().casefold():
                            continue
                        prof = canonical_entity_from_text(content)
                        if prof:
                            active_subject = prof.canonical_name
                            break
                except Exception:
                    pass

            media_intent = build_media_intent(unquoted, active_subject=active_subject)
            if media_intent:
                spec = compile_image_search_query(media_intent)
                final_query = spec.primary_query
                canonical_subject = media_intent.canonical_subject
            else:
                query_candidate = _legacy.re.sub(
                    r"(?i)^\s*(?:like|please|pls|can\s+you|could\s+you|hey|babe|no\s*,?\s*|i\s+(?:just\s+)?(?:want|ont)\s+to\s+(?:see|view)?|what\s+about|how\s+about|what\s+of|and\s+what\s+about|and|now)\s*",
                    "",
                    plain_text,
                ).strip()
                query_candidate = _legacy.re.sub(
                    r"(?i)^\s*(?:send(?:\s+me)?|search|find|look\s+for|show|sho|display|give\s+me|get|fetch|bring|see)\s+(?:me\s+)?(?:some\s+)?(?:public\s+)?(?:images?|pictures?|photos?|pics?|imgs?)?\s*(?:of|for|about|on)?\s*",
                    "",
                    query_candidate,
                ).strip()
                query_candidate = _legacy.re.sub(r"(?i)\s+(?:too|as\s+well|please|pls)$", "", query_candidate).strip()
                # Strip trailing image and platform words (e.g. "mikasa images" -> "mikasa")
                query_candidate = _legacy.re.sub(
                    r"(?i)\s+(?:images?|imges?|pictures?|photos?|pics?|imgs?|wallpaper|wallpapers?|fanart|art|portrait|drawings?)$",
                    "",
                    query_candidate,
                ).strip()
                query_candidate = _legacy.re.sub(
                    r"(?i)\s+(?:on|from|in)?\s*(?:pinterest|pintrest|pintrens|safebooru|google|bro|please|pls|too|as\s+well)$",
                    "",
                    query_candidate,
                ).strip()
                query_candidate = _legacy.re.sub(r"(?i)^(?:some\s+|me\s+|them\s+|these\s+|those\s+|a\s+few\s+)", "", query_candidate).strip()

                for alias, canonical in sorted(_legacy.CHARACTER_ENTITY_MAP.items(), key=lambda x: -len(x[0])):
                    if _legacy.re.search(rf"\b{_legacy.re.escape(alias)}\b", query_candidate, _legacy.re.IGNORECASE):
                        query_candidate = _legacy.re.sub(rf"\b{_legacy.re.escape(alias)}\b", canonical, query_candidate, flags=_legacy.re.IGNORECASE).strip()
                        break
                if query_candidate.lower() in _legacy.CHARACTER_ENTITY_MAP:
                    query_candidate = _legacy.CHARACTER_ENTITY_MAP[query_candidate.lower()]

                if has_art_platform or is_image_refinement:
                    clean_refine = _legacy.re.sub(r"(?i)\b(bro|and|from|not\s+youtube|not\s+yt|youtube|please|pls|too|like|me|some)\b", "", plain_text).strip()
                    clean_refine = _legacy.re.sub(r"\s+", " ", clean_refine).strip()
                    clean_refine = _legacy.re.sub(r"(?i)\b(pintrens|pintrest)\b", "pinterest", clean_refine)
                    if clean_refine:
                        query_candidate = clean_refine

                is_generic = (
                    not query_candidate
                    or bool(_legacy.re.search(r"(?i)^(?:them|it|these|those|that|this|fetch\s+them|see\s+them|show\s+them|send\s+them|images?|pics?|(?:those|these|that|this|the)\s+(?:anime|shows?|series|movies?|characters?|titles?|ones?|things?)|(?:send\s+)?(?:some\s+)?anime)$", query_candidate))
                    or bool(_legacy.re.search(r"(?i)^(?:i\s+)?(?:just\s+)?(?:want|ont)\s+to\s+.*(?:see|fetch|show|get|send)", query_candidate))
                )

                resolved_query = "" if is_generic else query_candidate
                if not resolved_query and d_state and getattr(d_state, "active_topic", None):
                    clean_top = d_state.active_topic.strip()
                    if clean_top.lower() not in ("anime", "image", "images", "general", "something", "chat"):
                        resolved_query = clean_top
                if not resolved_query and d_state and getattr(d_state, "active_entities", None):
                    for ent in d_state.active_entities:
                        if ent.get("name"):
                            resolved_query = ent["name"]
                            break

                if not resolved_query and session_id:
                    try:
                        history = self.memory.context(session_id)
                        for role, content in reversed(history):
                            if content.strip().casefold() == plain_text.strip().casefold():
                                continue
                            clean_prev = _legacy.re.sub(r"^/[a-zA-Z0-9_-]+\s*", "", content).strip()
                            for alias in _legacy.CHARACTER_ENTITY_MAP:
                                neg_pat = (
                                    r"(?i)\b(?:not|no|stop|forget|leave|don'?t\s+(?:want|mention|search(?:\s+for)?|look(?:\s+for)?|fetch|show|talk(?:\s+about)?))\s+"
                                    r"(?:(?:more|about|searching(?:\s+for)?|looking(?:\s+for)?|fetching|showing|talking(?:\s+about)?)\s+)?"
                                    + _legacy.re.escape(alias)
                                    + r"\b|\b"
                                    + _legacy.re.escape(alias)
                                    + r"\s+(?:mat|nahi|nhi|na|haina|chaidaina)\b"
                                )
                                clean_prev = _legacy.re.sub(neg_pat, " ", clean_prev).strip()
                                if _legacy.re.search(rf"\b{_legacy.re.escape(alias)}\b", clean_prev, _legacy.re.IGNORECASE):
                                    resolved_query = _legacy.CHARACTER_ENTITY_MAP[alias]
                                    break
                            if resolved_query:
                                break
                            if role == "user":
                                topic_m = _legacy.re.search(r"(?i)\b(?:about|for|on)\s+([a-zA-Z0-9\s:_-]{3,60})", clean_prev)
                                if topic_m:
                                    resolved_query = topic_m.group(1).strip()
                                    break
                            elif role == "assistant":
                                title_matches = _legacy.re.findall(r"(?:[“\"'\*]{1,2}|(?:\b(?:titled|watch|anime)\s+))([A-Z][a-zA-Z0-9: \-]{3,35})(?:[”\"'\*]{1,2}|\b)", clean_prev)
                                if title_matches:
                                    resolved_query = title_matches[0].strip()
                                    break
                                for _ in range(3):
                                    clean_prev = _legacy.re.sub(
                                        r"(?i)^(?:like|please|pls|can\s+you|could\s+you|sho\s+me|show\s+me|give\s+me|get\s+me|some|who is|what is|tell me about|explain|describe)\s+",
                                        "",
                                        clean_prev,
                                    ).strip()
                                clean_prev = _legacy.re.sub(r"(?i)\s+(?:too|as\s+well|please|pls)$", "", clean_prev).strip()
                                img_match = _legacy.re.search(r"^(.*?)(?:\s+images?(?:\s+of|\s+from)?\s*(.*))?$", clean_prev, _legacy.re.I)
                                if img_match and img_match.group(1).strip():
                                    subject = img_match.group(1).strip()
                                    extra = (img_match.group(2) or "").strip()
                                    resolved_query = f"{subject} {extra}".strip()
                                    break
                                elif clean_prev and not _legacy.re.search(r"^(?:images?|pictures?|fetch them|see them)$", clean_prev, _legacy.re.I):
                                    resolved_query = clean_prev
                                    break
                    except Exception:
                        pass

                final_query = resolved_query or query_candidate or plain_text or text
                final_query = _legacy.re.sub(r"(?i)^\s*(?:what\s+about|how\s+about|what\s+of|and\s+what\s+about|and|now)\s+", "", final_query).strip()
                for alias, canonical in sorted(_legacy.CHARACTER_ENTITY_MAP.items(), key=lambda x: -len(x[0])):
                    neg_pat = (
                        r"(?i)\b(?:not|no|stop|forget|leave|don'?t\s+(?:want|mention|search(?:\s+for)?|look(?:\s+for)?|fetch|show|talk(?:\s+about)?))\s+"
                        r"(?:(?:more|about|searching(?:\s+for)?|looking(?:\s+for)?|fetching|showing|talking(?:\s+about)?)\s+)?"
                        + _legacy.re.escape(alias)
                    )
                    if _legacy.re.search(neg_pat, final_query):
                        final_query = _legacy.re.sub(neg_pat, " ", final_query).strip()
                        continue
                    if _legacy.re.search(rf"\b{_legacy.re.escape(alias)}\b", final_query, _legacy.re.IGNORECASE):
                        final_query = _legacy.re.sub(rf"\b{_legacy.re.escape(alias)}\b", canonical, final_query, flags=_legacy.re.IGNORECASE).strip()
                        break
                if final_query.lower() in _legacy.CHARACTER_ENTITY_MAP:
                    final_query = _legacy.CHARACTER_ENTITY_MAP[final_query.lower()]
                canonical_subject = final_query.title()

            # Whatever named this subject, a sentence is not one: measured in the
            # browser with an existing conversation, the compiler resolved the
            # turn to the user's own echoed words and the caption read
            # "Found 6 relevant i want pics of tokyo ghoul images.".
            # He has to get "20 images" out of the tool that searches, not just
            # out of the tool that draws; a hard-coded 6 here capped every ask.
            fetch_count = _legacy._image_fetch_count(plain_text or text)
            compiled = compiled_image_query_parameters({"query": final_query, "count": fetch_count})
            final_query = str(compiled.get("query") or final_query)
            canonical_subject = str(compiled.get("canonicalSubject") or canonical_subject)

            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="image_search",
                parameters={"query": final_query, "count": fetch_count, "canonicalSubject": canonical_subject},
            ))

            if _legacy.re.search(r"[\u0900-\u097F]", plain_text):
                plan.displayText = f"यहाँ {canonical_subject} की कुछ तस्वीरें हैं! ✨"
                plan.spokenText = f"यहाँ {canonical_subject} की कुछ तस्वीरें हैं!"
                plan.language = "hi-IN"
            else:
                plan.displayText = f"Found {fetch_count} relevant {canonical_subject} images."
                plan.spokenText = f"Found {fetch_count} relevant {canonical_subject} images."
                plan.language = "en-US"
            plan.emotion = _legacy.Emotion(primary="happy", intensity=0.7, valence=0.7, arousal=0.5)

        image_command = bool(
            _legacy.re.search(r"\b(?:generate|create|make|draw|paint|render|बनाओ|बनाऊ|बनाइदेऊ|गर)\b.*\b(?:image|images|picture|pictures|photo|photos|portrait|artwork|wallpaper|चित्र|तस्वीर)\b", unquoted, _legacy.re.I)
            or _legacy.re.search(r"\b(?:image|images|picture|pictures|photo|photos|चित्र|तस्वीर)\s+(?:generate|create|make|draw|करो|गर)\b", unquoted, _legacy.re.I)
            or _legacy.re.search(r"^\s*(?:(?:hey\s+)?hinaa?[\s,]+)?(?:please\s+)?(?:draw|paint)\s+[a-z0-9]", unquoted, _legacy.re.I)
            or (
                _legacy.re.search(r"^\s*(?:(?:hey\s+)?hinaa?[\s,]+)?(?:please\s+)?(?:generate|draw|paint|render|create)\s+", unquoted, _legacy.re.I)
                and any(k in unquoted.lower() for k in ("hina", "hinaa", *_legacy.CHARACTER_ENTITY_MAP))
            )
            or (
                bool(_legacy.re.search(r"\b(?:same\s+one|use\s+this|use\s+that|use\s+this\s+image)\b", unquoted, _legacy.re.I))
                and bool(_legacy.re.search(r"\b(?:darker|brighter|better|variation|different|in\s+|with\s+|wearing\s+|sitting\s+|standing\s+|looking\s+|smiling)\b", unquoted, _legacy.re.I))
            )
            or is_command(
                [
                    r"^\s*(please\s+)?(generate|create|make|draw|paint|render|बनाओ|बनाऊ|बनाइदेऊ)\b",
                    r"^\s*(?:\d+|one|two|three|four|चार|एक|दुई|एउटा)?\s*(?:fast\s+|quality\s+)?(?:images?|pictures?|photos?|चित्र|तस्वीर)\s+(?:generate|create|make|करो|गर)\b",
                    r"^\s*(?:generate|create|make|बनाओ|बनाऊ|बनाइदेऊ)\b.*(?:image|picture|photo|चित्र|तस्वीर)",
                ],
                target=r"\b(image|images|picture|pictures|photo|photos|portrait|artwork|variation|variations)\b|चित्र|तस्वीर",
            )
        )
        if image_command and not any(t.toolName == "image_generate" for t in plan.toolRequests):
            prompt_str = plain_text
            prompt_str = _legacy.re.sub(
                r"(?i)^\s*(?:(?:hey\s+)?hinaa?[\s,]+)?(?:please\s+)?(?:can\s+you\s+)?(?:could\s+you\s+)?"
                r"(?:generate|create|make|draw|paint|render)\s+(?:me\s+)?"
                r"(?:\d{1,2}\s*(?:(?:or|to|-|,)\s*\d{1,2})?\s+)?"
                r"(?:an?\s+)?(?:image|picture|photo|portrait)s?\s*(?:of\s+)?",
                "",
                prompt_str,
            ).strip()
            prompt_str = _legacy.re.sub(
                r"(?i)\s+(?:image|picture|photo|portrait|artwork|wallpaper)s?$",
                "",
                prompt_str,
            ).strip()
            prompt_str = _legacy.re.sub(r"(?i)\b(?:please|pls|hinaa?)\b", "", prompt_str).strip()
            clean_prompt = prompt_str or plain_text or text
            # Expand known character names to canonical full names for better image quality
            # e.g. "gojo" → "Gojo Satoru", "mikasa" → "Mikasa Ackerman"
            clean_prompt_lower = clean_prompt.lower()
            for alias, canonical in sorted(_legacy.CHARACTER_ENTITY_MAP.items(), key=lambda x: -len(x[0])):
                pattern = r"\b" + _legacy.re.escape(alias) + r"\b"
                if _legacy.re.search(pattern, clean_prompt_lower, _legacy.re.IGNORECASE):
                    clean_prompt = _legacy.re.sub(pattern, canonical, clean_prompt, flags=_legacy.re.IGNORECASE)
                    break

            img_count = 1
            count_m = _legacy.re.search(r"\b(\d+)\s*(?:images?|pictures?|photos?|variations?|series)\b", lower_text)
            if count_m:
                img_count = min(max(1, int(count_m.group(1))), 10)
            elif _legacy.re.search(r"\b(?:series\s+of\s+images?|image\s+series|multiple\s+images?|few\s+images?)\b", lower_text):
                img_count = 3
            elif _legacy.re.search(r"\b(?:two|pair\s+of)\s+(?:images?|pictures?|photos?)\b", lower_text):
                img_count = 2
            elif _legacy.re.search(r"\b(?:three)\s+(?:images?|pictures?|photos?)\b", lower_text):
                img_count = 3
            elif _legacy.re.search(r"\b(?:four)\s+(?:images?|pictures?|photos?)\b", lower_text):
                img_count = 4

            image_parameters: dict[str, object] = {
                "prompt": clean_prompt,
                "count": img_count,
                "mode": "quality",
                "strategy": "variations",
            }
            lower_prompt = f"{clean_prompt.lower()} {lower_text}"
            if _legacy.re.search(r"\b(ultra|hd|high quality|quality|poster|wallpaper|print)\b", lower_prompt):
                image_parameters["mode"] = "ultra" if "ultra" in lower_prompt else "quality"
            if _legacy.re.search(r"\b(anime|manga|mangaka|mangal|एनिमे)\b|cel ?shad", lower_prompt, _legacy.re.IGNORECASE):
                image_parameters["style"] = "anime"
            elif _legacy.re.search(r"\b(photorealistic|realistic|photo real|dslr|portrait photo)\b", lower_prompt):
                image_parameters["style"] = "realistic"
            elif _legacy.re.search(r"\b(cinematic|movie|film|trailer|poster)\b", lower_prompt):
                image_parameters["style"] = "cinematic"
            elif _legacy.re.search(r"\b(3d|render|octane|cgi)\b", lower_prompt):
                image_parameters["style"] = "3d-art"
            elif _legacy.re.search(r"\b(watercolor|painting|canvas art)\b", lower_prompt):
                image_parameters["style"] = "watercolor"

            # Reference image and subject entity resolution from dialogue state or cross-session memory
            ref_asset_id = None
            ref_entity = None
            if d_state:
                if d_state.selected_asset:
                    ref_asset_id = d_state.selected_asset.get("asset_id") or d_state.selected_asset.get("selected_asset_id")
                    ref_entity = d_state.selected_asset.get("canonical_subject")
                if not ref_asset_id:
                    from hinaa_api.dialogue_state import AssetReferenceResolver
                    ref_asset_id = AssetReferenceResolver.resolve_asset_id(unquoted, d_state)
                if not ref_entity:
                    candidates = [d_state.active_topic]
                    if d_state.active_entities and isinstance(d_state.active_entities[0], dict):
                        candidates.append(d_state.active_entities[0].get("name"))
                    # subject_entity is who or what is in the picture, and it feeds
                    # reference resolution and asset memory. Measured live: the
                    # dialogue-state topic held his sentence verbatim, so
                    # `generate mikasa images` was filed as the subject. A request
                    # verb or the deliverable's own name means that candidate is a
                    # sentence, not a subject, so the next one gets the chance and
                    # an invented subject never reaches the job.
                    ref_entity = next(
                        (
                            candidate.strip()
                            for candidate in candidates
                            if isinstance(candidate, str)
                            and candidate.strip()
                            and not _legacy.re.search(
                                r"(?i)\b(generate|create|make|draw|render|show|send|design|please"
                                r"|image|images|picture|pictures|photo|photos|pic|pics|wallpaper|wallpapers)\b",
                                candidate,
                            )
                        ),
                        None,
                    )

            if not ref_asset_id and self.cross_session_retriever and uid:
                try:
                    evidences = self.cross_session_retriever.retrieve_relevant_context(uid, text, conversation_id=convo_id)
                    for ev in evidences:
                        if ev.source_type == "approved_asset" and ev.metadata and ev.metadata.get("asset_id"):
                            ref_asset_id = ev.metadata["asset_id"]
                            ref_entity = ev.metadata.get("entity") or ref_entity
                            break
                except Exception:
                    pass

            if ref_asset_id:
                image_parameters["reference_images"] = [ref_asset_id]
                image_parameters["reference_asset_id"] = ref_asset_id
            if ref_entity:
                image_parameters["subject_entity"] = ref_entity

            # “Use that reference / like the images you found”
            reference_led = _legacy.re.search(
                r"(?i)\b(based on|using|like|from)\s+(?:the\s+|that\s+|this\s+)?(?:same\s+)?"
                r"(?:earlier\s+|previous\s+|last\s+)?(?:reference(?:\s+image)?|image|picture|photo|result)\b",
                lower_text,
            ) or _legacy.re.search(r"(?i)\bउसी\s+(?:तस्वीर|चित्र|रेफरेन्स)\b", lower_text)
            if reference_led:
                named = _legacy.re.search(
                    r"(?i)(?:of|for|about|बाबत|को|की)\s+([A-Z][\w .,'-]{1,48}?)(?:\s+(?:based|using|like|image|picture|photo)\b|[.!?]\s*$|$)",
                    text,
                )
                subject = (named.group(1) if named else "").strip(" .,'")
                if not subject:
                    proper = _legacy.re.search(r"\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,3})\b", text)
                    subject = proper.group(1) if proper else ""
                if subject:
                    image_parameters["reference_query"] = subject
            plan.toolRequests.append(_legacy.ToolRequest(toolName="image_generate", parameters=image_parameters))

        is_web_explicit = bool(_legacy.re.search(r"\b(web|online|with\s+sources?)\b", lower_text))
        deep_research_command = not is_web_explicit and is_command(
            [
                r"^\s*(please\s+)?(deep\s*[- ]?research|dig\s+into\b|find\s+everything\s+about\b|fetch\s+(?:details|info)\s+about\b|tell\s+me\s+everything\s+about\b)",
                r"\b(deep\s+research|full\s+report|detailed\s+research)\b",
                r"(?i)^(?:बुझ|अध्यन|विस्तार(?:मा)?\s+बुझ)",
            ],
            target=r"\b(deep\s+research|full\s+report|detailed\s+research|everything|विस्तार)\b|अध्यन|बुझ",
        )
        if deep_research_command and not any(t.toolName == "deep_research" for t in plan.toolRequests):
            topic = _legacy.re.sub(
                r"(?i)^\s*(?:please\s+)?(?:deep\s*[- ]?research|research\s+(?:on\s+|into\s+|me\s+)?|investigate\b|dig\s+into\b|fetch\s+(?:details|info)\s+about\s+|tell\s+me\s+|find\s+)?(?:everything|all\s+the\s+details|details|info)?\s*(?:about|on|of|for)?\s*",
                "",
                text,
            ).strip(" :.!?，,")
            if topic:
                plan.toolRequests.append(_legacy.ToolRequest(
                    toolName="deep_research",
                    parameters={"topic": topic, "depth": 20},
                ))

        pdf_command = bool(
            _legacy.re.search(r"\b(?:make|create|generate|give\s+me|build|write|download|export|prepare)\s+(?:me\s+)?(?:a\s+)?(?:the\s+)?(?:pdf|document|report|docx?)\b", unquoted, _legacy.re.I)
            or _legacy.re.search(r"\b(?:the|that|this)\s+(?:pdf|docx?|document|report)\b", unquoted, _legacy.re.I)
            or _legacy.re.search(r"\b(?:pdf|docx?|document|report)\s+(?:file|document|of|on|about|for|bro|please|dinu|chahiye|format)\b", unquoted, _legacy.re.I)
            or _legacy.re.search(r"\b(?:assignment|report|paper|summary|dossier)\s+(?:pdf|docx?|document)\b", unquoted, _legacy.re.I)
            or _legacy.re.search(r"\b(?:pdf|docx?|document)\s+(?:banao|banau|dinu)\b", unquoted, _legacy.re.I)
            or _legacy.re.search(r"\b(?:advanced\s+pdf|high-level\s+pdf|pdf\s+format|document\s+format)\b", unquoted, _legacy.re.I)
            or (_legacy.re.search(r"\b(?:create|make|generate|build|write|prepare)\b[^.?!]*\b(?:document|report|pdf|docx)\b", unquoted, _legacy.re.I) and not _legacy.re.search(r"\b(?:slide|presentation|deck)\b", unquoted, _legacy.re.I))
        )
        if pdf_command and not any(t.toolName == "pdf_generate" for t in plan.toolRequests):
            from hinaa_api.models import safe_extract_display_text

            topic_str = plain_text
            topic_str = _legacy.re.sub(r"(?i)\b(?:like|please|pls|hina|bro|babe|can\s+you|could\s+you)\b", "", topic_str).strip()
            topic_str = _legacy.re.sub(r"(?i)\b(?:i\s+need\s+to\s+complete\s+my\s+assignment|my\s+topic\s+is)\b", "", topic_str).strip()
            # If the user specified "document about X" or "pdf on Y", extract the topic directly
            doc_topic_m = _legacy.re.search(r"(?i)\b(?:about|on|regarding|for)\s+([a-zA-Z0-9\s:_-]{3,80}?)(?:\s*[,.!?]|\s+(?:properly|not\s+like|don'?t|dont|make\s+it|designed\s+with|format\b)|\s*$)", topic_str)
            extracted_doc_topic = doc_topic_m.group(1).strip() if (doc_topic_m and len(doc_topic_m.group(1).strip()) >= 3) else ""
            topic_str = _legacy.re.sub(r"(?i)\b(?:make|create|generate|give\s+me|build|write|download|export|prepare)\s+(?:me\s+)?(?:a\s+)?(?:the\s+)?(?:pdf|document|report|docx?)\s*(?:and\s+give\s+me)?\s*(?:based\s+on|about|of|on|for)?\b", "", topic_str).strip()
            topic_str = _legacy.re.sub(r"(?i)\b(?:make|give\s+me)\s+a?\s*(?:pdf|document|report)\s*(?:based\s+on|about|of|on|for)?\b", "", topic_str).strip()
            topic_str = _legacy.re.sub(r"(?i)\b(?:the\s+)?(?:pdf|document|report)\s*(?:file|document|banao|banau|dinu|bro|please|pls)?\s*(?:based\s+on|about|of|on|for)?\b", "", topic_str).strip()
            topic_str = _legacy.re.sub(r"[\"']", "", topic_str).strip()
            topic_str = _legacy.re.sub(r"[^\w\s-]", "", topic_str).strip()
            topic_str = _legacy.re.sub(r"\s+", " ", topic_str).strip()
            if extracted_doc_topic:
                topic_str = extracted_doc_topic

            is_referential = (
                not topic_str
                or len(topic_str) < 4
                or topic_str.lower() in {"it", "this", "that", "the", "pdf", "file", "document", "report", "the pdf", "this pdf", "that pdf"}
                or bool(
                    _legacy.re.search(
                        r"(?i)^(?:based\s+on\s+)?(?:that|this|it|her|the\s+above|above|same|previous|last|what\s+you\s+(?:said|wrote|generated)|report|the\s+report|thr\s+report)(?:\s+(?:assignment|report|paper|doc|document|topic|conversation))?$",
                        topic_str,
                    )
                )
                or bool(
                    _legacy.re.search(
                        r"(?i)^(?:the|that|this|my|her)?\s*(?:assignment|report|paper|doc|document|notes|topic)$",
                        topic_str,
                    )
                )
            )

            extracted_content = ""
            resolved_topic = ""

            # Check conversation context and dialogue state if referential or empty
            if session_id:
                try:
                    if self.dialogue_state_service is not None:
                        d_state = self.dialogue_state_service.load(session_id, user_id)
                        if d_state and d_state.active_topic:
                            resolved_topic = d_state.active_topic
                        elif d_state and d_state.slots.get("topic"):
                            resolved_topic = str(d_state.slots["topic"])
                        elif d_state and d_state.slots.get("subject"):
                            resolved_topic = str(d_state.slots["subject"])

                    history = self.memory.context(session_id)
                    for role, hist_content in reversed(history):
                        if hist_content.strip().casefold() == plain_text.strip().casefold():
                            continue
                        clean_text = safe_extract_display_text(hist_content).strip()
                        if role == "assistant" and len(clean_text) > 80 and not extracted_content:
                            extracted_content = clean_text
                            # Extract topic from title or header if available
                            title_m = _legacy.re.search(r"^#{1,3}\s+(?:📄\s*)?([^\n]+)", clean_text)
                            if title_m and not resolved_topic:
                                raw_t = title_m.group(1).strip()
                                raw_t = _legacy.re.sub(r"(?i)\b(?:assignment|report|overview|guide|breakdown|document)\b", "", raw_t).strip(" :-")
                                if len(raw_t) >= 3:
                                    resolved_topic = raw_t
                        elif role == "user" and not resolved_topic:
                            clean_user = _legacy.re.sub(r"^/[a-zA-Z0-9_-]+\s*", "", clean_text).strip()
                            clean_user = _legacy.re.sub(r"(?i)\b(?:assignment|complete|karna\s+hai|help\s+me|tell\s+me\s+about|what\s+is|explain|topic\s+is)\b", "", clean_user).strip()
                            clean_user = _legacy.re.sub(r"[?!.,]", "", clean_user).strip()
                            if len(clean_user) >= 3 and not _legacy.re.search(r"(?i)^(?:pdf|hi|hey|hello|yes|no|ok|okay|ha|haan)$", clean_user):
                                resolved_topic = clean_user
                except Exception:
                    pass

            if not is_referential and topic_str:
                final_topic = topic_str
            elif resolved_topic:
                final_topic = resolved_topic
            else:
                final_topic = "Comprehensive Academic Research"

            # Clean topic typos
            final_topic = _legacy.re.sub(r"(?i)\bcryptogrpic\b", "Cryptography", final_topic)
            final_topic = _legacy.re.sub(r"(?i)\bcryptogrp[a-z]*\b", "Cryptography", final_topic)
            final_topic = _legacy.re.sub(r"(?i)\bww2\b", "World War II", final_topic)
            final_topic = _legacy.re.sub(r"(?i)\bwwii\b", "World War II", final_topic)
            final_topic = _legacy.re.sub(r"(?i)\bww1\b", "World War I", final_topic)

            clean_display_title = final_topic.strip().title()
            if clean_display_title.lower() in {"it", "it.", "this", "that", "pdf"} or len(clean_display_title) <= 2:
                clean_display_title = resolved_topic.strip().title() if resolved_topic else "Research Document"
            clean_display_title = clean_display_title.rstrip(" .;,!?")
            if clean_display_title.lower().endswith(("assignment", "report", "document")):
                doc_title = clean_display_title
            else:
                doc_title = f"{clean_display_title} Report"

            # A proposal is not a progress report. This copy used to read
            # "I'm typesetting ... from a pass I am running now" while the
            # execute call had already answered DOCUMENT_NO_SOURCE, so the
            # bubble contradicted the refusal card next to it.
            if extracted_content:
                body_clause = (
                    "Its pages will be the write-up already in our conversation, so nothing new "
                    "has to be researched."
                )
                closing = "The card shows up here only once the file actually exists."
                spoken_source = "from what we already wrote here"
            else:
                body_clause = (
                    "Its pages have to come from a live research pass, which starts the moment this "
                    "action runs."
                )
                closing = (
                    "If that pass finds nothing usable, no file gets written and you will see that "
                    "here instead of a filled template."
                )
                spoken_source = "but its pages have to come from a live research pass first"

            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="pdf_generate",
                parameters={
                    "topic": final_topic,
                    "title": doc_title,
                    "category": "Research Report",
                    "content": extracted_content,
                },
            ))

            plan.displayText = (
                f"### 📄 PDF: {clean_display_title}\n\n"
                f"**{doc_title}** is ready to build. {body_clause} The document builder only lays "
                f"material out — it adds no sections, facts, or references of its own.\n\n"
                f"• **Title**: {doc_title}\n"
                f"• **Category**: Research Report\n"
                f"• **Layout**: ReportLab PDF with running header and page numbers\n\n"
                f"{closing}"
            )
            plan.spokenText = (
                f"Your {final_topic} PDF is ready to build {spoken_source} — "
                f"the card shows up here only if the file really gets written."
            )
            plan.language = "en-US"
            plan.emotion = _legacy.Emotion(primary="happy", intensity=0.8, valence=0.8, arousal=0.5)

        slides_command = bool(
            _legacy.re.search(
                r"\b(?:make|create|generate|give\s+me|build|prepare|design)\b[^.?!]*\b(?:slides?|presentations?|decks?|pitch\s*decks?|powerpoint|pptx)\b",
                unquoted,
                _legacy.re.I,
            )
            or _legacy.re.search(r"\b(?:slides?|presentation|deck)\s+(?:on|about|for|banao|banau|dinu|chahiye)\b", unquoted, _legacy.re.I)
        )
        if slides_command and not any(t.toolName in ("create_gamma_presentation", "document_generate") for t in plan.toolRequests):
            topic_str = plain_text
            topic_str = _legacy.re.sub(r"(?i)\b(?:like|please|pls|hina|bro|babe|can\s+you|could\s+you)\b", "", topic_str).strip()
            slide_topic_m = _legacy.re.search(r"(?i)\b(?:about|on|regarding|for)\s+([a-zA-Z0-9\s:_-]{3,80}?)(?:\s*[,.!?]|\s+(?:properly|not\s+like|don'?t|dont|make\s+it|designed\s+with|format\b)|\s*$)", topic_str)
            if slide_topic_m and len(slide_topic_m.group(1).strip()) >= 3:
                final_slide_topic = slide_topic_m.group(1).strip()
            else:
                topic_str = _legacy.re.sub(r"(?i)\b(?:make|create|generate|give\s+me|build|prepare|design)\s+(?:me\s+)?(?:a\s+)?(?:the\s+)?(?:slide\s*deck|slides?|presentation|deck|pitch\s*deck|powerpoint|pptx)\s*(?:and\s+give\s+me)?\s*(?:based\s+on|about|of|on|for)?\b", "", topic_str).strip()
                topic_str = _legacy.re.sub(r"[\"']", "", topic_str).strip()
                topic_str = _legacy.re.sub(r"[^\w\s-]", "", topic_str).strip()
                topic_str = _legacy.re.sub(r"\s+", " ", topic_str).strip()
                final_slide_topic = topic_str if len(topic_str) >= 3 else "Executive Presentation"

            clean_slide_title = final_slide_topic.strip().title()
            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="create_gamma_presentation",
                parameters={
                    "topic": final_slide_topic,
                    "title": f"{clean_slide_title} Deck",
                    "format": "presentation",
                    "export_as": "pptx",
                    "num_cards": 8,
                },
            ))
            plan.displayText = (
                f"### 📊 Presentation: {clean_slide_title}\n\n"
                f"**{clean_slide_title} Deck** is compiling with executive slide layouts.\n\n"
                f"• **Topic**: {final_slide_topic}\n"
                f"• **Format**: PowerPoint (.pptx) Executive Deck\n"
                f"• **Cards/Slides**: 8 Designed Slides\n\n"
                f"The download and preview card will appear as soon as the file is rendered."
            )
            plan.spokenText = f"I'm compiling your {final_slide_topic} presentation slides right now."
            plan.language = "en-US"
            plan.emotion = _legacy.Emotion(primary="happy", intensity=0.8, valence=0.8, arousal=0.5)

        if not any(t.toolName in {"browser_navigate", "browser_execute_task"} for t in plan.toolRequests):
            destination = self._direct_web_destination(text)
            if destination:
                # A direct destination is a single owned navigation, not an
                # autonomous browser sub-agent task.  It creates one page only.
                plan.toolRequests.append(_legacy.ToolRequest(
                    toolName="browser_navigate",
                    parameters={"url": destination},
                ))

        has_substantive_answer = bool(
            getattr(plan, "displayText", None) and len(str(plan.displayText).strip()) > 30
        )

        cited_answer_command = is_command(
            [r"^\s*(please\s+)?(answer with sources|give (?:me )?a cited answer|verify online)\b"],
            target=r"\b(sources?|citations?|online|web|internet)\b|वेब|स्रोत",
        )
        if (
            cited_answer_command
            and not has_substantive_answer
            and not any(t.toolName == "web_answer" for t in plan.toolRequests)
        ):
            prompt_str = _legacy.re.sub(
                r"(?i)^\s*(?:please\s+)?(?:answer with sources|give (?:me )?a cited answer|verify online)\s*(?:for|about|:)?\s*",
                "",
                text,
            ).strip()
            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="web_answer",
                parameters={"query": prompt_str or text},
            ))

        extract_command = is_command(
            [r"^\s*(please\s+)?(read|extract|summarize)\b"],
            target=r"https?://[^\s]+",
        )
        if (
            extract_command
            and not has_substantive_answer
            and not any(t.toolName == "web_extract" for t in plan.toolRequests)
        ):
            urls = _legacy.re.findall(r"https?://[^\s]+", text)
            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="web_extract",
                parameters={"urls": urls[:5]},
            ))

        finance_command = is_command(
            [r"^\s*(please\s+)?(?:financial|finance) research\b"],
            target=r"\b(finance|financial|earnings|filing|stock|market|company)\b",
        )
        if (
            finance_command
            and not has_substantive_answer
            and not any(t.toolName == "finance_research" for t in plan.toolRequests)
        ):
            prompt_str = _legacy.re.sub(r"(?i)^\s*(?:please\s+)?(?:financial|finance) research\s*(?:on|about|:)?\s*", "", text).strip()
            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="finance_research",
                parameters={"query": prompt_str or text, "effort": "deep"},
            ))

        deep_research_command = is_command(
            [r"^\s*(please\s+)?(search and research|research|investigate|compare with sources|deep research)\b"],
            target=r"\b(web|internet|online|sources?|citations?|documentation|current|breakthrough|quantum|computing|technology|science|news|ai|market|development|history|theory)\b|वेब|स्रोत",
        )
        if (
            deep_research_command
            and not has_substantive_answer
            and not any(t.toolName == "web_research" for t in plan.toolRequests)
        ):
            prompt_str = _legacy.re.sub(
                r"(?i)^\s*(?:please\s+)?(?:search and research|research|investigate|compare with sources|deep research)\s*(?:the web for|online|with sources|about|into|on|:)?\s*",
                "",
                text,
            ).strip()
            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="web_research",
                parameters={"query": prompt_str or text, "effort": "lite"},
            ))

        search_command = is_command(
            [
                r"^\s*(please\s+)?(search the web for|look up|find information about|google search for|खोज|खोज्नुहोस्)\b",
                r"\b(give me|find me|show me|get me|fetch me)\b.*\b(links?|sites?|websites?|urls?|results?)\b",
                r"\b(latest|current|recent|new|best|top|popular)\b.*\b(sites?|websites?|links?|platforms?|services?|apps?)\b",
                r"\b(where can I|how can I|where to)\b.*\b(watch|stream|see|find|get)\b",
                r"\b(recommend|suggest|list)\b.*\b(sites?|websites?|links?|platforms?|services?)\b",
                r"\b(streaming|anime|movie|music|video)\b.*\b(sites?|websites?|links?|platforms?)\b",
                r"\b(search|find|look)\b.*\b(for|about|on)\b",
            ],
            target=r"\b(web|internet|online|google|documentation|sources?|links?|sites?|websites?|find|search|latest|current|recent|best|top|watch|stream|recommend|anime|movie|music|video)\b|वेब|इन्टरनेट|खोज",
        )
        if (
            search_command
            and not has_substantive_answer
            and not any(t.toolName == "web_search" for t in plan.toolRequests)
        ):
            prompt_str = _legacy.re.sub(
                r"(?i)^\s*(?:please\s+)?(?:search the web for|look up|find information about|google search for)\s+",
                "",
                text,
            ).strip()
            plan.toolRequests.append(_legacy.ToolRequest(
                toolName="web_search",
                parameters={"query": prompt_str or text},
            ))
