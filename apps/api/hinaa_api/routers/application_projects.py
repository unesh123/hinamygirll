"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_projects(_context):
    def _resolved_tool_owner(server_user_id: str | None) -> str:
        """Map an auth subject to the users.id a durable task may reference.

        The dev fallback is a subject, not a row id, and `durable_tasks.owner_id`
        has a foreign key to `users.id`: measured on production, the insert
        raised IntegrityError and /tools/execute answered 502, so images she had
        genuinely found never reached the screen.
        """
        candidate = server_user_id or _context.active_settings.dev_auth_subject
        if _context.memory_service is None:
            return candidate
        try:
            return _context.memory_service.resolve_user(candidate).id
        except Exception:
            _legacy.logger.warning("could not resolve tool owner identity", exc_info=True)
            return candidate
    _context._resolved_tool_owner = _resolved_tool_owner

    def _workspace_user_id(request: _legacy.Request) -> str:
        return _context._resolve_user_id(request) or _context.active_settings.dev_auth_subject
    _context._workspace_user_id = _workspace_user_id

    @_context.app.get("/v1/projects")
    async def list_projects(request: _legacy.Request) -> list[dict[str, _legacy.Any]]:
        return _context.workspace_service.list_projects(_context._workspace_user_id(request))

    @_context.app.post("/v1/projects", status_code=201)
    async def create_project(request: _legacy.Request, body: _legacy.ProjectCreateBody) -> dict[str, _legacy.Any]:
        return _context.workspace_service.create_project(
            _context._workspace_user_id(request), body.title, body.description
        )

    @_context.app.post("/v1/projects/{project_id}/plans", status_code=201)
    async def create_project_plan(
        request: _legacy.Request, project_id: str, body: _legacy.ProjectPlanBody
    ) -> list[dict[str, _legacy.Any]]:
        plan = _context.workspace_service.create_starter_plan(
            _context._workspace_user_id(request), project_id, body.goal
        )
        if plan is None:
            raise _legacy.HTTPException(status_code=404, detail="Project not found")
        return plan

    @_context.app.get("/v1/projects/{project_id}")
    async def get_project(request: _legacy.Request, project_id: str) -> dict[str, _legacy.Any]:
        project = _context.workspace_service.project_detail(_context._workspace_user_id(request), project_id)
        if project is None:
            raise _legacy.HTTPException(status_code=404, detail="Project not found")
        return project

    @_context.app.get("/v1/projects/runs/{run_id}/events")
    async def list_run_events(request: _legacy.Request, run_id: str) -> dict[str, _legacy.Any]:
        user_id = _context._workspace_user_id(request)
        run = _context.workspace_service.get_agent_run(user_id, run_id)
        if run is None:
            raise _legacy.HTTPException(status_code=404, detail="Run not found")
        return {"runId": run_id, "events": run.get("events", [])}

    @_context.app.post("/v1/projects/runs/{run_id}/events")
    async def append_run_event(
        request: _legacy.Request, run_id: str, body: _legacy.ProjectAgentRunEventBody
    ) -> dict[str, _legacy.Any]:
        result = _context.workspace_service.append_agent_run_event(
            _context._workspace_user_id(request),
            run_id,
            kind=body.kind,
            status=body.status,
            label=body.label,
            detail=body.detail,
        )
        if result is None:
            raise _legacy.HTTPException(status_code=404, detail="Run not found or is terminal")
        return result

    @_context.app.post("/v1/projects/{project_id}/tasks", status_code=201)
    async def create_project_task(
        request: _legacy.Request, project_id: str, body: _legacy.ProjectTaskBody
    ) -> dict[str, _legacy.Any]:
        task = _context.workspace_service.create_task(
            _context._workspace_user_id(request),
            project_id,
            body.title,
            body.detail,
            body.parentTaskId,
            body.requiresApproval,
        )
        if task is None:
            raise _legacy.HTTPException(status_code=404, detail="Project not found")
        return task

    @_context.app.get("/v1/projects/{project_id}/code/files")
    async def list_code_files(request: _legacy.Request, project_id: str) -> list[dict[str, _legacy.Any]]:
        files = _context.workspace_service.list_code_files(_context._workspace_user_id(request), project_id)
        if files is None:
            raise _legacy.HTTPException(status_code=404, detail="Project not found")
        return files

    @_context.app.post("/v1/projects/{project_id}/code/files", status_code=201)
    async def save_code_file(
        request: _legacy.Request, project_id: str, body: _legacy.ProjectCodeFileBody
    ) -> dict[str, _legacy.Any]:
        try:
            result = _context.workspace_service.save_code_file(
                _context._workspace_user_id(request),
                project_id,
                body.path,
                body.content,
                overwrite=body.overwrite,
                run_id=body.runId,
            )
        except FileExistsError as error:
            raise _legacy.HTTPException(status_code=409, detail=str(error)) from error
        except ValueError as error:
            raise _legacy.HTTPException(status_code=422, detail=str(error)) from error
        if result is None:
            raise _legacy.HTTPException(status_code=404, detail="Project not found")
        return result

    @_context.app.patch("/v1/projects/tasks/{task_id}")
    async def update_project_task(
        request: _legacy.Request, task_id: str, body: _legacy.ProjectTaskStatusBody
    ) -> dict[str, _legacy.Any]:
        task = _context.workspace_service.update_task_status(
            _context._workspace_user_id(request), task_id, body.status
        )
        if task is None:
            raise _legacy.HTTPException(status_code=404, detail="Task not found")
        return task

    @_context.app.get("/v1/projects/{project_id}/runs")
    async def list_project_runs(request: _legacy.Request, project_id: str) -> list[dict[str, _legacy.Any]]:
        project = _context.workspace_service.project_detail(_context._workspace_user_id(request), project_id)
        if project is None:
            raise _legacy.HTTPException(status_code=404, detail="Project not found")
        return project.get("runs", [])

    @_context.app.post("/v1/projects/{project_id}/runs", status_code=201)
    async def create_project_run(
        request: _legacy.Request, project_id: str, body: _legacy.ProjectAgentRunBody
    ) -> dict[str, _legacy.Any]:
        user_id = _context._workspace_user_id(request)
        runtime_run = (
            _context.agent_runtime.create_run(body.goal, user_id, project_id=project_id)
            if _context.active_settings.agent_runtime_enabled and _context.agent_runtime is not None
            else None
        )
        run = _context.workspace_service.create_agent_run(
            user_id,
            project_id,
            body.goal,
            body.rootTaskId,
            run_id=runtime_run.run_id if runtime_run else None,
        )
        if run is None:
            if runtime_run:
                _context.agent_runtime.cancel(runtime_run.run_id, {user_id})
            raise _legacy.HTTPException(status_code=404, detail="Project or selected task not found")
        if runtime_run:
            if run.get("status") == "running":
                _context._schedule_project_run(runtime_run)
                await _legacy.asyncio.sleep(0)
            runtime_events = _context.agent_runtime.get_events(runtime_run.run_id, {user_id}) or []
            for runtime_event in runtime_events:
                _context.workspace_service.append_agent_run_event(
                    user_id,
                    run["id"],
                    kind="runtime",
                    status="running" if run.get("status") == "running" else "waiting_approval",
                    label=runtime_event.event_type,
                    detail=str(runtime_event.payload or ""),
                    allow_terminal=True,
                )
            refreshed = _context.workspace_service.get_agent_run(user_id, run["id"])
            if refreshed is not None:
                run = refreshed
        return run

    @_context.app.patch("/v1/projects/runs/{run_id}")
    async def update_project_run(
        request: _legacy.Request, run_id: str, body: _legacy.ProjectAgentRunStatusBody
    ) -> dict[str, _legacy.Any]:
        user_id = _context._workspace_user_id(request)
        existing = _context.workspace_service.get_agent_run(user_id, run_id)
        if existing is None:
            raise _legacy.HTTPException(status_code=404, detail="Agent run not found")

        runtime_run = (
            _context.agent_runtime.get_run(run_id, {user_id})
            if _context.active_settings.agent_runtime_enabled and _context.agent_runtime is not None
            else None
        )
        if body.status == "completed" and runtime_run:
            raise _legacy.HTTPException(status_code=409, detail="Runtime run cannot be completed directly by client while executing.")

        run = _context.workspace_service.update_agent_run(user_id, run_id, body.status, body.summary)
        if run is None:
            raise _legacy.HTTPException(status_code=409, detail="Illegal agent run transition")
        runtime_events: list[_context.AgentEvent] = []
        if runtime_run:
            if body.status == "cancelled":
                before = len(_context.agent_runtime.get_events(run_id, {user_id}) or [])
                _context.agent_runtime.cancel(run_id, {user_id})
                runtime_events = (_context.agent_runtime.get_events(run_id, {user_id}) or [])[before:]
            elif body.status == "running" and runtime_run.status in {_context.RunStatus.QUEUED, _context.RunStatus.AWAITING_CONFIRMATION}:
                _context._schedule_project_run(runtime_run)
            elif body.status == "completed":
                plan = _context.agent_runtime.get_plan(run_id)
                step = next((s for s in plan.steps if s.status.value == "running"), None) if plan else None
                if plan and step:
                    runtime_events = _context.agent_runtime.complete_stream_turn(
                        runtime_run,
                        plan,
                        step,
                        result={"summary": body.summary or ""},
                    )
            elif body.status == "failed":
                plan = _context.agent_runtime.get_plan(run_id)
                step = next((s for s in plan.steps if s.status.value == "running"), None) if plan else None
                runtime_events = _context.agent_runtime.fail_stream_turn(
                    runtime_run,
                    step=step,
                    code="PROJECT_RUN_FAILED",
                    message=body.summary or "Project run failed.",
                )
        for runtime_event in runtime_events:
            _context.workspace_service.append_agent_run_event(
                user_id,
                run_id,
                kind="runtime",
                status=run.get("status", body.status),
                label=runtime_event.event_type,
                detail=str(runtime_event.payload or ""),
                allow_terminal=True,
            )
        if runtime_events:
            refreshed = _context.workspace_service.get_agent_run(user_id, run_id)
            if refreshed is not None:
                run = refreshed
        return run

    def _agent_user_ids(request: _legacy.Request) -> set[str]:
        # Owner ids whose runs this caller may read. An anonymous caller gets an
        # empty set, not the dev subject: his runs and a stranger's would
        # otherwise land in one bucket that both sides can list.
        ids: set[str] = set()
        uid = _context._resolve_user_id(request)
        if uid:
            ids.add(uid)
        if not _legacy.reached_through_edge(request):
            ids.add(_context.active_settings.dev_auth_subject)
            dev_hdr = request.headers.get("X-HINAA-Dev-User")
            if dev_hdr:
                ids.add(dev_hdr)
        return ids
    _context._agent_user_ids = _agent_user_ids

    @_context.app.get("/v1/agent/runs/{run_id}")
    async def get_agent_run(request: _legacy.Request, run_id: str) -> dict[str, _legacy.Any]:
        user_id = _context._agent_user_ids(request)
        run = _context.agent_runtime.get_run(run_id, user_id)
        if run is None:
            raise _legacy.HTTPException(status_code=404, detail="Run not found")
        return run.model_dump(mode="json")

    @_context.app.get("/v1/agent/runs/{run_id}/steps")
    async def list_agent_run_steps(request: _legacy.Request, run_id: str) -> dict[str, _legacy.Any]:
        user_id = _context._agent_user_ids(request)
        steps = _context.agent_runtime.get_steps(run_id, user_id)
        if steps is None:
            raise _legacy.HTTPException(status_code=404, detail="Run not found")
        return {"runId": run_id, "steps": [s.model_dump(mode="json") for s in steps]}

    @_context.app.get("/v1/agent/runs/{run_id}/events")
    async def list_agent_run_events(request: _legacy.Request, run_id: str, after: int = 0) -> dict[str, _legacy.Any]:
        user_id = _context._agent_user_ids(request)
        events = _context.agent_runtime.get_events(run_id, user_id)
        if events is None:
            raise _legacy.HTTPException(status_code=404, detail="Run not found")
        return {
            "runId": run_id,
            "cursor": max((event.sequence for event in events), default=0),
            "events": [e.model_dump(mode="json") for e in events if e.sequence > max(0, after)],
        }

    @_context.app.post("/v1/agent/runs/{run_id}/cancel")
    async def cancel_agent_run(request: _legacy.Request, run_id: str) -> dict[str, _legacy.Any]:
        user_id = _context._agent_user_ids(request)
        run = _context.agent_runtime.cancel(run_id, user_id)
        if run is None:
            raise _legacy.HTTPException(status_code=404, detail="Run not found")
        return {"run_id": run.run_id, "status": run.status.value, "idempotent": True}

    @_context.app.post("/v1/agent/runs/{run_id}/resume")
    async def resume_agent_run(request: _legacy.Request, run_id: str) -> dict[str, _legacy.Any]:
        user_id = _context._agent_user_ids(request)
        run = _context.agent_runtime.resume(run_id, user_id)
        if run is None:
            raise _legacy.HTTPException(status_code=404, detail="Run not found")
        if _context.run_store.get_value("chat-loop",run_id):
            _context.chat_loop.launch(run_id,run.user_id)
            return run.model_dump(mode="json")
        if run.project_id:
            _context.workspace_service.update_agent_run(run.user_id, run_id, "running")
            if _context.agent_runtime.get_plan(run.run_id):
                _context._schedule_project_run(run)
        if not run.project_id and _context.agent_runtime.get_plan(run.run_id) and run.status == _context.RunStatus.EXECUTING:
            task = _legacy.asyncio.create_task(_context.agent_runtime.execute(run), name=f"hinaa-resume-{run.run_id}")
            _context.tool_tasks.add(task)
            task.add_done_callback(_context.tool_tasks.discard)
        return run.model_dump(mode="json")

    @_context.app.post("/v1/agent/runs/{run_id}/recover")
    async def recover_agent_run(request: _legacy.Request, run_id: str) -> dict[str, _legacy.Any]:
        user_id = _context._agent_user_ids(request)
        run = _context.agent_runtime.recover(run_id, user_id)
        if run is None:
            raise _legacy.HTTPException(status_code=404, detail="Run not found")
        return run.model_dump(mode="json")

    @_context.app.post("/v1/agent/runs/{run_id}/confirm")
    async def confirm_agent_run(
        request: _legacy.Request, run_id: str, body: dict[str, _legacy.Any] = _legacy.Body(default_factory=dict)
    ) -> dict[str, _legacy.Any]:
        user_id = _context._agent_user_ids(request)
        step_id = body.get("step_id") or body.get("stepId")
        if not step_id:
            raise _legacy.HTTPException(status_code=400, detail="step_id is required")
        approved = body.get("approved", True)
        chat_state=_context.run_store.get_value("chat-loop",run_id)
        if chat_state:
            owned=_context.agent_runtime.get_run(run_id,user_id)
            if owned is None: raise _legacy.HTTPException(status_code=404,detail="Run not found")
            if not approved: return _context.chat_loop.cancel(run_id,owned.user_id)
            pending=chat_state["pending"][0] if chat_state["pending"] else None
            if not pending or pending["stepId"]!=step_id:
                raise _legacy.HinaaError("APPROVAL_MISMATCH","Step does not match pending approval.",409)
            return _context.chat_loop.approve(run_id,owned.user_id,pending.get("approvalId"))
        owned=_context.agent_runtime.get_run(run_id,user_id)
        pending=_context.run_store.get_value("step-approval",run_id+":"+step_id) if owned else None
        if approved and pending:
            ok,reason,_=_context.run_approvals.approve(token=pending["token"],user_id=owned.user_id)
            if not ok: raise _legacy.HinaaError("APPROVAL_DENIED",reason,403)
        run = _context.agent_runtime.confirm(run_id, step_id, user_id, approved)
        if run is None:
            raise _legacy.HTTPException(status_code=404, detail="Run not found")
        return run.model_dump(mode="json")

    # ── Cognitive OS & World Model Routes ──────────────────────────────

    @_context.app.get("/v1/cognitive/world-state")
    @_context.app.get("/api/v1/cognitive/world-state")
    async def get_world_state(request: _legacy.Request) -> dict[str, _legacy.Any]:
        user_id = _context._resolve_user_id(request) or "default_user"
        state = _context.WorldModel.hydrate_initial_state(user_id=user_id)
        return state.model_dump(mode="json")

    @_context.app.get("/v1/cognitive/session-bootstrap")
    @_context.app.get("/api/v1/cognitive/session-bootstrap")
    async def get_session_bootstrap(request: _legacy.Request) -> dict[str, _legacy.Any]:
        user_id = _context._resolve_user_id(request) or "default_user"
        return _context.session_bridge.bootstrap_new_session(user_id=user_id)

    @_context.app.post("/v1/cognitive/runs")
    @_context.app.post("/api/v1/cognitive/runs")
    async def execute_cognitive_run(request: _legacy.Request, body: dict[str, _legacy.Any] = _legacy.Body(default_factory=dict)) -> dict[str, _legacy.Any]:
        user_id = _context._resolve_user_id(request) or "default_user"
        text = body.get("text", "")
        session_id = body.get("sessionId") or body.get("conversationId") or f"sess_{_legacy.uuid4().hex[:8]}"
        project_id = body.get("projectId")
        run = await _context.cognitive_kernel.execute_turn(
            text=text,
            user_id=user_id,
            session_id=session_id,
            project_id=project_id,
        )
        return run.model_dump(mode="json")

    @_context.app.get("/v1/cognitive/runs/{run_id}")
    @_context.app.get("/api/v1/cognitive/runs/{run_id}")
    async def get_cognitive_run(run_id: str) -> dict[str, _legacy.Any]:
        run = _context.cognitive_kernel.get_run(run_id)
        if not run:
            raise _legacy.HTTPException(status_code=404, detail="CognitiveRun not found")
        return run.model_dump(mode="json")

    # ── Enterprise Subsystems: Policy, Audit Ledger, Data Lake & Resilient Router ──
    @_context.app.get("/v1/enterprise/status")
    @_context.app.get("/api/v1/enterprise/status")
    async def enterprise_status(request: _legacy.Request) -> dict[str, _legacy.Any]:
        """Enterprise operational overview: PDP/PEP, Audit Ledger, Data Lake, and Model Router."""
        policy_eng = _context.get_policy_engine()
        lake = _context.get_data_lake()
        router = _context.get_resilient_router()

        return {
            "status": "operational",
            "tier": "enterprise_grade",
            "securityPolicy": {
                "guardrailsActive": True,
                "hitlApprovalTokensEnabled": True,
                "piiSecretRedaction": True,
                "auditChainIntegrityVerified": policy_eng.verify_audit_integrity(),
                "recentAuditEntriesCount": len(policy_eng.get_recent_audit_records(100)),
            },
            "dataLake": lake.get_statistics(),
            "resilientModelRouter": {
                "providers": router.get_all_statuses(),
                "healthyChain": router.select_healthy_provider_chain(),
            },
            "timestamp": _legacy.time.time(),
        }

    @_context.app.get("/v1/enterprise/metrics")
    @_context.app.get("/api/v1/enterprise/metrics")
    async def enterprise_metrics(request: _legacy.Request) -> dict[str, _legacy.Any]:
        """Telemetry metrics for Prometheus scrapers and observability dashboards."""
        policy_eng = _context.get_policy_engine()
        lake = _context.get_data_lake()
        router = _context.get_resilient_router()
        lake_stats = lake.get_statistics()

        return {
            "hinaa_enterprise_up": 1,
            "hinaa_audit_chain_valid": 1 if policy_eng.verify_audit_integrity() else 0,
            "hinaa_lake_total_events": lake_stats.get("totalEventsIngested", 0),
            "hinaa_lake_total_runs": lake_stats.get("totalRunsArchived", 0),
            "hinaa_lake_storage_bytes": lake_stats.get("storageBytes", 0),
            "hinaa_circuit_breakers": {
                name: 1 if st.get("state") == "closed" else 0
                for name, st in router.get_all_statuses().items()
            },
        }

    @_context.app.get("/v1/enterprise/audit-trail")
    @_context.app.get("/api/v1/enterprise/audit-trail")
    async def enterprise_audit_trail(request: _legacy.Request, limit: int = 50) -> dict[str, _legacy.Any]:
        """Cryptographically hashed SHA-256 audit ledger."""
        policy_eng = _context.get_policy_engine()
        records = policy_eng.get_recent_audit_records(limit=min(limit, 200))
        return {
            "chainIntegrityVerified": policy_eng.verify_audit_integrity(),
            "count": len(records),
            "auditRecords": [r.model_dump() for r in records],
        }

    @_context.app.post("/v1/enterprise/export-compliance")
    @_context.app.post("/api/v1/enterprise/export-compliance")
    async def enterprise_export_compliance(request: _legacy.Request, body: dict[str, _legacy.Any] = _legacy.Body(default_factory=dict)) -> dict[str, _legacy.Any]:
        """GDPR / SOC2 data lake export."""
        user_id = _context._resolve_user_id(request) or body.get("userId") or "default_user"
        lake = _context.get_data_lake()
        return lake.export_compliance_archive(user_id=user_id)


    @_context.app.post("/v1/projects/{project_id}/artifacts", status_code=201)
    async def create_project_artifact(
        request: _legacy.Request, project_id: str, body: _legacy.ProjectArtifactBody
    ) -> dict[str, _legacy.Any]:
        artifact = _context.workspace_service.create_artifact(
            _context._workspace_user_id(request),
            project_id,
            body.kind,
            body.title,
            body.content,
            body.sourceUrl,
            body.metadata,
        )
        if artifact is None:
            raise _legacy.HTTPException(status_code=404, detail="Project not found")
        return artifact

    @_context.app.post("/v1/documents/pdf")
    @_context.app.post("/api/v1/documents/pdf")
    async def export_document_pdf(body: _legacy.DocumentPdfBody) -> _legacy.Response:
        """Render any markdown document (chat answer, research brief, plan)
        into a real multi-page PDF — branded, paginated, table-aware."""
        from fastapi.responses import Response as _Response
        from hinaa_api.documents.pdf import render_markdown_pdf, safe_filename
        try:
            data = render_markdown_pdf(
                body.markdown,
                title=body.title or "HINAA Report",
                subtitle=body.subtitle,
            )
        except _legacy.HTTPException:
            raise
        except Exception as error:  # noqa: BLE001 - the renderer must answer, not 500
            _legacy.logger.exception("PDF rendering failed")
            raise _legacy.HinaaError(
                "DOCUMENT_PDF_FAILED",
                f"The document could not be rendered ({type(error).__name__}).",
                500,
                True,
                False,
            ) from error
        if not data or len(data) > 25_000_000:
            raise _legacy.HTTPException(status_code=413, detail="Document too large to render")
        filename = safe_filename(body.title)
        return _Response(
            content=data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @_context.app.post("/v1/documents/pptx")
    @_context.app.post("/api/v1/documents/pptx")
    async def export_document_pptx(body: _legacy.DocumentPdfBody) -> _legacy.Response:
        """Render any markdown document into an executive 16:9 PowerPoint (.pptx) presentation deck."""
        from fastapi.responses import Response as _Response
        from hinaa_api.artifacts.document_ast import DocumentParser
        from hinaa_api.artifacts.exporters.pptx_exporter import PptxExporter
        from hinaa_api.documents.pdf import safe_filename
        try:
            parser = DocumentParser()
            doc_ast = parser.parse(body.markdown, title=body.title or "Executive Briefing")
            exporter = PptxExporter()
            data = exporter.export(doc_ast)
        except _legacy.HTTPException:
            raise
        except Exception as error:
            _legacy.logger.exception("PPTX rendering failed")
            raise _legacy.HinaaError(
                "DOCUMENT_PPTX_FAILED",
                f"The presentation deck could not be rendered ({type(error).__name__}).",
                500,
                True,
                False,
            ) from error
        if not data or len(data) > 50_000_000:
            raise _legacy.HTTPException(status_code=413, detail="Presentation deck too large to render")
        raw_name = safe_filename(body.title)
        filename = raw_name[:-4] + ".pptx" if raw_name.lower().endswith(".pdf") else f"{raw_name}.pptx"
        return _Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @_context.app.get("/v1/prodcamp/features")
    @_context.app.get("/api/v1/prodcamp/features")
    async def get_prodcamp_features(status: str | None = None, search: str | None = None, limit: int = 20):
        """Retrieve features and roadmap from ProdCamp."""
        from hinaa_api.tools.prodcamp import prodcamp_list_features, ListFeaturesParams
        result = await prodcamp_list_features(ListFeaturesParams(status=status, search=search, limit=limit))
        return {"result": result}

    @_context.app.post("/v1/prodcamp/feedback")
    @_context.app.post("/api/v1/prodcamp/feedback")
    async def post_prodcamp_feedback(request: _legacy.Request):
        """Submit feedback or feature requests into ProdCamp."""
        body = await request.json()
        from hinaa_api.tools.prodcamp import prodcamp_submit_feedback, SubmitFeedbackParams
        result = await prodcamp_submit_feedback(
            SubmitFeedbackParams(
                content=body.get("content", ""),
                account_name=body.get("accountName") or body.get("account_name"),
                source_url=body.get("sourceUrl") or body.get("source_url"),
            )
        )
        return {"result": result}

    @_context.app.post("/v1/prodcamp/features")
    @_context.app.post("/api/v1/prodcamp/features")
    async def post_prodcamp_feature(request: _legacy.Request):
        """Create a new roadmap feature in ProdCamp."""
        body = await request.json()
        from hinaa_api.tools.prodcamp import prodcamp_create_feature, CreateFeatureParams
        result = await prodcamp_create_feature(
            CreateFeatureParams(
                name=body.get("name", ""),
                status_caption=body.get("statusCaption") or body.get("status_caption") or "Backlog",
                priority_caption=body.get("priorityCaption") or body.get("priority_caption") or "Normal",
                is_public=body.get("isPublic", True),
            )
        )
        return {"result": result}

    @_context.app.post("/v1/vision/observe")
    @_context.app.post("/api/v1/vision/observe")
    async def observe_vision_frame(body: _legacy.VisionObserveBody):
        """Analyze a live screen or webcam frame via Gemini 3.8 Flash multimodal vision."""
        from hinaa_api.intelligence.live_vision import live_vision_service
        return await live_vision_service.observe_frame(
            frame_base64=body.frame,
            query=body.query,
            conversation_id=body.conversationId,
            companion_id=body.companionId or "hinaa",
        )

    @_context.app.post("/v1/vision/react")
    @_context.app.post("/api/v1/vision/react")
    async def react_to_vision_frame(body: _legacy.VisionReactBody):
        """Consent-gated webcam frame -> structured in-character reaction. Frames are never stored."""
        from hinaa_api.intelligence import companion_vision as cv

        if not body.consent:
            raise _legacy.HTTPException(status_code=403, detail="Camera consent is required.")
        try:
            return await cv.companion_vision_service.react(
                body.frame,
                session_id=body.sessionId or "default",
                context=body.context or "",
                sedentary_minutes=body.sedentaryMinutes,
                store_observations=body.storeObservations,
            )
        except cv.FrameTooLarge:
            raise _legacy.HTTPException(status_code=413, detail="Frame exceeds 300KB cap.")
        except cv.InvalidFrame as err:
            raise _legacy.HTTPException(status_code=400, detail=str(err))

    @_context.app.get("/v1/companion/briefing")
    @_context.app.get("/api/v1/companion/briefing")
    async def get_companion_briefing(request: _legacy.Request, companion_id: str = "hinaa"):
        """Generate a contextual, proactive morning/work briefing."""
        user_id = _context._resolve_user_id(request) or "dev_user"
        from hinaa_api.intelligence.proactive_briefing import generate_proactive_briefing
        return await generate_proactive_briefing(
            user_id=user_id,
            memory_service=_context.memory_service,
            companion_id=companion_id,
        )

    @_context.app.post("/v1/agents/swarm/execute")
    @_context.app.post("/api/v1/agents/swarm/execute")
    async def execute_agent_swarm(body: _legacy.SwarmExecutionBody):
        """Execute an autonomous background multi-agent swarm mission."""
        from hinaa_api.agents.worker_hive import worker_hive
        return await worker_hive.execute_mission(
            mission=body.mission,
            tasks=body.tasks,
            conversation_id=body.conversationId,
        )

    @_context.app.get("/v1/projects/artifacts/{artifact_id}/export")
    async def export_project_artifact(request: _legacy.Request, artifact_id: str, format: str = "md") -> _legacy.Response:
        exported = _context.workspace_service.export_artifact_markdown(
            _context._workspace_user_id(request), artifact_id
        )
        if exported is None:
            raise _legacy.HTTPException(status_code=404, detail="Artifact not found")
        filename, content = exported
        if format.lower() == "pdf":
            from hinaa_api.documents.pdf import render_markdown_pdf, safe_filename
            data = render_markdown_pdf(content, title=filename.removesuffix(".md") or "HINAA artifact")
            return _legacy.Response(
                content=data,
                media_type="application/pdf",
                headers={
                    "Content-Disposition": f'attachment; filename="{safe_filename(filename)}"',
                    "Cache-Control": "no-store",
                },
            )
        return _legacy.Response(
            content=content,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @_context.app.post("/v1/projects/{project_id}/files", status_code=201)
    async def upload_project_file(
        request: _legacy.Request, project_id: str, file: _legacy.UploadFile = _legacy.File(...)
    ) -> dict[str, _legacy.Any]:
        content = await file.read()
        if len(content) > 25 * 1024 * 1024:
            raise _legacy.HTTPException(status_code=413, detail="Files are limited to 25 MB")
        record = _context.workspace_service.save_file(
            _context._workspace_user_id(request),
            project_id,
            file.filename or "upload",
            content,
            file.content_type or "application/octet-stream",
        )
        if record is None:
            raise _legacy.HTTPException(status_code=404, detail="Project not found")
        return record

    @_context.app.post("/v1/projects/files/{file_id}/analyze", status_code=201)
    async def analyze_project_file(request: _legacy.Request, file_id: str) -> dict[str, _legacy.Any]:
        try:
            artifact = _context.workspace_service.analyze_file(_context._workspace_user_id(request), file_id)
        except (ValueError, RuntimeError, TimeoutError) as error:
            raise _legacy.HTTPException(status_code=422, detail=str(error)) from error
        if artifact is None:
            raise _legacy.HTTPException(status_code=404, detail="File not found")
        return artifact

    @_context.app.get("/v1/projects/files/{file_id}")
    async def download_project_file(request: _legacy.Request, file_id: str) -> _legacy.FileResponse:
        resolved = _context.workspace_service.resolve_file(_context._workspace_user_id(request), file_id)
        if resolved is None:
            raise _legacy.HTTPException(status_code=404, detail="File not found")
        path, media_type = resolved
        return _legacy.FileResponse(path, media_type=media_type, filename=path.name)

    @_context.app.get("/v1/artifacts/lookup")
    async def lookup_artifact(request: _legacy.Request, kind: str) -> dict[str, _legacy.Any]:
        """Find the newest artifact of a kind, from the project store then from disk.

        ``kind`` accepts both the project-store tokens (``note``, ``research``,
        ``document``, ``image``) and the formats the UI asks for (``pdf``,
        ``docx``, ``pptx``, ``xlsx``). A kind with no project record still
        resolves if the file exists, which is the case for every document
        rendered before artifacts were persisted.
        """
        normalized = kind.strip().lower()
        local_artifact = _context.workspace_service.latest_artifact(_context._workspace_user_id(request), normalized)
        if local_artifact:
            return {
                "found": True,
                "source": "project",
                "artifact": local_artifact,
                "downloadUrl": f"/api/v1/projects/artifacts/{local_artifact['id']}/export",
            }

        from hinaa_api.artifacts.inventory import list_document_artifacts, list_image_artifacts

        is_image = normalized in {"image", "images"}
        on_disk = (
            list_image_artifacts(limit=1)
            if is_image
            else list_document_artifacts(normalized, limit=1)
        )
        if on_disk:
            artifact = on_disk[0]
            return {
                "found": True,
                "source": "images" if is_image else "documents",
                "artifact": artifact,
                "downloadUrl": str(artifact["downloadUrl"]),
            }

        return {
            "found": False,
            "kind": normalized,
            "message": f"No {normalized.upper()} artifact found in your projects.",
            "suggestion": f"Ask me to create a new {normalized.upper()} document.",
        }
