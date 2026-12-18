"""MemoryService domain methods; public exports remain at hinaa_api.memory.durable."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.memory.durable")

class ConversationArchive:
    def append_turn(
        self,
        user_id: str,
        companion_id: str,
        conversation_id: str | None,
        user_text: str,
        assistant_text: str,
        language: str,
        attachments: list[dict[str, _legacy.Any]] | None = None,
    ) -> str:
        with self._factory() as session:
            user = self._user(session, user_id)
            conversation: _legacy.Conversation | None = None
            if conversation_id:
                conversation = session.scalar(
                    _legacy.select(_legacy.Conversation).where(
                        _legacy.Conversation.id == conversation_id,
                    )
                )
                if conversation is not None and conversation.user_id != user.id:
                    # Someone else's conversation: never append to it, and answer
                    # exactly as for a missing one so its existence does not leak.
                    raise _legacy.HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)
            if conversation is None:
                conversation = _legacy.Conversation(
                    id=conversation_id or _legacy._uuid(),
                    user_id=user.id,
                    companion_id=companion_id,
                )
                session.add(conversation)
                session.flush()

            user_msg = _legacy.Message(
                conversation_id=conversation.id,
                role="user",
                content=user_text,
                language=language,
            )
            session.add(user_msg)
            session.flush()

            if attachments:
                for idx, att in enumerate(attachments):
                    asset_id = att.get("asset_id") or att.get("assetId") or att.get("id")
                    if not asset_id:
                        continue
                    session.add(
                        _legacy.MessageAttachment(
                            message_id=user_msg.id,
                            asset_id=str(asset_id),
                            kind=str(att.get("kind", "image")),
                            mime_type=str(att.get("mime_type") or att.get("mimeType", "image/png")),
                            filename=str(att.get("filename", "attachment")),
                            size_bytes=int(att.get("size_bytes") or att.get("sizeBytes", 0)),
                            sha256=str(att.get("sha256", "")),
                            ordinal=int(att.get("ordinal", idx)),
                            role=att.get("role"),
                            url=att.get("url") or f"/v1/assets/{asset_id}/file",
                        )
                    )

            asst_msg = _legacy.Message(
                conversation_id=conversation.id,
                role="assistant",
                content=assistant_text,
                language=language,
            )
            session.add(asst_msg)
            session.flush()

            # ExactMessageArchiveRecord — Phase 06 Memory Nexus: preserve exact bytes & tokens with idempotent dedup
            existing_user_archive = session.scalar(
                _legacy.select(_legacy.ExactMessageArchiveRecord).where(_legacy.ExactMessageArchiveRecord.message_id == user_msg.id)
            )
            if not existing_user_archive:
                user_raw_bytes = len(user_text.encode("utf-8"))
                session.add(
                    _legacy.ExactMessageArchiveRecord(
                        conversation_id=conversation.id,
                        message_id=user_msg.id,
                        user_id=user.id,
                        role="user",
                        raw_text=user_text,
                        char_count=len(user_text),
                        byte_count=user_raw_bytes,
                        estimated_tokens=max(1, len(user_text) // 4),
                        attachment_metadata=_legacy.json.dumps(attachments or []),
                    )
                )
            existing_asst_archive = session.scalar(
                _legacy.select(_legacy.ExactMessageArchiveRecord).where(_legacy.ExactMessageArchiveRecord.message_id == asst_msg.id)
            )
            if not existing_asst_archive:
                asst_raw_bytes = len(assistant_text.encode("utf-8"))
                session.add(
                    _legacy.ExactMessageArchiveRecord(
                        conversation_id=conversation.id,
                        message_id=asst_msg.id,
                        user_id=user.id,
                        role="assistant",
                        raw_text=assistant_text,
                        char_count=len(assistant_text),
                        byte_count=asst_raw_bytes,
                        estimated_tokens=max(1, len(assistant_text) // 4),
                        attachment_metadata="[]",
                    )
                )

            entities = self._upsert_turn_entities(
                session,
                user_id=user_id,
                conversation_id=conversation.id,
                message_id=user_msg.id,
                user_text=user_text,
                assets=attachments or [],
            )
            self._record_episodic_events(
                session,
                user_id=user_id,
                conversation_id=conversation.id,
                message_id=user_msg.id,
                user_text=user_text,
                entities=entities,
                assets=attachments or [],
            )
            self._record_training_candidate(
                session,
                user_id=user_id,
                conversation_id=conversation.id,
                source_message_id=user_msg.id,
                assistant_message_id=asst_msg.id,
                user_text=user_text,
                assistant_text=assistant_text,
                language=language,
                companion_id=companion_id,
                entities=entities,
                assets=attachments or [],
            )

            count = len(
                session.scalars(
                    _legacy.select(_legacy.Message).where(
                        _legacy.Message.conversation_id == conversation.id,
                        _legacy.Message.deleted_at.is_(None),
                    )
                ).all()
            )
            summary_dict = self._build_structured_summary(
                session,
                conversation.id,
                companion_id=companion_id,
            )
            session.add(
                _legacy.ConversationSummary(
                    conversation_id=conversation.id,
                    summary=_legacy.json.dumps(summary_dict, ensure_ascii=False),
                    version=(count // 12) + 1,
                    generated=True,
                )
            )
            session.commit()
            return conversation.id
    def clear_conversation(self, user_id: str, conversation_id: str) -> dict[str, object]:
        with self._factory() as session:
            conversation = session.scalar(
                _legacy.select(_legacy.Conversation).where(
                    _legacy.Conversation.id == conversation_id,
                    _legacy.Conversation.user_id == user_id,
                )
            )
            if conversation is None:
                raise _legacy.HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)
            now = _legacy.datetime.now(_legacy.UTC)
            for message in conversation.messages:
                message.deleted_at = now
            conversation.ended_at = now
            session.add(
                _legacy.AuditEvent(
                    user_id=user_id,
                    action="conversation.clear",
                    resource_type="conversation",
                    resource_id=conversation_id,
                    result="ok",
                )
            )
            session.commit()
            return {"cleared": True, "conversationId": conversation_id}
    def list_conversations(self, user_id: str, *, limit: int = 50, offset: int = 0) -> list[dict]:
        """Return recent conversations for a user, newest first."""
        with self._factory() as session:
            from sqlalchemy import func, select
            from hinaa_api.persistence.orm import Conversation, Message, User

            u = _legacy.lookup_user(session, user_id)
            target_user_id = u.id if u else user_id

            # Subquery for last message and count
            msg_count = (
                select(func.count(Message.id))
                .where(Message.conversation_id == Conversation.id)
                .where(Message.deleted_at.is_(None))
                .correlate(Conversation)
                .scalar_subquery()
            )

            convos = (
                session.query(Conversation)
                .filter((Conversation.user_id == target_user_id) | (Conversation.user_id == user_id))
                .filter(Conversation.ended_at.is_(None))
                .order_by(Conversation.created_at.desc())
                .offset(offset)
                .limit(limit)
                .all()
            )

            results = []
            for c in convos:
                # Get last message preview
                last_msg = (
                    session.query(Message)
                    .filter(Message.conversation_id == c.id)
                    .filter(Message.deleted_at.is_(None))
                    .order_by(Message.created_at.desc())
                    .first()
                )
                preview = ""
                if last_msg:
                    if last_msg.role == "user":
                        preview = last_msg.content[:100] if last_msg.content else ""
                    else:
                        # Assistant content is JSON, extract displayText
                        try:
                            import json
                            data = json.loads(last_msg.content)
                            preview = (data.get("displayText") or "")[:100]
                        except Exception:
                            preview = (last_msg.content or "")[:100]

                msg_ct = (
                    session.query(func.count(Message.id))
                    .filter(Message.conversation_id == c.id)
                    .filter(Message.deleted_at.is_(None))
                    .scalar()
                )

                results.append({
                    "id": c.id,
                    "title": c.title or preview[:60] or "New conversation",
                    "created_at": c.created_at.isoformat() if c.created_at else None,
                    "message_count": msg_ct or 0,
                    "last_message_preview": preview,
                    "companion_id": c.companion_id,
                })
            return results
    def get_conversation_messages(self, user_id: str, conversation_id: str, *, limit: int = 100, offset: int = 0) -> list[dict]:
        """Return messages for a conversation, oldest first."""
        with self._factory() as session:
            from hinaa_api.persistence.orm import Conversation, Message, User

            # Verify ownership
            u = _legacy.lookup_user(session, user_id)
            target_user_id = u.id if u else user_id
            convo = (
                session.query(Conversation)
                .filter(Conversation.id == conversation_id)
                .filter((Conversation.user_id == target_user_id) | (Conversation.user_id == user_id))
                .first()
            )
            if not convo:
                # Missing and not-yours are the same answer: existence must not leak.
                raise _legacy.HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)

            messages = (
                session.query(Message)
                .filter(Message.conversation_id == conversation_id)
                .filter(Message.deleted_at.is_(None))
                .order_by(Message.created_at.asc())
                .offset(offset)
                .limit(limit)
                .all()
            )

            results = []
            for m in messages:
                content = m.content or ""
                display_text = content
                spoken_text = None
                action_draft = None
                assistant_plan = None
                if m.role == "assistant":
                    try:
                        import json
                        data = json.loads(content)
                        display_text = data.get("displayText", content)
                        spoken_text = data.get("spokenText")
                        if (isinstance(data.get("runId"),str) and data["runId"].startswith("run_chat_")) or data.get("memoryChanges"):
                            from hinaa_api.models import AssistantTurnPlan
                            assistant_plan=AssistantTurnPlan.model_validate(data).model_dump(mode="json")

                        tool_requests = data.get("toolRequests") or []
                        for tr in tool_requests:
                            tool_name = tr.get("toolName")
                            params = tr.get("parameters") or {}
                            if tool_name == "reminder.create":
                                action_draft = {
                                    "intent": "reminder.create",
                                    "status": "ready",
                                    "fields": {
                                        "data": {
                                            "title": params.get("title") or "Reminder",
                                            "when": params.get("at") or params.get("display") or "Today",
                                            "isUrgent": False,
                                        }
                                    },
                                }
                                break
                            elif tool_name in ("image_generate", "magnific_image_generate", "freepik_image_generate"):
                                is_completed = bool(params.get("resultUrl") or tr.get("status") == "completed")
                                action_draft = {
                                    "intent": "image.job",
                                    "status": "ready",
                                    "fields": {
                                        "data": {
                                            "prompt": params.get("prompt") or "",
                                            "stage": "saved" if is_completed else "generating",
                                            "isSearchFallback": False,
                                            "thumbnailUrl": params.get("thumbnailUrl") or params.get("resultUrl") or "",
                                            "resultUrl": params.get("resultUrl") or "",
                                        }
                                    },
                                }
                                break
                            elif tool_name in ("web_search", "web_answer", "web_research"):
                                action_draft = {
                                    "intent": "web.search",
                                    "status": "ready",
                                    "fields": {
                                        "data": {
                                            "query": params.get("query") or "",
                                            "sources": params.get("sources") or [],
                                        }
                                    },
                                }
                                break
                            elif tool_name == "image_search":
                                action_draft = {
                                    "intent": "image.job",
                                    "status": "ready",
                                    "fields": {
                                        "data": {
                                            "prompt": params.get("query") or "",
                                            "stage": "saved",
                                            "isSearchFallback": True,
                                            "thumbnailUrl": params.get("thumbnailUrl") or params.get("resultUrl") or "",
                                            "resultUrl": params.get("resultUrl") or "",
                                        }
                                    },
                                }
                                break
                    except Exception:
                        pass
                msg_attachments = []
                if hasattr(m, "attachments") and m.attachments:
                    for att in m.attachments:
                        msg_attachments.append({
                            "asset_id": att.asset_id,
                            "filename": att.filename,
                            "mime_type": att.mime_type,
                            "size_bytes": att.size_bytes,
                            "kind": att.kind,
                            "role": att.role,
                            "url": att.url or f"/v1/assets/{att.asset_id}/file",
                        })

                results.append({
                    "id": m.id,
                    "role": m.role,
                    "content": display_text,
                    "text": display_text,
                    "spoken_text": spoken_text,
                    "language": m.language,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                    "createdAt": m.created_at.isoformat() if m.created_at else None,
                    "attachments": msg_attachments,
                    "action_draft": action_draft,
                    "actionDraft": action_draft,
                    **({"plan": assistant_plan} if assistant_plan else {}),
                })
            return results
    def conversation_accessible(self, user_id: str | None, conversation_id: str | None) -> bool:
        """True when the conversation does not exist yet or belongs to this user."""
        if not conversation_id:
            return True
        with self._factory() as session:
            owner = session.scalar(_legacy.select(_legacy.Conversation.user_id).where(_legacy.Conversation.id == conversation_id))
            if owner is None:
                return True
            return owner == self._lookup_user_id(session, user_id)
    def owned_conversation_messages(
        self, user_id: str | None, conversation_id: str, limit: int
    ) -> list[tuple[str, str]]:
        """Newest ``limit`` user/assistant turns, oldest first, only from the caller's own conversation."""
        with self._factory() as session:
            owner_pk = self._lookup_user_id(session, user_id)
            if owner_pk is None:
                return []
            rows = session.scalars(
                _legacy.select(_legacy.Message)
                .join(_legacy.Conversation, _legacy.Conversation.id == _legacy.Message.conversation_id)
                .where(
                    _legacy.Message.conversation_id == conversation_id,
                    _legacy.Conversation.user_id == owner_pk,
                    _legacy.Message.deleted_at.is_(None),
                )
                .order_by(_legacy.Message.created_at.desc())
                .limit(limit)
            ).all()
            rows = list(reversed(rows))
            return [(m.role, m.content) for m in rows if m.role in ("user", "assistant") and m.content]
    def update_conversation_title(self, user_id: str, conversation_id: str, title: str) -> bool:
        """Update a conversation's title. Returns True if successful."""
        with self._factory() as session:
            from hinaa_api.persistence.orm import Conversation
            convo = (
                session.query(Conversation)
                .filter(Conversation.id == conversation_id)
                .filter(Conversation.user_id == user_id)
                .first()
            )
            if not convo:
                return False
            convo.title = title[:200]
            session.commit()
            return True
    def search_exact_archives(
        self,
        user_id: str,
        query: str = "",
        conversation_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, _legacy.Any]]:
        """Search exact message archives preserving exact text, bytes, token counts and metadata."""
        with self._factory() as session:
            user = self._user(session, user_id)
            stmt = _legacy.select(_legacy.ExactMessageArchiveRecord).where(
                _legacy.ExactMessageArchiveRecord.user_id == user.id
            )
            if conversation_id:
                stmt = stmt.where(_legacy.ExactMessageArchiveRecord.conversation_id == conversation_id)
            if query.strip():
                stmt = stmt.where(_legacy.ExactMessageArchiveRecord.raw_text.ilike(f"%{query.strip()}%"))
            stmt = stmt.order_by(_legacy.ExactMessageArchiveRecord.created_at.desc()).offset(offset).limit(limit)
            records = session.scalars(stmt).all()
            return [
                {
                    "id": r.id,
                    "conversation_id": r.conversation_id,
                    "message_id": r.message_id,
                    "user_id": r.user_id,
                    "role": r.role,
                    "raw_text": r.raw_text,
                    "char_count": r.char_count,
                    "byte_count": r.byte_count,
                    "estimated_tokens": r.estimated_tokens,
                    "attachment_metadata": _legacy._json_loads(r.attachment_metadata, []),
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in records
            ]
    def get_exact_archive(self, user_id: str, message_id: str) -> dict[str, _legacy.Any] | None:
        """Fetch a specific exact message archive by message ID."""
        with self._factory() as session:
            user = self._user(session, user_id)
            r = session.scalar(
                _legacy.select(_legacy.ExactMessageArchiveRecord).where(
                    _legacy.ExactMessageArchiveRecord.user_id == user.id,
                    _legacy.ExactMessageArchiveRecord.message_id == message_id,
                )
            )
            if not r:
                return None
            return {
                "id": r.id,
                "conversation_id": r.conversation_id,
                "message_id": r.message_id,
                "user_id": r.user_id,
                "role": r.role,
                "raw_text": r.raw_text,
                "char_count": r.char_count,
                "byte_count": r.byte_count,
                "estimated_tokens": r.estimated_tokens,
                "attachment_metadata": _legacy._json_loads(r.attachment_metadata, []),
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
    @staticmethod
    def _entity_public(entity: _legacy.ConversationEntity) -> dict[str, _legacy.Any]:
        return {
            "id": entity.id,
            "entityType": entity.entity_type,
            "displayName": entity.display_name,
            "normalizedName": entity.normalized_name,
            "aliases": _legacy._json_loads(entity.aliases_json, []),
            "assetId": entity.asset_id,
            "sourceMessageId": entity.source_message_id,
            "createdAt": entity.created_at.isoformat() if entity.created_at else None,
            "updatedAt": entity.updated_at.isoformat() if entity.updated_at else None,
        }
    def _upsert_turn_entities(
        self,
        session: _legacy.Session,
        *,
        user_id: str,
        conversation_id: str,
        message_id: str,
        user_text: str,
        assets: list[dict[str, _legacy.Any]],
    ) -> list[dict[str, _legacy.Any]]:
        candidates: list[tuple[str, str, list[str], str | None]] = []
        for match in _legacy.ENTITY_NAME_RE.finditer(user_text):
            name = match.group(1).strip(" ,.;:")
            if len(name) >= 2:
                entity_type = (
                    "character"
                    if "girl" in match.group(0).lower() or "character" in match.group(0).lower()
                    else "entity"
                )
                candidates.append((entity_type, name, [name.lower()], None))
        for asset in assets:
            kind = str(asset.get("kind") or "asset")
            asset_id = str(asset.get("asset_id") or asset.get("assetId") or "")
            if not asset_id:
                continue
            label = str(asset.get("filename") or asset_id)
            entity_type = "image" if kind == "image" else kind
            candidates.append((entity_type, label, [asset_id, label.lower()], asset_id))

        output: list[dict[str, _legacy.Any]] = []
        for entity_type, display_name, aliases, asset_id in candidates:
            normalized = _legacy._normalize(display_name)[:240]
            entity = session.scalar(
                _legacy.select(_legacy.ConversationEntity).where(
                    _legacy.ConversationEntity.user_id == user_id,
                    _legacy.ConversationEntity.conversation_id == conversation_id,
                    _legacy.ConversationEntity.entity_type == entity_type,
                    _legacy.ConversationEntity.normalized_name == normalized,
                )
            )
            if entity is None:
                entity = _legacy.ConversationEntity(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    entity_type=entity_type,
                    display_name=display_name[:240],
                    normalized_name=normalized,
                    aliases_json=_legacy.json.dumps(sorted(set(aliases)), ensure_ascii=False),
                    source_message_id=message_id,
                    asset_id=asset_id,
                )
                session.add(entity)
                session.flush()
            else:
                existing_aliases = _legacy._json_loads(entity.aliases_json, [])
                if not isinstance(existing_aliases, list):
                    existing_aliases = []
                merged = sorted({str(a) for a in [*existing_aliases, *aliases] if a})
                entity.aliases_json = _legacy.json.dumps(merged, ensure_ascii=False)
                entity.source_message_id = message_id
                entity.asset_id = entity.asset_id or asset_id
                entity.updated_at = _legacy.datetime.now(_legacy.UTC)
            output.append(self._entity_public(entity))
        return output
    def _record_episodic_events(
        self,
        session: _legacy.Session,
        *,
        user_id: str,
        conversation_id: str,
        message_id: str,
        user_text: str,
        entities: list[dict[str, _legacy.Any]],
        assets: list[dict[str, _legacy.Any]],
    ) -> None:
        lowered = user_text.lower()
        event: str | None = None
        event_type = "interaction"
        if any(word in lowered for word in ("approve", "approved", "keep this", "use this", "pasand")):
            event = f"User approved or preferred an output: {user_text[:240]}"
            event_type = "approval"
        elif any(word in lowered for word in ("reject", "rejected", "don't like", "not this", "redo")):
            event = f"User rejected or requested revision: {user_text[:240]}"
            event_type = "rejection"
        elif entities or assets:
            names = ", ".join(str(e.get("displayName")) for e in entities[:4] if e.get("displayName"))
            event = f"User referenced durable entities/assets: {names or user_text[:160]}"
            event_type = "entity_reference"
        if event:
            session.add(
                _legacy.EpisodicMemory(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    event=event,
                    event_type=event_type,
                    source_message_id=message_id,
                    importance=2 if event_type in {"approval", "rejection"} else 1,
                )
            )
    def _record_training_candidate(
        self,
        session: _legacy.Session,
        *,
        user_id: str,
        conversation_id: str,
        source_message_id: str,
        assistant_message_id: str,
        user_text: str,
        assistant_text: str,
        language: str,
        companion_id: str,
        entities: list[dict[str, _legacy.Any]],
        assets: list[dict[str, _legacy.Any]],
    ) -> None:
        metadata = {
            "language": language,
            "companion_id": companion_id,
            "assistant_message_id": assistant_message_id,
            "entity_ids": [entity.get("id") for entity in entities if entity.get("id")],
            "asset_ids": [
                asset.get("asset_id") or asset.get("assetId")
                for asset in assets
                if asset.get("asset_id") or asset.get("assetId")
            ],
            "training_policy": "offline_review_required",
            "online_weight_update": False,
        }
        session.add(
            _legacy.TrainingExampleCandidate(
                user_id=user_id,
                conversation_id=conversation_id,
                source_message_id=source_message_id,
                candidate_type="conversation_turn",
                input_text=user_text[:100000],
                output_text=assistant_text[:120000],
                metadata_json=_legacy.json.dumps(metadata, ensure_ascii=False),
                status="pending_review",
                quality_score=0,
            )
        )
    def _build_structured_summary(
        self,
        session: _legacy.Session,
        conversation_id: str,
        *,
        companion_id: str,
    ) -> dict[str, _legacy.Any]:
        previous = (
            session.query(_legacy.ConversationSummary)
            .filter(_legacy.ConversationSummary.conversation_id == conversation_id)
            .order_by(_legacy.ConversationSummary.created_at.desc())
            .first()
        )
        summary = {**_legacy._empty_summary(), **_legacy._summary_payload(previous.summary if previous else None)}
        messages = (
            session.query(_legacy.Message)
            .filter(_legacy.Message.conversation_id == conversation_id)
            .filter(_legacy.Message.deleted_at.is_(None))
            .order_by(_legacy.Message.created_at.desc())
            .limit(12)
            .all()
        )
        messages.reverse()
        entities = (
            session.query(_legacy.ConversationEntity)
            .filter(_legacy.ConversationEntity.conversation_id == conversation_id)
            .order_by(_legacy.ConversationEntity.updated_at.desc())
            .limit(12)
            .all()
        )
        for message in messages:
            if message.role != "user":
                continue
            text = message.content or ""
            goal_match = _legacy.FIRST_PERSON_GOAL_RE.search(text)
            if goal_match:
                summary["current_goal"] = goal_match.group(0).strip()
                summary["unfinished_tasks"] = _legacy._bounded_append(
                    list(summary.get("unfinished_tasks") or []),
                    {"message_id": message.id, "goal": goal_match.group(0).strip()},
                    limit=10,
                )
            if "?" in text:
                summary["open_questions"] = _legacy._bounded_append(
                    list(summary.get("open_questions") or []),
                    {"message_id": message.id, "question": text[:240]},
                    limit=10,
                )
        for entity in entities:
            summary["important_entities"] = _legacy._bounded_append(
                list(summary.get("important_entities") or []),
                self._entity_public(entity),
                limit=12,
            )
            if entity.asset_id:
                summary["important_assets"] = _legacy._bounded_append(
                    list(summary.get("important_assets") or []),
                    {"asset_id": entity.asset_id, "type": entity.entity_type, "name": entity.display_name},
                    limit=12,
                )
        summary["companion_id"] = companion_id
        summary["updated_at"] = _legacy.datetime.now(_legacy.UTC).isoformat()
        return summary
    def recent_working_context(
        self,
        user_id: str,
        conversation_id: str,
        limit: int = 12,
    ) -> dict[str, _legacy.Any]:
        with self._factory() as session:
            conversation = session.scalar(
                _legacy.select(_legacy.Conversation).where(
                    _legacy.Conversation.id == conversation_id,
                    _legacy.Conversation.user_id == user_id,
                )
            )
            if conversation is None:
                raise _legacy.HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)

            all_messages = (
                session.query(_legacy.Message)
                .filter(_legacy.Message.conversation_id == conversation_id)
                .filter(_legacy.Message.deleted_at.is_(None))
                .order_by(_legacy.Message.created_at.asc())
                .all()
            )
            messages = all_messages[-max(2, limit * 2):] if all_messages else []

            recent_messages = [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "language": m.language,
                    "createdAt": m.created_at.isoformat() if m.created_at else None,
                }
                for m in messages
            ]

            summary_record = (
                session.query(_legacy.ConversationSummary)
                .filter(_legacy.ConversationSummary.conversation_id == conversation_id)
                .order_by(_legacy.ConversationSummary.created_at.desc())
                .first()
            )
            rolling_summary = _legacy._summary_payload(summary_record.summary if summary_record else None)
            if not rolling_summary or not rolling_summary.get("current_goal"):
                rolling_summary = self._build_structured_summary(
                    session,
                    conversation_id,
                    companion_id=conversation.companion_id,
                )

            entities = (
                session.query(_legacy.ConversationEntity)
                .filter(_legacy.ConversationEntity.user_id == user_id)
                .filter(_legacy.ConversationEntity.conversation_id == conversation_id)
                .order_by(_legacy.ConversationEntity.updated_at.desc())
                .limit(20)
                .all()
            )

            episodic = (
                session.query(_legacy.EpisodicMemory)
                .filter(_legacy.EpisodicMemory.user_id == user_id)
                .filter(_legacy.EpisodicMemory.conversation_id == conversation_id)
                .order_by(_legacy.EpisodicMemory.created_at.desc())
                .limit(20)
                .all()
            )
            episodic.reverse()

            return {
                "conversationId": conversation_id,
                "recentMessages": recent_messages,
                "rollingSummary": rolling_summary,
                "entities": [self._entity_public(e) for e in entities],
                "episodicEvents": [
                    {
                        "id": ev.id,
                        "type": ev.event_type,
                        "event": ev.event,
                        "importance": ev.importance,
                        "createdAt": ev.created_at.isoformat() if ev.created_at else None,
                    }
                    for ev in episodic
                ],
                "updatedAt": _legacy.datetime.now(_legacy.UTC).isoformat(),
            }
    def resolve_reference_intent(
        self,
        user_id: str,
        conversation_id: str,
        text: str,
        project_state: dict[str, _legacy.Any] | None = None,
    ) -> dict[str, _legacy.Any]:
        with self._factory() as session:
            conversation = session.scalar(
                _legacy.select(_legacy.Conversation).where(
                    _legacy.Conversation.id == conversation_id,
                    _legacy.Conversation.user_id == user_id,
                )
            )
            if conversation is None:
                raise _legacy.HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)

            lowered = text.lower()
            ref_keywords = (
                "continue", "keep", "her", "him", "them", "it", "this", "that",
                "previous", "before", "earlier", "like before", "like the previous",
                "same", "redo", "again", "modify", "change", "resume",
            )
            has_reference = any(k in lowered for k in ref_keywords)

            intent = "continue_task"
            if any(w in lowered for w in ("modify", "change", "redo", "like before", "make her", "adjust", "not this")):
                if "continue" in lowered and "like" in lowered:
                    intent = "continue_task"
                elif "redo" in lowered or "modify" in lowered or "change" in lowered:
                    intent = "modify_previous"
                else:
                    intent = "continue_task"
            elif "continue" in lowered or "proceed" in lowered or "resume" in lowered:
                intent = "continue_task"
            elif has_reference:
                intent = "continue_task"
            else:
                intent = "new_task"

            entities = (
                session.query(_legacy.ConversationEntity)
                .filter(_legacy.ConversationEntity.user_id == user_id)
                .filter(_legacy.ConversationEntity.conversation_id == conversation_id)
                .order_by(_legacy.ConversationEntity.updated_at.desc())
                .all()
            )
            target_entity = None
            if entities:
                for ent in entities:
                    if ent.display_name.lower() in lowered or ent.normalized_name in lowered:
                        target_entity = self._entity_public(ent)
                        break
                if not target_entity:
                    if any(p in lowered for p in ("her", "she", "girl")):
                        target_entity = next(
                            (self._entity_public(e) for e in entities if e.entity_type == "character"),
                            self._entity_public(entities[0]),
                        )
                    else:
                        target_entity = self._entity_public(entities[0])

            target_asset = None
            attachment = (
                session.query(_legacy.MessageAttachment)
                .join(_legacy.Message, _legacy.MessageAttachment.message_id == _legacy.Message.id)
                .filter(_legacy.Message.conversation_id == conversation_id)
                .order_by(_legacy.MessageAttachment.created_at.desc())
                .first()
            )
            if attachment:
                target_asset = {
                    "asset_id": attachment.asset_id,
                    "kind": attachment.kind,
                    "filename": attachment.filename,
                    "url": attachment.url,
                }
            elif target_entity and target_entity.get("assetId"):
                target_asset = {"asset_id": target_entity["assetId"]}

            summary_record = (
                session.query(_legacy.ConversationSummary)
                .filter(_legacy.ConversationSummary.conversation_id == conversation_id)
                .order_by(_legacy.ConversationSummary.created_at.desc())
                .first()
            )
            summary_data = _legacy._summary_payload(summary_record.summary if summary_record else None)
            unfinished_task = None
            tasks = summary_data.get("unfinished_tasks") or []
            if tasks:
                unfinished_task = tasks[-1]
            elif summary_data.get("current_goal"):
                unfinished_task = {"goal": summary_data["current_goal"]}

            return {
                "hasReference": has_reference,
                "intent": intent,
                "targetEntity": target_entity,
                "targetAsset": target_asset,
                "unfinishedTask": unfinished_task,
                "resolutionSource": {
                    "recentMessages": True,
                    "rollingSummary": True,
                },
            }
    def list_training_candidates(
        self,
        user_id: str,
        status: str = "pending_review",
        limit: int = 50,
    ) -> list[dict[str, _legacy.Any]]:
        with self._factory() as session:
            query = (
                session.query(_legacy.TrainingExampleCandidate)
                .filter(_legacy.TrainingExampleCandidate.user_id == user_id)
            )
            if status:
                query = query.filter(_legacy.TrainingExampleCandidate.status == status)
            records = query.order_by(_legacy.TrainingExampleCandidate.created_at.desc()).limit(limit).all()

            return [
                {
                    "id": r.id,
                    "conversationId": r.conversation_id,
                    "sourceMessageId": r.source_message_id,
                    "candidateType": r.candidate_type,
                    "inputText": r.input_text,
                    "outputText": r.output_text,
                    "status": r.status,
                    "qualityScore": r.quality_score,
                    "metadata": _legacy._json_loads(r.metadata_json, {}),
                    "createdAt": r.created_at.isoformat() if r.created_at else None,
                    "reviewedAt": r.reviewed_at.isoformat() if r.reviewed_at else None,
                }
                for r in records
            ]
