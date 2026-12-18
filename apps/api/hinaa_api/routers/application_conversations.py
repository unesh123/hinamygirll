"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_conversations(_context):
    @_context.app.get("/v1/conversations")
    @_context.app.get("/api/v1/conversations")
    async def list_conversations(
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, _legacy.Any]]:
        if auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to view conversations", 401, True)
        if _context.memory_service is None:
            return []
        return _context.memory_service.list_conversations(auth.user_id, limit=max(1, min(limit, 100)), offset=max(0, offset))

    @_context.app.get("/v1/conversations/{conversation_id}/messages")
    @_context.app.get("/api/v1/conversations/{conversation_id}/messages")
    async def conversation_messages(
        conversation_id: str,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, _legacy.Any]]:
        if auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required to view messages", 401, True)
        if _context.memory_service is None:
            return []
        return _context.memory_service.get_conversation_messages(
            auth.user_id, conversation_id, limit=max(1, min(limit, 200)), offset=max(0, offset)
        )

    @_context.app.patch("/v1/conversations/{conversation_id}")
    @_context.app.patch("/api/v1/conversations/{conversation_id}")
    async def rename_conversation(
        conversation_id: str,
        body: _legacy.ConversationTitleBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.memory_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for conversation updates", 401, True)
        title = body.title.strip()
        if not title:
            raise _legacy.HTTPException(status_code=422, detail="Conversation title cannot be empty")
        if not _context.memory_service.update_conversation_title(auth.user_id, conversation_id, title):
            raise _legacy.HTTPException(status_code=404, detail="Conversation not found")
        conversations = _context.memory_service.list_conversations(auth.user_id, limit=100)
        return next((item for item in conversations if item["id"] == conversation_id), {"id": conversation_id, "title": title})

    @_context.app.get("/v1/conversations/{conversation_id}/working-context")
    @_context.app.get("/api/v1/conversations/{conversation_id}/working-context")
    async def conversation_working_context(
        conversation_id: str,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
        limit: int = 12,
    ) -> dict[str, _legacy.Any]:
        if _context.memory_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for conversation context", 401, True)
        return _context.memory_service.recent_working_context(
            auth.user_id,
            conversation_id,
            limit=max(1, min(limit, 50)),
        )

    @_context.app.post("/v1/conversations/{conversation_id}/resolve-reference")
    @_context.app.post("/api/v1/conversations/{conversation_id}/resolve-reference")
    async def resolve_conversation_reference(
        conversation_id: str,
        body: _legacy.ConversationResolveBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if _context.memory_service is None or auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for reference resolution", 401, True)
        return _context.memory_service.resolve_reference_intent(
            auth.user_id,
            conversation_id,
            body.text,
            project_state=body.projectState,
        )

    @_context.app.get("/v1/reminders")
    @_context.app.get("/api/v1/reminders")
    async def get_reminders(
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
        status: str = "scheduled",
    ) -> list[dict[str, _legacy.Any]]:
        # An empty list here would read as "no reminders", so an anonymous
        # request has to fail instead of looking like an honest answer.
        if auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for reminders", 401, True)
        return _legacy.list_reminders(user_id=auth.user_id, status=status, settings=_context.active_settings)

    @_context.app.post("/v1/reminders")
    @_context.app.post("/api/v1/reminders")
    async def create_reminder(
        request: _legacy.Request,
        body: _legacy.ReminderBody,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for reminders", 401, True)
        return _legacy.schedule_reminder(
            user_id=auth.user_id,
            title=body.title,
            at=body.at,
            conversation_id=body.conversationId or request.headers.get("X-Conversation-ID"),
            settings=_context.active_settings,
        )

    @_context.app.post("/v1/reminders/{reminder_id}/cancel")
    @_context.app.post("/api/v1/reminders/{reminder_id}/cancel")
    async def cancel_scheduled_reminder(
        reminder_id: str,
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
    ) -> dict[str, _legacy.Any]:
        if auth is None:
            raise _legacy.HinaaError("AUTH_REQUIRED", "Authentication required for reminders", 401, True)
        return _legacy.cancel_reminder(user_id=auth.user_id, reminder_id=reminder_id, settings=_context.active_settings)

    @_context.app.get("/v1/training/candidates")
    async def list_training_candidates(
        auth: _legacy.AuthContext | None = _legacy.Depends(_context.conversation_auth),
        status: str = "pending_review",
        limit: int = 50,
    ) -> dict[str, _legacy.Any]:
        if _context.memory_service is None or auth is None:
            return {"onlineTraining": False, "candidates": []}
        candidates = _context.memory_service.list_training_candidates(
            auth.user_id, status=status, limit=max(1, min(limit, 100))
        )
        return {"onlineTraining": False, "candidates": candidates}
