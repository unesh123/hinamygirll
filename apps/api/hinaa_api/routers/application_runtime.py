"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_runtime(_context):
    async def _wait_image_job(job_id: str, owner: str) -> dict[str, _legacy.Any]:
        from hinaa_api.persistence.orm import GenerationSet, ImageJob
        while True:
            with _legacy.get_session_factory(_context.active_settings)() as session:
                generation = session.query(GenerationSet).filter_by(id=job_id, user_id=owner).first()
                if generation is None:
                    raise _legacy.HinaaError("IMAGE_JOB_NOT_FOUND", "Image job not found for this user.", 404)
                jobs = session.query(ImageJob).filter_by(generation_set_id=job_id).all()
                if jobs and all(job.status not in {"pending", "queued", "processing"} for job in jobs):
                    if any(job.status != "completed" or not job.file_path for job in jobs):
                        raise _legacy.HinaaError("IMAGE_JOB_FAILED", "One or more image outputs failed; inspect the image job.", 502)
                    img_urls = [f"/api/v1/generated-images/{job.id}" for job in jobs]
                    cid = generation.conversation_id
                    try:
                        from hinaa_api.media.resolver import MediaResolver
                        from hinaa_api.dialogue_state import EntityReferenceResolver
                        resolver = MediaResolver()
                        new_asset_ids = []
                        for img_url in img_urls:
                            res = await resolver.resolve(img_url)
                            if res and res.asset_id:
                                new_asset_ids.append(res.asset_id)
                        if cid and _context.service.dialogue_state_service:
                            d_state = _context.service.dialogue_state_service.load(cid, owner)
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
                                "prompt": generation.prompt,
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
                        _legacy.logger.warning("Failed to record generated assets in dialogue state during _wait_image_job", exc_info=True)

                    return {
                        "status": "success",
                        "job_id": job_id,
                        "images": img_urls,
                    }
            await _legacy.asyncio.sleep(1)
    _context._wait_image_job = _wait_image_job

    async def _execute_registered_tool(tool_def, handler, parameters, body, owner):
        import hashlib
        _context.agent_runtime.validator.allowed_tools = {tool.name for tool in _legacy.registry.get_all_tools()}
        key = body.idempotencyKey or body.id
        run_id = (_context.run_approvals.run_for_token(body.approvalToken,owner) if body.approvalToken else None) or _context.tool_run_id(owner,key)
        existing = _context.agent_runtime.get_run(run_id, owner) if (key and run_id) else None
        if not existing and _context.durable_task_bridge and key and run_id:
            try:
                task_data = _context.durable_task_bridge.task_service.get_task(owner, run_id)
                if task_data:
                    existing, _ = _context.durable_task_bridge.resume_from_checkpoint(owner, run_id)
            except Exception:
                pass
        if existing and _context.agent_runtime.get_plan(existing.run_id) is None:
            # A persisted pending-approval run has no execution plan yet.
            existing = None
        if existing:
            previous = _context.agent_runtime.get_plan(existing.run_id)
            prior = previous.steps[0] if previous and previous.steps else None
            normalized = parameters.model_dump(mode="json") if isinstance(parameters, _legacy.BaseModel) else parameters
            normalized = {k: v for k, v in normalized.items() if k not in {"userId", "user_id"}}
            if prior is None or prior.tool_name != tool_def.name or prior.tool_parameters != normalized:
                raise _legacy.HinaaError("IDEMPOTENCY_CONFLICT", "This request key was used for a different action.", 409)
            if prior.result is not None:
                value = prior.result
                return {**value, "runtimeRunId": existing.run_id} if isinstance(value, dict) else value
            raise _legacy.HinaaError("RUN_ALREADY_STARTED", "This action already started. Inspect the existing run before retrying.", 409)

        normalized = parameters.model_dump(mode="json") if isinstance(parameters, _legacy.BaseModel) else parameters
        stored_params = {k: v for k, v in normalized.items() if k not in {"userId", "user_id"}}

        durable_task_id = None
        durable_step_id = None
        if _context.durable_task_bridge is not None:
            task_dict, run, plan = _context.durable_task_bridge.create_durable_agent_run(
                owner_id=owner,
                goal=f"Execute {tool_def.display_name}",
                run_id=run_id,
                conversation_id=body.conversationId,
                task_type="agent_action",
                steps=[
                    {
                        "title": tool_def.display_name,
                        "description": f"Execute {tool_def.name}",
                        "toolCallIds": [tool_def.name],
                    }
                ],
                metadata={"toolName": tool_def.name, "parameters": stored_params, "idempotencyKey": key},
            )
            durable_task_id = task_dict["id"]
            durable_step_id = task_dict["steps"][0]["id"] if task_dict.get("steps") else None
            step = plan.steps[0]
            step.tool_parameters = stored_params
            step.tool_name = tool_def.name
            step.maximum_attempts = 1
            step.timeout_seconds = min(600, (tool_def.timeout_seconds or 60) + 1)
            if _context.agent_runtime.persistence:
                _context.agent_runtime.persistence.save_step(step)
        else:
            run = _context.agent_runtime.create_run(
                f"Execute {tool_def.display_name}",
                owner,
                conversation_id=body.conversationId,
                run_id=run_id,
            )
            step = _context.PlanStep(
                plan_id="pending",
                sequence=0,
                title=tool_def.display_name,
                operation_type=_context.OperationType.TOOL,
                tool_name=tool_def.name,
                tool_parameters=stored_params,
                maximum_attempts=1,
                timeout_seconds=min(600, (tool_def.timeout_seconds or 60) + 1),
            )
            plan = _context.AgentPlan(run_id=run.run_id, goal=run.goal, steps=[step])
            step.plan_id = plan.plan_id

        _context.agent_runtime.tool_guard.permit(run, step, "direct")
        first_result = _legacy.asyncio.get_running_loop().create_future()

        async def invoke(_step):
            try:
                try:
                    async def perform():
                        sig = _legacy.inspect.signature(handler)
                        if len(sig.parameters) == 1:
                            raw_res = handler(parameters)
                        else:
                            try:
                                raw_res = handler(**parameters)
                            except TypeError:
                                raw_res = handler(parameters)
                        if _legacy.inspect.isawaitable(raw_res):
                            return await _legacy.asyncio.wait_for(raw_res, timeout=tool_def.timeout_seconds or 60.0)
                        return raw_res
                    value = await perform()
                except TimeoutError as error:
                    raise _legacy.HinaaError("TOOL_TIMEOUT", "The tool exceeded its execution deadline.", 504) from error
                if isinstance(value, dict) and value.get("status") in {"error", "failed"}:
                    if not first_result.done():
                        first_result.set_result(value)
                    raise _legacy.HinaaError(str(value.get("code") or "TOOL_FAILED"), str(value.get("error") or "Tool failed."), 502)
                step.result = value
                if _context.agent_runtime.persistence:
                    _context.agent_runtime.persistence.save_step(step)
                if _context.durable_task_bridge and durable_task_id and durable_step_id:
                    try:
                        _context.durable_task_bridge.task_service.complete_step(
                            owner_id=owner,
                            task_id=durable_task_id,
                            step_id=durable_step_id,
                            output_artifact_ids=[],
                        )
                    except Exception:
                        _legacy.logger.warning("Failed to record durable step completion", exc_info=True)
                _context.agent_runtime._emit(
                    run.run_id,
                    "agent.step.progress",
                    step_id=step.step_id,
                    payload={"toolName": tool_def.name, "jobId": value.get("job_id") if isinstance(value, dict) else None},
                )
                if tool_def.name != "image_search" and not first_result.done():
                    first_result.set_result(value)
                if isinstance(value, dict) and value.get("job_id"):
                    return await _context._wait_image_job(value["job_id"], owner)

                effective_convo_id = body.conversationId or (parameters.get("conversationId") if isinstance(parameters, dict) else getattr(parameters, "conversationId", None))
                if tool_def.name == "image_search" and isinstance(value, dict) and value.get("images") and effective_convo_id:
                    try:
                        from hinaa_api.media.resolver import MediaResolver
                        resolver = MediaResolver()
                        search_asset_ids = []
                        result_set = value.get("resultSet") if isinstance(value.get("resultSet"), dict) else {}
                        result_set_id = result_set.get("resultSetId") or f"rs_{_legacy.uuid4().hex[:12]}"
                        canonical_subject = (
                            value.get("canonicalSubject")
                            or result_set.get("canonicalSubject")
                            or (parameters.get("canonicalSubject") if isinstance(parameters, dict) else None)
                        )
                        source_uris: list[str | None] = []
                        thumbnail_uris: list[str | None] = []
                        for idx, itm in enumerate(value["images"]):
                            u = itm.get("url") if isinstance(itm, dict) else str(itm)
                            asset_id = None
                            if u:
                                r = await resolver.resolve(u)
                                if r and r.asset_id:
                                    asset_id = r.asset_id
                            if isinstance(itm, dict):
                                asset_id = asset_id or str(itm.get("assetId") or itm.get("asset_id") or itm.get("id") or f"{result_set_id}:{idx}")
                                itm["assetId"] = asset_id
                                itm["asset_id"] = asset_id
                                itm["resultSetId"] = result_set_id
                                itm["result_set_id"] = result_set_id
                                itm["ordinalIndex"] = idx
                                itm["ordinal_index"] = idx
                                itm["canonicalSubject"] = canonical_subject
                                itm["entityIds"] = (parameters.get("entityIds") if isinstance(parameters, dict) else []) or []
                                source_uris.append(itm.get("pageUrl") or itm.get("sourceUrl") or itm.get("url"))
                                thumbnail_uris.append(itm.get("thumbnailUrl") or itm.get("imageUrl") or itm.get("url"))
                            if asset_id:
                                search_asset_ids.append(asset_id)
                        value["galleryItems"] = [
                            {
                                "assetId": img.get("assetId"),
                                "resultSetId": img.get("resultSetId"),
                                "index": img.get("ordinalIndex"),
                                "thumbnailUrl": img.get("thumbnailUrl") or img.get("imageUrl") or img.get("url"),
                                "sourceUrl": img.get("pageUrl") or img.get("url"),
                                "title": img.get("title") or "Image result",
                                "sourceDomain": img.get("source") or img.get("domain") or "Web",
                            }
                            for img in value["images"]
                            if isinstance(img, dict)
                        ]
                        value["resultSet"] = {
                            **result_set,
                            "resultSetId": result_set_id,
                            "canonicalSubject": canonical_subject,
                            "orderedAssetIds": search_asset_ids,
                        }
                        if _context.service.dialogue_state_service:
                            d_state = _context.service.dialogue_state_service.load(effective_convo_id, owner)
                            d_state.tool_result_sets.append({
                                "result_set_id": result_set_id,
                                "tool": "image_search",
                                "query": (parameters.get("query") if isinstance(parameters, dict) else getattr(parameters, "query", "")),
                                "canonical_subject": canonical_subject,
                                "entity_ids": (parameters.get("entityIds") if isinstance(parameters, dict) else []) or [],
                                "provider": value.get("provider"),
                                "relevance_scores": result_set.get("relevanceScores") or [],
                                "ordered_asset_ids": search_asset_ids,
                                "source_uris": source_uris,
                                "thumbnail_uris": thumbnail_uris,
                            })
                            if canonical_subject:
                                d_state.last_assistant_action = {
                                    "action": "image_search",
                                    "subject": canonical_subject,
                                    "prompt": (parameters.get("query") if isinstance(parameters, dict) else getattr(parameters, "query", "")),
                                    "result_set_id": result_set_id,
                                }
                            _context.service.dialogue_state_service.save(d_state)
                    except Exception:
                        _legacy.logger.warning("Failed to record image_search result set into dialogue state", exc_info=True)
                elif tool_def.name in ("web_search", "web_research", "web_answer", "web_extract") and isinstance(value, dict) and effective_convo_id:
                    try:
                        if _context.service.dialogue_state_service:
                            d_state = _context.service.dialogue_state_service.load(effective_convo_id, owner)
                            results_list = value.get("results") or value.get("sources") or value.get("pages") or []
                            extracted_snippets = []
                            for itm in results_list[:8]:
                                if isinstance(itm, dict):
                                    t = itm.get("title") or ""
                                    s = itm.get("snippet") or itm.get("description") or itm.get("content") or itm.get("text") or ""
                                    u = itm.get("url") or ""
                                    if t or s:
                                        extracted_snippets.append({"title": t[:120], "snippet": s[:300], "url": u})
                            d_query = (parameters.get("query") if isinstance(parameters, dict) else getattr(parameters, "query", "")) or (parameters.get("topic") if isinstance(parameters, dict) else getattr(parameters, "topic", "")) or d_state.active_topic or ""
                            answer_text = value.get("answer") if isinstance(value.get("answer"), str) else None
                            d_state.tool_result_sets.append({
                                "result_set_id": str(_legacy.uuid4()),
                                "tool": tool_def.name,
                                "query": d_query,
                                "items": extracted_snippets,
                                "answer": answer_text[:500] if answer_text else None,
                            })
                            if not d_state.active_topic and d_query:
                                d_state.active_topic = d_query
                            _context.service.dialogue_state_service.save(d_state)
                    except Exception:
                        _legacy.logger.warning("Failed to record web_search result set into dialogue state", exc_info=True)
                if not first_result.done():
                    first_result.set_result(value)
                return value
            except Exception as exc:
                if _context.durable_task_bridge and durable_task_id and durable_step_id:
                    try:
                        _context.durable_task_bridge.task_service.fail_step(
                            owner_id=owner,
                            task_id=durable_task_id,
                            step_id=durable_step_id,
                            reason=str(exc),
                        )
                    except Exception:
                        pass
                if not first_result.done():
                    first_result.set_exception(exc)
                raise


        async def work():
            try:
                await _context.agent_runtime.execute(run, plan=plan, executor=invoke)
            except Exception as exc:
                if not first_result.done():
                    first_result.set_exception(exc)
            finally:
                _context.tool_tasks.discard(_legacy.asyncio.current_task())

        task = _legacy.asyncio.create_task(work(), name=f"hinaa-tool-{run.run_id}")
        _context.tool_tasks.add(task)
        result = await first_result
        if isinstance(result, str) and result.startswith("REQUIRES_APPROVAL:"):
            parts = result.split(":", 2)
            if len(parts) == 3:
                return {
                    "status": "RequiresApproval",
                    "data": {"action": parts[1], "args": parts[2]},
                    "runtimeRunId": run.run_id,
                }
        if isinstance(result, dict):
            if "status" in result and ("data" in result or "images" in result or "job_id" in result or "error" in result or "code" in result):
                return {**result, "runtimeRunId": run.run_id}
            envelope = {
                "id": str(_legacy.uuid4()),
                "toolId": tool_def.name,
                "status": "success",
                "startedAt": int(_legacy.time.time() * 1000),
                "completedAt": int(_legacy.time.time() * 1000),
                "data": result,
            }
            return {"status": "success", "data": envelope, "runtimeRunId": run.run_id}
        return {"result": result, "runtimeRunId": run.run_id}
    _context._execute_registered_tool = _execute_registered_tool

    def _schedule_project_run(run: _context.AgentRun) -> None:
        async def work() -> None:
            try:
                await _context.agent_runtime.execute(run)
            finally:
                _context.project_tasks.pop(run.run_id, None)
                if run.project_id:
                    status = (
                        "completed"
                        if run.status == _context.RunStatus.COMPLETED
                        else ("failed" if run.status == _context.RunStatus.FAILED else run.status.value)
                    )
                    if status in {"completed", "failed", "cancelled"}:
                        _context.workspace_service.update_agent_run(
                            run.user_id, run.run_id, status, run.failure_message or run.goal
                        )

        _context.project_tasks[run.run_id] = _legacy.asyncio.create_task(work(), name=f"hinaa-project-{run.run_id}")
    _context._schedule_project_run = _schedule_project_run
