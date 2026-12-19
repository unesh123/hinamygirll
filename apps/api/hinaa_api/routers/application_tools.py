"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_tools(_context):
    @_context.app.get("/v1/workspace/identity")
    async def workspace_identity(
        request: _legacy.Request,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        user_id = auth.user_id if auth else _context._workspace_user_id(request)
        return {"userId": user_id}

    @_context.app.get("/v1/tools/poll")
    @_context.app.get("/api/v1/tools/poll")
    async def poll_tool(request: _legacy.Request, job_id: str) -> dict[str, _legacy.Any]:
        from hinaa_api.persistence.db import get_session_factory
        from hinaa_api.persistence.orm import GenerationSet, ImageJob
        settings = _context.active_settings

        session_factory = get_session_factory(settings)
        with session_factory() as session:
            gen_set = session.query(GenerationSet).filter_by(id=job_id, user_id=_context._workspace_user_id(request)).first()
            if not gen_set:
                raise _legacy.HTTPException(status_code=404, detail="Job not found")

            jobs = session.query(ImageJob).filter_by(generation_set_id=job_id).order_by(ImageJob.created_at.asc()).all()
            if not jobs:
                return {"id": job_id, "status": "processing", "images": [], "total": 0}

            images: list[str] = []
            slots: list[dict[str, _legacy.Any]] = []
            failures: list[str] = []
            active = False
            for index, job in enumerate(jobs, start=1):
                source = f"/api/v1/generated-images/{job.id}" if job.status == "completed" and job.file_path else None
                if source:
                    images.append(source)
                if job.status in {"pending", "queued", "processing"}:
                    active = True
                if job.status in {"failed", "cancelled"}:
                    failures.append(f"Image {index} {job.status}")
                slots.append({
                    "id": job.id,
                    "index": index,
                    "status": job.status,
                    "seed": job.seed,
                    "width": job.width,
                    "height": job.height,
                    "promptId": job.comfy_prompt_id,
                    "url": source,
                })
            if not active and images:
                cid = (
                    request.query_params.get("conversation_id")
                    or request.headers.get("x-conversation-id")
                    or gen_set.conversation_id
                )
                try:
                    from hinaa_api.media.resolver import MediaResolver
                    from hinaa_api.dialogue_state import EntityReferenceResolver
                    resolver = MediaResolver()
                    new_asset_ids = []
                    for img_url in images:
                        res = await resolver.resolve(img_url)
                        if res and res.asset_id:
                            new_asset_ids.append(res.asset_id)
                    if cid and _context.service.dialogue_state_service:
                        uid = _context._workspace_user_id(request)
                        d_state = _context.service.dialogue_state_service.load(cid, uid)
                        for aid in new_asset_ids:
                            if aid not in d_state.last_generated_asset_ids:
                                d_state.last_generated_asset_ids.append(aid)
                            if not any(a.get("asset_id") == aid for a in d_state.active_assets):
                                d_state.active_assets.append({
                                    "asset_id": aid,
                                    "url": f"/api/v1/assets/{aid}",
                                    "type": "image",
                                    "created_at": _legacy.datetime.now(_legacy.timezone.utc).isoformat(),
                                })
                        active_char = EntityReferenceResolver.get_active_character(d_state)
                        d_state.last_assistant_action = {
                            "action": "image_generate",
                            "prompt": gen_set.prompt,
                            "subject": active_char,
                            "asset_ids": new_asset_ids,
                            "completed": True,
                        }
                        d_state.tool_result_sets.append({
                            "result_set_id": job_id,
                            "tool": "image_generate",
                            "ordered_asset_ids": new_asset_ids,
                        })
                        _context.service.dialogue_state_service.save(d_state)
                except Exception:
                    _legacy.logger.warning("Failed to record generated assets in dialogue state during poll_tool", exc_info=True)

            return {
                "id": job_id,
                "status": "processing" if active else ("completed" if images else "failed"),
                "images": images,
                "slots": slots,
                "total": len(jobs),
                "prompt": gen_set.prompt,
                "mode": gen_set.workflow_mode,
                "error": " | ".join(failures) if failures else None,
            }

    @_context.app.get("/v1/tools")
    @_context.app.get("/api/v1/tools")
    async def list_tools() -> list[dict[str, _legacy.Any]]:
        from hinaa_api.tools import load_all_tools
        load_all_tools()
        from hinaa_api.tools.dynamic_tools import sync_dynamic_tools
        sync_dynamic_tools()
        tools = _legacy.registry.get_all_tools(settings=_context.active_settings)
        return [
            {
                "name": t.name,
                "displayName": t.display_name,
                "description": t.description,
                "riskLevel": t.risk_level,
                "requiresConfirmation": t.requires_confirmation,
                "parameters": t.parameters,
                "requiredParameters": t.required_parameters,
                "permissionLevel": t.permission_level,
                "cancellable": t.cancellable,
            }
            for t in tools
        ]

    @_context.app.post("/v1/tools/approvals/confirm")
    @_context.app.post("/api/v1/tools/approvals/confirm")
    async def approve_tool_call(request: _legacy.Request) -> dict[str, _legacy.Any]:
        """The user's sign-off on a pending tool challenge, separate from running it."""
        try:
            payload = await request.json()
        except Exception:
            payload = None
        token = payload.get("approvalToken") if isinstance(payload, dict) else None
        if not isinstance(token, str) or not token or len(token) > 128:
            raise _legacy.HTTPException(status_code=422, detail="approvalToken is required")
        owner = _context._resolved_tool_owner(_context._resolve_user_id(request))
        ok, reason, tool_name = _context.run_approvals.approve(token=token, user_id=owner)
        if not ok:
            _legacy.logger.warning("Rejected tool approval for %s: %s", tool_name or "?", reason)
            raise _legacy.HinaaError(
                "TOOL_APPROVAL_INVALID",
                "That approval request is invalid, expired, or not yours. Ask HINAA to run the action again.",
                403,
                False,
                True,
            )
        return {"status": "approved", "toolName": tool_name}

    @_context.app.post("/v1/tools/execute")
    @_context.app.post("/api/v1/tools/execute")
    async def execute_tool(request: _legacy.Request, body: _legacy.ToolRequest) -> dict[str, _legacy.Any]:
        from hinaa_api.tools.dynamic_tools import sync_dynamic_tools
        sync_dynamic_tools()
        tool_def = _legacy.registry.get_tool(body.toolName, settings=_context.active_settings, include_disabled=True)
        if not tool_def:
            raise _legacy.HTTPException(status_code=404, detail="Tool not found")
        _context.org_gate.authorize_tool(request, body.toolName)
        server_user_id = _context._resolve_user_id(request)
        verdict = _legacy.tool_policy.decide(body.toolName, _context.active_settings,
            request.headers.get("host"), owner_id=server_user_id)
        if not verdict.permitted:
            raise _legacy.HinaaError(verdict.code, verdict.message, 403, False, True)
        _legacy.tool_policy.check_arguments(body.toolName, body.parameters)
        # Identity comes from the server, never the body; resolved once here so
        # the approval token and the execution are bound to the same owner.
        approval_owner = _context._resolved_tool_owner(server_user_id)
        token_redeemed = False
        needs_server_approval = _legacy.requires_server_approval(tool_def, _context.active_settings) and not (
            tool_def.name not in _legacy.ALWAYS_REQUIRE_APPROVAL
            and int(tool_def.risk_tier or 1) < 3
            # The waiver is the owner's explicit opt-in (e.g. HINAA_WHATSAPP_AUTOSEND_TO_ALLOWED)
            # and check_arguments above already refused non-allowlisted targets.
            and _legacy.tool_policy.confirmation_waived(body.toolName)
        )
        if needs_server_approval and not body.approvalToken and (body.idempotencyKey or body.id):
            cached_run = _context.agent_runtime.get_run(
                _context.tool_run_id(approval_owner, body.idempotencyKey or body.id), approval_owner
            )
            if cached_run and cached_run.status == _context.RunStatus.COMPLETED and _context.agent_runtime.get_plan(cached_run.run_id):
                # No new action: the executor validates exact arguments and returns the saved result.
                needs_server_approval = False
        if needs_server_approval:
            # High-risk: a client-sent confirmed/approvalSource proves nothing.
            approvals = _context.run_approvals
            if not body.approvalToken:
                challenge = approvals.issue(
                    user_id=approval_owner, tool_name=tool_def.name, parameters=_legacy._approval_binding(body, request),
                    run_id=_context.tool_run_id(approval_owner,body.idempotencyKey or body.id),
                )
                return _legacy.JSONResponse(
                    status_code=409,
                    content={
                        "status": "approval_required",
                        "code": "TOOL_APPROVAL_REQUIRED",
                        "message": f"Approve the {tool_def.display_name} action before HINAA runs it.",
                        "toolName": tool_def.name,
                        "approvalToken": challenge.token,
                        "runtimeRunId": _context.run_approvals.run_for_token(challenge.token,approval_owner),
                        "expiresAt": challenge.expires_at,
                        "parametersDigest": challenge.parameters_digest,
                        "retryable": False,
                        "userActionRequired": True,
                    },
                )
            ok, reason = approvals.redeem(
                token=body.approvalToken,
                user_id=approval_owner,
                tool_name=tool_def.name,
                parameters=_legacy._approval_binding(body, request),
            )
            if not ok:
                _legacy.logger.warning("Rejected tool approval token for %s: %s", tool_def.name, reason)
                raise _legacy.HinaaError(
                    "TOOL_APPROVAL_INVALID",
                    "That approval is invalid, expired, already used, or for different arguments. Approve the action again.",
                    403,
                    False,
                    True,
                )
            token_redeemed = True
        is_user_approved = token_redeemed or (
            not needs_server_approval and body.confirmed and body.approvalSource == "user"
        )
        is_safe_standing_consent = (
            body.confirmed
            and body.approvalSource == "standing-consent"
            and body.toolName in (
                "image_search",
                "web_search",
                "web_answer",
                "web_research",
                "web_extract",
                "diagnostic_echo",
                "image_generate",
                "pdf_generate",
                "document_generate",
                "create_gamma_presentation",
                "gamma_create",
                "magnific_image_generate",
                "freepik_image_generate",
                "magnific_upscale",
                "freepik_stock_search",
                "browser_cloud_agent",
                "browser_execute_task",
                "browser_navigate",
                "browser_click",
                "browser_type",
                "browser_extract",
                "browser_scroll",
                "browser_press_key",
                "ui_control",
                "computer_operator",
                "app_launch",
                "system_info",
                "search_files",
                "exa_search",
                "exa_get_contents",
                "exa_agent_run",
                "deep_research",
                "coding_agent",
                "clean_room_loop",
                "code_repair",
                "terminal_execute",
                "file_read",
                "directory_list",
                "customgpt_query",
                "codebase_search",
                "subagent_fork",
            )
        )
        if not needs_server_approval and tool_def.requires_confirmation and not (
            is_user_approved or is_safe_standing_consent or _legacy.tool_policy.confirmation_waived(body.toolName)
        ):
            raise _legacy.HinaaError(
                "TOOL_CONFIRMATION_REQUIRED",
                f"Confirm the {tool_def.display_name} action before HINAA runs it.",
                409,
                False,
                True,
            )

        handler = _legacy.registry._handlers.get(body.toolName)
        if not handler:
            raise _legacy.HTTPException(status_code=500, detail="Tool handler not registered")

        from hinaa_api.integrations_hub import mcp_agent_tools
        _mcp_token = mcp_agent_tools.set_user_approved(bool(is_user_approved))
        try:
            import inspect
            from typing import get_type_hints
            from pydantic import BaseModel

            sig = inspect.signature(handler)
            parsed_params = body.parameters.copy()

            # Canonical boundary normalization: attachment identifiers may be
            # sent at the top level by the web client or nested in parameters.
            # Preserve explicit nested values and support both historical names.
            if body.attachment_ids:
                if not parsed_params.get("attachment_ids"):
                    parsed_params["attachment_ids"] = list(body.attachment_ids)
                if not parsed_params.get("attachmentIds"):
                    parsed_params["attachmentIds"] = list(body.attachment_ids)
            if body.reference_images and not parsed_params.get("reference_images"):
                parsed_params["reference_images"] = list(body.reference_images)
            if body.imageUrl and not parsed_params.get("imageUrl"):
                parsed_params["imageUrl"] = body.imageUrl

            # Normalize prompt alias variations if model passed 'description', 'text', 'query', or 'prompt_text'
            if tool_def.name in ("image_generate", "magnific_image_generate", "freepik_image_generate"):
                if "prompt" not in parsed_params:
                    prompt_val = (
                        parsed_params.get("description")
                        or parsed_params.get("text")
                        or parsed_params.get("query")
                        or parsed_params.get("prompt_text")
                    )
                    if prompt_val:
                        parsed_params["prompt"] = str(prompt_val)

            # Normalize browser_execute_task goal if model passed action, url, or task
            if tool_def.name == "browser_execute_task":
                if "goal" not in parsed_params or not parsed_params.get("goal"):
                    goal = parsed_params.get("task") or parsed_params.get("query")
                    if not goal:
                        url = parsed_params.get("url")
                        action = parsed_params.get("action", "navigate")
                        if url:
                            goal = f"{action} to {url}"
                        else:
                            goal = "Browse web and execute user task"
                    parsed_params["goal"] = str(goal)

            # Normalize youtube_playback_request query if model passed song, track, or title
            if tool_def.name == "youtube_playback_request":
                if "query" not in parsed_params or not parsed_params.get("query"):
                    q = (
                        parsed_params.get("song")
                        or parsed_params.get("track")
                        or parsed_params.get("title")
                        or parsed_params.get("text")
                    )
                    if q:
                        parsed_params["query"] = str(q)

            # Sanitize browser_navigate URL
            if tool_def.name == "browser_navigate" and parsed_params.get("url"):
                raw_u = str(parsed_params["url"]).strip()
                if " " in raw_u or "\n" in raw_u or "." not in raw_u:
                    from urllib.parse import quote_plus
                    parsed_params["url"] = f"https://www.google.com/search?q={quote_plus(raw_u)}"

            # Server-resolved owner identity overrides client payload. Both
            # halves have to agree: /v1/tools/poll looks the row up under
            # _workspace_user_id, and when identity is unresolvable the execute
            # side used to leave userId unset, so the handler's own default won
            # and every image was drawn, saved, then reported as not found.
            parsed_params.pop("userId", None)
            parsed_params.pop("user_id", None)
            parsed_params["userId"] = server_user_id or _context.active_settings.dev_auth_subject

            if "conversationId" not in parsed_params:
                conv_id = body.conversationId or request.headers.get("X-Conversation-ID")
                if conv_id:
                    parsed_params["conversationId"] = conv_id

            # P0 FIX — 422 prevention: if web_search is missing its required
            # "query" param, auto-populate from dialogue state active_topic + slots
            # rather than raising 422 and destroying the conversation context.
            if tool_def.name == "web_search" and (
                "query" not in parsed_params or not parsed_params.get("query")
            ):
                try:
                    _conv_id = body.conversationId or request.headers.get("X-Conversation-ID")
                    if _conv_id and getattr(_context.service, "dialogue_state_service", None) is not None:
                        _ds = _context.service.dialogue_state_service.load(_conv_id, _context._workspace_user_id(request))
                        _fallback_query = _ds.get_query_for_active_topic()
                        if _fallback_query:
                            parsed_params["query"] = _fallback_query
                            _legacy.logger.info(
                                "P0: auto-populated web_search query from dialogue state: %r",
                                _fallback_query,
                            )
                except Exception:
                    pass  # Never block a tool call over state-recovery failure

            if tool_def.name == "web_search" and parsed_params.get("query"):
                # The request edge is where his utterance turns into a vendor
                # query, so this is the last gate that can strip the addressee
                # and the command verb before the search actually runs.
                from hinaa_api.media.search_intelligence import compiled_web_query_parameters

                parsed_params = compiled_web_query_parameters(dict(parsed_params))

            # Validate required parameters before invoking handler
            missing = [name for name in tool_def.required_parameters if name not in parsed_params or parsed_params[name] is None]
            if missing:
                raise _legacy.HinaaError(
                    "TOOL_ARGUMENTS_INVALID",
                    f"Missing required argument(s) for {tool_def.display_name}: {', '.join(missing)}.",
                    422,
                    False,
                    True,
                )

            if sig.parameters:
                first_param = list(sig.parameters.values())[0]
                try:
                    param_type = get_type_hints(handler).get(first_param.name, first_param.annotation)
                except (NameError, TypeError):
                    param_type = first_param.annotation
                if inspect.isclass(param_type) and issubclass(param_type, BaseModel):
                    parsed_params = param_type(**parsed_params)

            owner = approval_owner
            with _legacy.genai.tool_call(name=body.toolName, call_id=body.id):
                return await _context._execute_registered_tool(tool_def, handler, parsed_params, body, owner)
        except _legacy.HinaaError:
            raise
        except Exception:
            _legacy.logger.exception("Tool execution failed: %s", body.toolName)
            raise _legacy.HinaaError(
                "TOOL_EXECUTION_FAILED",
                "HINAA could not complete that action. Please try again.",
                502,
                True,
                False,
            ) from None
        finally:
            mcp_agent_tools.reset_user_approved(_mcp_token)

    @_context.app.post("/v1/terminal/execute")
    @_context.app.post("/api/v1/terminal/execute")
    async def execute_terminal_endpoint(request: _legacy.Request) -> dict[str, _legacy.Any]:
        """Execute terminal commands in native OS or Kali Linux WSL with structured security reporting."""
        body = await request.json()
        from hinaa_api.tools.terminal_hands import execute_terminal_hands
        return await execute_terminal_hands(body)
