"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_tasks(_context):
    @_context.app.post("/v1/tasks")
    async def create_durable_task(
        body: _legacy.CreateTaskBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for task management", 401, True)
        return _context.task_service.create_task(
            owner_id=auth.user_id,
            goal=body.goal,
            conversation_id=body.conversationId,
            project_id=body.projectId,
            task_type=body.taskType,
            priority=body.priority,
            reasoning_mode=body.reasoningMode,
            steps=body.steps,
            metadata=body.metadata,
        )

    @_context.app.get("/v1/tasks")
    async def list_durable_tasks(
        conversation_id: str | None = None,
        project_id: str | None = None,
        include_completed: bool = False,
        limit: int = 50,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> list[dict[str, _legacy.Any]]:
        if _context.task_service is None or auth is None:
            return []
        return _context.task_service.list_tasks(
            owner_id=auth.user_id,
            conversation_id=conversation_id,
            project_id=project_id,
            include_completed=include_completed,
            limit=limit,
        )

    @_context.app.get("/v1/tasks/{task_id}")
    async def get_durable_task(
        task_id: str,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for task retrieval", 401, True)
        return _context.task_service.get_task(auth.user_id, task_id)

    @_context.app.get("/v1/tasks/{task_id}/events")
    async def task_events(
        task_id: str,
        after: int = 0,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for task events", 401, True)
        return _context.task_service.events(auth.user_id, task_id, after=after)

    @_context.app.get("/v1/tasks/{task_id}/checkpoints")
    async def task_checkpoints(
        task_id: str,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> list[dict[str, _legacy.Any]]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for task checkpoints", 401, True)
        return _context.task_service.list_checkpoints(auth.user_id, task_id)

    @_context.app.post("/v1/tasks/resolve")
    async def resolve_durable_task(
        body: _legacy.ResolveTaskBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for task resolution", 401, True)
        return _context.task_service.resolve_active_task(
            auth.user_id,
            text=body.text,
            conversation_id=body.conversationId,
            project_id=body.projectId,
        )

    @_context.app.post("/v1/tasks/{task_id}/continue")
    async def continue_durable_task(
        task_id: str,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to continue task", 401, True)
        return _context.task_service.continue_task(auth.user_id, task_id)

    @_context.app.post("/v1/tasks/claim")
    async def claim_durable_task(
        body: _legacy.ClaimTaskBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any] | None:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to claim task", 401, True)
        return _context.task_service.claim_next(
            auth.user_id,
            worker_id=body.workerId,
            lease_seconds=body.leaseSeconds,
            conversation_id=body.conversationId,
            project_id=body.projectId,
        )

    @_context.app.post("/v1/tasks/{task_id}/steps/{step_id}/complete")
    async def complete_task_step(
        task_id: str,
        step_id: str,
        body: _legacy.CompleteStepBody | None = None,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to complete step", 401, True)
        output_ids = body.outputArtifactIds if body else None
        return _context.task_service.complete_step(auth.user_id, task_id, step_id, output_artifact_ids=output_ids)

    @_context.app.post("/v1/tasks/{task_id}/steps/{step_id}/complete-with-lease")
    async def complete_task_step_with_lease(
        task_id: str,
        step_id: str,
        body: _legacy.CompleteStepWithLeaseBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to complete leased step", 401, True)
        return _context.task_service.complete_step_with_lease(
            auth.user_id,
            task_id,
            step_id,
            lease_id=body.leaseId,
            fencing_token=body.fencingToken,
            output_artifact_ids=body.outputArtifactIds,
        )

    @_context.app.post("/v1/tasks/{task_id}/steps/{step_id}/fail")
    async def fail_task_step(
        task_id: str,
        step_id: str,
        body: _legacy.FailStepBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to report step failure", 401, True)
        return _context.task_service.fail_step(auth.user_id, task_id, step_id, body.reason, retry_limit=body.retryLimit)

    @_context.app.post("/v1/tasks/{task_id}/steer")
    async def steer_durable_task(
        task_id: str,
        body: _legacy.SteerTaskBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to steer task", 401, True)
        return _context.task_service.steer_task(auth.user_id, task_id, body.instruction)

    @_context.app.post("/v1/tasks/{task_id}/cancel")
    async def cancel_durable_task(
        task_id: str,
        body: _legacy.CancelTaskBody | None = None,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to cancel task", 401, True)
        reason = body.reason if body else None
        return _context.task_service.cancel_task(auth.user_id, task_id, reason=reason)

    @_context.app.post("/v1/tasks/{task_id}/pause")
    async def pause_durable_task(
        task_id: str,
        body: _legacy.CancelTaskBody | None = None,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to pause task", 401, True)
        return _context.task_service.pause_task(auth.user_id, task_id, reason=body.reason if body else None)

    @_context.app.post("/v1/tasks/{task_id}/resume")
    async def resume_durable_task(
        task_id: str,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to resume task", 401, True)
        return _context.task_service.resume_task(auth.user_id, task_id)

    @_context.app.post("/v1/tasks/{task_id}/side-effects")
    async def plan_side_effect(
        task_id: str,
        body: _legacy.SideEffectPlannedBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to journal side effects", 401, True)
        return _context.task_service.record_side_effect_planned(
            auth.user_id,
            task_id,
            step_id=body.stepId,
            idempotency_key=body.idempotencyKey,
            provider=body.provider,
            operation_type=body.operationType,
            request_payload=body.requestPayload,
        )

    @_context.app.post("/v1/tasks/side-effects/{operation_id}/provider-accepted")
    async def accept_side_effect(
        operation_id: str,
        body: _legacy.SideEffectAcceptedBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to update side effects", 401, True)
        return _context.task_service.mark_side_effect_provider_accepted(
            auth.user_id,
            operation_id,
            provider_operation_id=body.providerOperationId,
            response_payload=body.responsePayload,
        )

    @_context.app.post("/v1/tasks/{task_id}/rollback")
    async def rollback_durable_task(
        task_id: str,
        body: _legacy.RollbackTaskBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to rollback task", 401, True)
        return _context.task_service.rollback_to_checkpoint(auth.user_id, task_id, version=body.version)

    @_context.app.post("/v1/tasks/recover")
    async def recover_durable_tasks(
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> list[dict[str, _legacy.Any]]:
        if _context.task_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to recover tasks", 401, True)
        return _context.task_service.recover_interrupted_tasks(owner_id=auth.user_id)
