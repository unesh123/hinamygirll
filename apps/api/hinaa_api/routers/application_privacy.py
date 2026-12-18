"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_privacy(_context):
    if _context.memory_service is not None and _context.require_auth is not None:

        @_context.app.get("/v1/privacy/status")
        async def privacy_status(auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)) -> dict[str, object]:
            return _context.memory_service.privacy_status(auth.user_id)

        @_context.app.patch("/v1/privacy/memory")
        async def toggle_memory(
            body: _legacy.MemoryToggleBody, auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)
        ) -> dict[str, object]:
            return _context.memory_service.set_memory_enabled(auth.user_id, body.enabled)

        @_context.app.get("/v1/privacy/memory-jobs/{source}")
        async def memory_job_status(source: str, auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)):
            if not _legacy.re.fullmatch(r"[a-f0-9]{64}", source):
                raise _legacy.HinaaError("MEMORY_JOB_NOT_FOUND", "Memory update not found.", 404)
            return _context.memory_service.post_reply.status(auth.user_id, source)

        @_context.app.get("/v1/privacy/memories")
        async def list_memories(auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)) -> dict[str, object]:
            return {"memories": _context.memory_service.list_memories(auth.user_id)}

        @_context.app.post("/v1/privacy/memories")
        async def remember(
            body: _legacy.RememberBody, auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)
        ) -> dict[str, object]:
            return _context.memory_service.remember(
                auth.user_id,
                body.content,
                category=body.category,
                source_turn_ref=body.sourceTurnRef,
                explicit=True,
            )

        @_context.app.get("/v1/privacy/memory-receipts/{event_id}")
        async def memory_receipt_status(event_id: str, auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)):
            return {"active": _context.memory_service.receipt_active(auth.user_id, event_id)}

        @_context.app.post("/v1/privacy/memory-receipts/{event_id}/undo")
        async def undo_memory_receipt(event_id: str, auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)):
            return _context.memory_service.undo(auth.user_id, event_id)

        @_context.app.delete("/v1/privacy/memories/{memory_id}")
        async def forget_memory(
            memory_id: str, auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)
        ) -> dict[str, object]:
            return _context.memory_service.forget(auth.user_id, memory_id)

        @_context.app.put("/v1/privacy/memories/{memory_id}")
        async def update_memory(
            memory_id: str, body: _legacy.UpdateMemoryBody, auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)
        ) -> dict[str, object]:
            return _context.memory_service.update_memory(
                auth.user_id, memory_id, body.content, body.expiresAt
            )

        @_context.app.post("/v1/privacy/memories/{memory_id}/supersede")
        async def supersede_memory(
            memory_id: str, body: _legacy.RememberBody, auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)
        ) -> dict[str, object]:
            old_mem, new_mem = _context.memory_service.supersede_memory(
                auth.user_id,
                memory_id,
                body.content,
                category=body.category,
                source_turn_ref=body.sourceTurnRef,
            )
            return {"superseded": old_mem, "new": new_mem}

        @_context.app.delete("/v1/privacy/memories")
        async def clear_all_memories(auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)) -> dict[str, object]:
            return _context.memory_service.delete_all_memories(auth.user_id)

        @_context.app.delete("/v1/privacy/conversations/{conversation_id}")
        async def clear_conversation(
            conversation_id: str, auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)
        ) -> dict[str, object]:
            return _context.memory_service.clear_conversation(auth.user_id, conversation_id)

        @_context.app.get("/v1/privacy/export")
        async def export_data(auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)) -> dict[str, object]:
            return _context.memory_service.export_data(auth.user_id)

        @_context.app.delete("/v1/privacy/account")
        async def delete_all(auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth)) -> dict[str, object]:
            return _context.memory_service.delete_all(auth.user_id)

        @_context.app.get("/v1/privacy/archives")
        @_context.app.get("/api/memory/archives")
        async def list_exact_archives(
            query: str = "",
            conversation_id: str | None = None,
            limit: int = 50,
            offset: int = 0,
            auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth),
        ) -> dict[str, object]:
            """Retrieve preserved exact message archives (byte count, tokens, raw text)."""
            records = _context.memory_service.search_exact_archives(
                user_id=auth.user_id,
                query=query,
                conversation_id=conversation_id,
                limit=limit,
                offset=offset,
            )
            return {"archives": records, "total": len(records)}

        @_context.app.get("/v1/privacy/archives/{message_id}")
        @_context.app.get("/api/memory/archives/{message_id}")
        async def get_exact_archive(
            message_id: str,
            auth: _legacy.AuthContext = _legacy.Depends(_context.require_auth),
        ) -> dict[str, object]:
            """Retrieve single preserved exact message archive by message ID."""
            record = _context.memory_service.get_exact_archive(auth.user_id, message_id)
            if not record:
                raise _legacy.HTTPException(status_code=404, detail=f"Archive for message '{message_id}' not found.")
            return {"archive": record}
