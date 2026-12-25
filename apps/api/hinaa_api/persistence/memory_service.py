from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.exc import IntegrityError

from ..errors import HinaaError
from .orm import (
    AuditEvent,
    Conversation,
    ConversationEntity,
    ConversationSummary,
    EpisodicMemory,
    ExactMessageArchiveRecord,
    ExplicitMemory,
    MemoryConsent,
    Message,
    MessageAttachment,
    TrainingExampleCandidate,
    User,
)

SENSITIVE = re.compile(
    r"\b(password|api[_ ]?key|ssn|credit card|bank account|biometric)\b",
    re.IGNORECASE,
)
ENTITY_NAME_RE = re.compile(
    r"\b(?:character(?:\s+girl)?|girl|hero|companion)?\s*(?:named|called)\s+([A-Za-z0-9_-]+)",
    re.IGNORECASE,
)
FIRST_PERSON_GOAL_RE = re.compile(
    r"\b(?:create|make|build|generate|design|continue|draw|produce|render|craft)\b.*",
    re.IGNORECASE,
)


def _uuid() -> str:
    return str(uuid.uuid4())


def _json_loads(val: Any, default: Any = None) -> Any:
    if not val:
        return default
    try:
        return json.loads(val)
    except Exception:
        return default


def _empty_summary() -> dict[str, Any]:
    return {
        "current_goal": None,
        "unfinished_tasks": [],
        "open_questions": [],
        "important_entities": [],
        "important_assets": [],
        "companion_id": "hinaa",
        "updated_at": None,
    }


def _summary_payload(summary_raw: str | None) -> dict[str, Any]:
    if not summary_raw:
        return {}
    try:
        data = json.loads(summary_raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {"summary": summary_raw}


def _bounded_append(items: list[Any], item: Any, limit: int = 10) -> list[Any]:
    out = [i for i in items if i != item]
    out.append(item)
    return out[-limit:]


def _normalize(content: str) -> str:
    return re.sub(r"\s+", " ", content.strip().lower())


def _hash(content: str) -> str:
    return hashlib.sha256(_normalize(content).encode("utf-8")).hexdigest()


class MemoryService:
    """Consent-controlled durable memory. pgvector intentionally deferred."""

    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory

    def resolve_user(self, auth_subject_or_id: str) -> User:
        """Accept either a users.id or an auth subject.

        `ensure_user` keys on the auth subject, so feeding it a uuid would mint a
        second row for the same person and split their memory in two.
        """
        with self._factory() as session:
            by_id = session.scalar(select(User).where(User.id == auth_subject_or_id))
        if by_id is not None:
            return by_id
        return self.ensure_user(auth_subject_or_id)

    def ensure_user(self, auth_subject: str) -> User:
        with self._factory() as session:
            user = session.scalar(select(User).where(User.auth_subject == auth_subject))
            if user is None:
                user = User(auth_subject=auth_subject)
                session.add(user)
                try:
                    session.flush()
                    session.add(MemoryConsent(user_id=user.id, purpose="explicit_memory", action="account_created"))
                    session.commit()
                    session.refresh(user)
                except IntegrityError:
                    # Concurrent authenticated requests can create the same subject.
                    # Roll back the losing insert and reuse the committed identity.
                    session.rollback()
                    user = session.scalar(select(User).where(User.auth_subject == auth_subject))
                    if user is None:
                        raise
            return user

    def set_memory_enabled(self, user_id: str, enabled: bool) -> dict[str, object]:
        with self._factory() as session:
            user = self._user(session, user_id)
            user.memory_enabled = enabled
            session.add(
                MemoryConsent(
                    user_id=user.id,
                    purpose="explicit_memory",
                    action="enable" if enabled else "disable",
                )
            )
            session.add(
                AuditEvent(
                    user_id=user.id,
                    action="memory.toggle",
                    resource_type="user",
                    resource_id=user.id,
                    result="ok",
                )
            )
            session.commit()
            return {"memoryEnabled": user.memory_enabled}

    @staticmethod
    def _hash_owner(session, user_pk: str, digest: str) -> ExplicitMemory | None:
        """The row that owns this content hash for this user, live or not.

        ``uq_user_memory_hash`` carries no liveness filter, and ``forget`` only
        soft-deletes, so a row she no longer shows still blocks an INSERT of the
        same text. Every write that picks a hash has to find its owner first.
        """
        return session.scalar(
            select(ExplicitMemory).where(
                ExplicitMemory.user_id == user_pk,
                ExplicitMemory.normalized_hash == digest,
            )
        )

    @staticmethod
    def _is_dormant(row: ExplicitMemory) -> bool:
        return row.deleted_at is not None or row.status in {"revoked", "superseded"}

    @staticmethod
    def _restore(row: ExplicitMemory, *, explicit: bool, source_turn_ref: str | None) -> None:
        """Bring a forgotten row back, rather than inserting a second owner."""
        row.deleted_at = None
        row.status = "approved" if explicit else "pending"
        row.consent_state = "explicit" if explicit else "pending"
        if source_turn_ref:
            row.source_turn_ref = source_turn_ref

    def remember(
        self,
        user_id: str,
        content: str,
        *,
        category: str = "other",
        source_turn_ref: str | None = None,
        explicit: bool = True,
    ) -> dict[str, object]:
        text = content.strip()
        if not text or len(text) > 500:
            raise HinaaError("MEMORY_INVALID", "Memory content is empty or too long.", 422, False)
        if SENSITIVE.search(text):
            raise HinaaError(
                "MEMORY_SENSITIVE_BLOCKED",
                "That looks like sensitive credential data and was not stored.",
                422,
                False,
            )
        with self._factory() as session:
            user = self._user(session, user_id)
            if not user.memory_enabled:
                raise HinaaError(
                    "MEMORY_DISABLED",
                    "Memory is disabled. Enable it in privacy settings first.",
                    409,
                    True,
                )
            digest = _hash(text)
            existing = self._hash_owner(session, user.id, digest)
            if existing is not None:
                existing.updated_at = datetime.now(UTC)
                revived = self._is_dormant(existing)
                if revived:
                    self._restore(existing, explicit=explicit, source_turn_ref=source_turn_ref)
                    # Re-storing something he had deleted is fresh consent, and
                    # the audit trail should show that, not silently reuse the
                    # original row.
                    session.add(
                        MemoryConsent(
                            user_id=user.id,
                            purpose="explicit_memory",
                            action="remember",
                        )
                    )
                    session.add(
                        AuditEvent(
                            user_id=user.id,
                            action="memory.remember",
                            resource_type="memory",
                            resource_id=existing.id,
                            result="ok",
                        )
                    )
                session.commit()
                session.refresh(existing)
                return self._public_memory(existing)
            status = "approved" if explicit else "pending"
            memory = ExplicitMemory(
                user_id=user.id,
                content=text,
                normalized_hash=digest,
                category=category,
                status=status,
                consent_state="explicit" if explicit else "pending",
                source_turn_ref=source_turn_ref,
            )
            session.add(memory)
            session.flush()
            session.add(
                MemoryConsent(
                    user_id=user.id,
                    purpose="explicit_memory",
                    action="remember",
                )
            )
            session.add(
                AuditEvent(
                    user_id=user.id,
                    action="memory.remember",
                    resource_type="memory",
                    resource_id=memory.id,
                    result="ok",
                )
            )
            session.commit()
            session.refresh(memory)
            return self._public_memory(memory)

    def list_memories(self, user_id: str) -> list[dict[str, object]]:
        with self._factory() as session:
            self._user(session, user_id)
            rows = session.scalars(
                select(ExplicitMemory)
                .where(
                    ExplicitMemory.user_id == user_id,
                    ExplicitMemory.deleted_at.is_(None),
                    ExplicitMemory.status.in_(("approved", "pending")),
                )
                .order_by(ExplicitMemory.created_at.desc())
            ).all()
            return [self._public_memory(row) for row in rows]

    def forget(self, user_id: str, memory_id: str) -> dict[str, object]:
        with self._factory() as session:
            memory = session.scalar(
                select(ExplicitMemory).where(
                    ExplicitMemory.id == memory_id,
                    ExplicitMemory.user_id == user_id,
                    ExplicitMemory.deleted_at.is_(None),
                )
            )
            if memory is None:
                raise HinaaError("MEMORY_NOT_FOUND", "That memory was not found.", 404, False)
            memory.deleted_at = datetime.now(UTC)
            memory.status = "revoked"
            session.add(
                AuditEvent(
                    user_id=user_id,
                    action="memory.forget",
                    resource_type="memory",
                    resource_id=memory_id,
                    result="ok",
                )
            )
            session.commit()
            return {"forgotten": True, "id": memory_id}

    def update_memory(
        self, user_id: str, memory_id: str, content: str, expires_at: datetime | None = None
    ) -> dict[str, object]:
        text = content.strip()
        if not text or len(text) > 500:
            raise HinaaError("MEMORY_INVALID", "Memory content is empty or too long.", 422, False)
        if SENSITIVE.search(text):
            raise HinaaError(
                "MEMORY_SENSITIVE_BLOCKED",
                "That looks like sensitive credential data and was not stored.",
                422,
                False,
            )
        with self._factory() as session:
            memory = session.scalar(
                select(ExplicitMemory).where(
                    ExplicitMemory.id == memory_id,
                    ExplicitMemory.user_id == user_id,
                    ExplicitMemory.deleted_at.is_(None),
                )
            )
            if memory is None:
                raise HinaaError("MEMORY_NOT_FOUND", "That memory was not found.", 404, False)
            digest = _hash(text)
            owner = self._hash_owner(session, memory.user_id, digest)
            if owner is not None and owner.id != memory.id:
                # Leaving the old hash behind while changing the content detached
                # this row from the dedupe index, so the edited text could be
                # stored a second time later. Carrying the new hash instead needs
                # its current owner settled first, or the unique index rejects it.
                if self._is_dormant(owner):
                    # A row he already forgot still holds the hash. He cannot see
                    # or recall it, so it must not block this edit forever.
                    session.delete(owner)
                else:
                    raise HinaaError(
                        "MEMORY_DUPLICATE",
                        "She already remembers it exactly that way.",
                        409,
                        True,
                    )
            memory.content = text
            memory.normalized_hash = digest
            memory.expires_at = expires_at
            memory.updated_at = datetime.now(UTC)
            session.add(
                AuditEvent(
                    user_id=user_id,
                    action="memory.update",
                    resource_type="memory",
                    resource_id=memory_id,
                    result="ok",
                )
            )
            session.commit()
            session.refresh(memory)
            return self._public_memory(memory)

    def supersede_memory(
        self,
        user_id: str,
        old_memory_id: str,
        new_content: str,
        *,
        category: str | None = None,
        source_turn_ref: str | None = None,
    ) -> tuple[dict[str, object], dict[str, object]]:
        text = new_content.strip()
        if not text or len(text) > 500:
            raise HinaaError("MEMORY_INVALID", "Memory content is empty or too long.", 422, False)
        if SENSITIVE.search(text):
            raise HinaaError(
                "MEMORY_SENSITIVE_BLOCKED",
                "That looks like sensitive credential data and was not stored.",
                422,
                False,
            )
        with self._factory() as session:
            user = self._user(session, user_id)
            if not user.memory_enabled:
                raise HinaaError(
                    "MEMORY_DISABLED",
                    "Memory is disabled. Enable it in privacy settings first.",
                    409,
                    True,
                )
            old_mem = session.scalar(
                select(ExplicitMemory).where(
                    ExplicitMemory.id == old_memory_id,
                    ExplicitMemory.user_id == user.id,
                    ExplicitMemory.deleted_at.is_(None),
                )
            )
            if old_mem is None:
                raise HinaaError("MEMORY_NOT_FOUND", "That memory was not found.", 404, False)

            new_digest = _hash(text)
            owner = self._hash_owner(session, user.id, new_digest)
            if owner is not None and owner.id == old_mem.id:
                # He restated the memory exactly as it already reads. There is
                # nothing to replace, and writing a second row for the same hash
                # would fail the unique index.
                owner.updated_at = datetime.now(UTC)
                session.commit()
                session.refresh(owner)
                unchanged = self._public_memory(owner)
                return unchanged, unchanged
            if owner is not None:
                # Another row owns this text, so the old memory retires in favour
                # of it. Inserting a second row for the same hash raised
                # IntegrityError straight out of the endpoint: editing one memory
                # into text she had held before, or into text another memory
                # already says, failed as a 500 and left both rows as they were.
                new_mem = owner
                if self._is_dormant(new_mem):
                    self._restore(
                        new_mem,
                        explicit=True,
                        source_turn_ref=source_turn_ref or f"supersedes:{old_mem.id}",
                    )
                new_mem.updated_at = datetime.now(UTC)
            else:
                new_mem = ExplicitMemory(
                    user_id=user.id,
                    content=text,
                    normalized_hash=new_digest,
                    category=category or old_mem.category,
                    status="approved",
                    consent_state="explicit",
                    source_turn_ref=source_turn_ref or f"supersedes:{old_mem.id}",
                )
                session.add(new_mem)
                session.flush()

            old_mem.status = "superseded"
            old_mem.superseded_by_id = new_mem.id
            old_mem.updated_at = datetime.now(UTC)

            session.add(
                AuditEvent(
                    user_id=user.id,
                    action="memory.supersede",
                    resource_type="memory",
                    resource_id=new_mem.id,
                    result="ok",
                )
            )
            session.commit()
            session.refresh(old_mem)
            session.refresh(new_mem)
            return self._public_memory(old_mem), self._public_memory(new_mem)

    def approved_memory_blocks(self, user_id: str, limit: int = 24) -> tuple[str, ...]:
        with self._factory() as session:
            user = session.scalar(select(User).where((User.id == user_id) | (User.auth_subject == user_id)))
            if user is None or not user.memory_enabled:
                return ()
            rows = session.scalars(
                select(ExplicitMemory)
                .where(
                    (ExplicitMemory.user_id == user.id) | (ExplicitMemory.user_id == user_id),
                    ExplicitMemory.deleted_at.is_(None),
                    ExplicitMemory.status.in_(("approved", "pending")),
                    or_(ExplicitMemory.expires_at.is_(None), ExplicitMemory.expires_at > datetime.now(UTC)),
                )
                .order_by(ExplicitMemory.updated_at.desc())
                .limit(limit)
            ).all()
            return tuple(f"memory:{row.id}: {row.content}" for row in rows)

    def append_turn(
        self,
        user_id: str,
        companion_id: str,
        conversation_id: str | None,
        user_text: str,
        assistant_text: str,
        language: str,
        attachments: list[dict[str, Any]] | None = None,
    ) -> str:
        with self._factory() as session:
            user = self._user(session, user_id)
            conversation: Conversation | None = None
            if conversation_id:
                conversation = session.scalar(
                    select(Conversation).where(
                        Conversation.id == conversation_id,
                    )
                )
                if conversation is not None and conversation.user_id != user.id:
                    # Someone else's conversation: never append to it, and answer
                    # exactly as for a missing one so its existence does not leak.
                    raise HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)
            if conversation is None:
                conversation = Conversation(
                    id=conversation_id or _uuid(),
                    user_id=user.id,
                    companion_id=companion_id,
                )
                session.add(conversation)
                session.flush()

            user_msg = Message(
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
                        MessageAttachment(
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

            asst_msg = Message(
                conversation_id=conversation.id,
                role="assistant",
                content=assistant_text,
                language=language,
            )
            session.add(asst_msg)
            session.flush()

            # ExactMessageArchiveRecord — Phase 06 Memory Nexus: preserve exact bytes & tokens with idempotent dedup
            existing_user_archive = session.scalar(
                select(ExactMessageArchiveRecord).where(ExactMessageArchiveRecord.message_id == user_msg.id)
            )
            if not existing_user_archive:
                user_raw_bytes = len(user_text.encode("utf-8"))
                session.add(
                    ExactMessageArchiveRecord(
                        conversation_id=conversation.id,
                        message_id=user_msg.id,
                        user_id=user.id,
                        role="user",
                        raw_text=user_text,
                        char_count=len(user_text),
                        byte_count=user_raw_bytes,
                        estimated_tokens=max(1, len(user_text) // 4),
                        attachment_metadata=json.dumps(attachments or []),
                    )
                )
            existing_asst_archive = session.scalar(
                select(ExactMessageArchiveRecord).where(ExactMessageArchiveRecord.message_id == asst_msg.id)
            )
            if not existing_asst_archive:
                asst_raw_bytes = len(assistant_text.encode("utf-8"))
                session.add(
                    ExactMessageArchiveRecord(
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
                    select(Message).where(
                        Message.conversation_id == conversation.id,
                        Message.deleted_at.is_(None),
                    )
                ).all()
            )
            summary_dict = self._build_structured_summary(
                session,
                conversation.id,
                companion_id=companion_id,
            )
            session.add(
                ConversationSummary(
                    conversation_id=conversation.id,
                    summary=json.dumps(summary_dict, ensure_ascii=False),
                    version=(count // 12) + 1,
                    generated=True,
                )
            )
            session.commit()
            return conversation.id

    def clear_conversation(self, user_id: str, conversation_id: str) -> dict[str, object]:
        with self._factory() as session:
            conversation = session.scalar(
                select(Conversation).where(
                    Conversation.id == conversation_id,
                    Conversation.user_id == user_id,
                )
            )
            if conversation is None:
                raise HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)
            now = datetime.now(UTC)
            for message in conversation.messages:
                message.deleted_at = now
            conversation.ended_at = now
            session.add(
                AuditEvent(
                    user_id=user_id,
                    action="conversation.clear",
                    resource_type="conversation",
                    resource_id=conversation_id,
                    result="ok",
                )
            )
            session.commit()
            return {"cleared": True, "conversationId": conversation_id}

    def export_data(self, user_id: str) -> dict[str, object]:
        with self._factory() as session:
            user = self._user(session, user_id)
            memories = self.list_memories(user_id)
            conversations = session.scalars(
                select(Conversation).where(Conversation.user_id == user_id)
            ).all()
            return {
                "userId": user.id,
                "memoryEnabled": user.memory_enabled,
                "exportedAt": datetime.now(UTC).isoformat(),
                "memories": memories,
                "conversationCount": len(conversations),
                "note": "Export excludes deleted content and never includes provider secrets.",
            }

    def delete_all_memories(self, user_id: str) -> dict[str, object]:
        with self._factory() as session:
            self._user(session, user_id)
            now = datetime.now(UTC)
            for memory in session.scalars(
                select(ExplicitMemory).where(
                    ExplicitMemory.user_id == user_id,
                    ExplicitMemory.deleted_at.is_(None),
                )
            ):
                memory.deleted_at = now
                memory.status = "revoked"
            session.add(
                AuditEvent(
                    user_id=user_id,
                    action="memory.clear_all",
                    resource_type="user",
                    resource_id=user_id,
                    result="ok",
                )
            )
            session.commit()
            return {"cleared": True}

    def delete_all(self, user_id: str) -> dict[str, object]:
        with self._factory() as session:
            user = self._user(session, user_id)
            now = datetime.now(UTC)
            for memory in session.scalars(
                select(ExplicitMemory).where(ExplicitMemory.user_id == user_id)
            ):
                memory.deleted_at = now
                memory.status = "revoked"
            for conversation in session.scalars(
                select(Conversation).where(Conversation.user_id == user_id)
            ):
                conversation.ended_at = now
                for message in conversation.messages:
                    message.deleted_at = now
            user.deleted_at = now
            user.status = "deleted"
            user.memory_enabled = False
            session.add(
                AuditEvent(
                    user_id=user_id,
                    action="account.delete_all",
                    resource_type="user",
                    resource_id=user_id,
                    result="ok",
                )
            )
            session.commit()
            return {"deleted": True}

    def privacy_status(self, user_id: str) -> dict[str, object]:
        with self._factory() as session:
            user = self._user(session, user_id)
            active = len(
                session.scalars(
                    select(ExplicitMemory).where(
                        ExplicitMemory.user_id == user_id,
                        ExplicitMemory.deleted_at.is_(None),
                        ExplicitMemory.status == "approved",
                    )
                ).all()
            )
            return {
                "memoryEnabled": user.memory_enabled,
                "activeMemoryCount": active,
                "policyVersion": "privacy-1.0.0",
                "retention": {
                    "rawAudio": "not stored by default",
                    "deletedPurgeDays": 30,
                    "summariesAreGenerated": True,
                },
                "providers": {
                    "gemini": "conversation text when real mode enabled",
                    "azureSpeech": "audio stream when real mode enabled",
                },
            }

    def list_conversations(self, user_id: str, *, limit: int = 50, offset: int = 0) -> list[dict]:
        """Return recent conversations for a user, newest first."""
        with self._factory() as session:
            from sqlalchemy import func, select
            from .orm import Conversation, Message, User
            
            u = session.scalar(select(User).where((User.id == user_id) | (User.auth_subject == user_id)))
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
            from .orm import Conversation, Message, User
            
            # Verify ownership
            u = session.scalar(select(User).where((User.id == user_id) | (User.auth_subject == user_id)))
            target_user_id = u.id if u else user_id
            convo = (
                session.query(Conversation)
                .filter(Conversation.id == conversation_id)
                .filter((Conversation.user_id == target_user_id) | (Conversation.user_id == user_id))
                .first()
            )
            if not convo:
                # Missing and not-yours are the same answer: existence must not leak.
                raise HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)
            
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
                if m.role == "assistant":
                    try:
                        import json
                        data = json.loads(content)
                        display_text = data.get("displayText", content)
                        spoken_text = data.get("spokenText")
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
                })
            return results

    def _lookup_user_id(self, session: Session, user_id: str | None) -> str | None:
        """users.id for an id or auth subject, without creating a row."""
        if not user_id:
            return None
        found = session.scalar(
            select(User.id).where((User.id == user_id) | (User.auth_subject == user_id))
        )
        return str(found) if found else None

    def conversation_accessible(self, user_id: str | None, conversation_id: str | None) -> bool:
        """True when the conversation does not exist yet or belongs to this user."""
        if not conversation_id:
            return True
        with self._factory() as session:
            owner = session.scalar(select(Conversation.user_id).where(Conversation.id == conversation_id))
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
                select(Message)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Message.conversation_id == conversation_id,
                    Conversation.user_id == owner_pk,
                    Message.deleted_at.is_(None),
                )
                .order_by(Message.created_at.desc())
                .limit(limit)
            ).all()
            rows = list(reversed(rows))
            return [(m.role, m.content) for m in rows if m.role in ("user", "assistant") and m.content]

    def update_conversation_title(self, user_id: str, conversation_id: str, title: str) -> bool:
        """Update a conversation's title. Returns True if successful."""
        with self._factory() as session:
            from .orm import Conversation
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
    ) -> list[dict[str, Any]]:
        """Search exact message archives preserving exact text, bytes, token counts and metadata."""
        with self._factory() as session:
            user = self._user(session, user_id)
            stmt = select(ExactMessageArchiveRecord).where(
                ExactMessageArchiveRecord.user_id == user.id
            )
            if conversation_id:
                stmt = stmt.where(ExactMessageArchiveRecord.conversation_id == conversation_id)
            if query.strip():
                stmt = stmt.where(ExactMessageArchiveRecord.raw_text.ilike(f"%{query.strip()}%"))
            stmt = stmt.order_by(ExactMessageArchiveRecord.created_at.desc()).offset(offset).limit(limit)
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
                    "attachment_metadata": _json_loads(r.attachment_metadata, []),
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in records
            ]

    def get_exact_archive(self, user_id: str, message_id: str) -> dict[str, Any] | None:
        """Fetch a specific exact message archive by message ID."""
        with self._factory() as session:
            user = self._user(session, user_id)
            r = session.scalar(
                select(ExactMessageArchiveRecord).where(
                    ExactMessageArchiveRecord.user_id == user.id,
                    ExactMessageArchiveRecord.message_id == message_id,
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
                "attachment_metadata": _json_loads(r.attachment_metadata, []),
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }

    @staticmethod
    def _entity_public(entity: ConversationEntity) -> dict[str, Any]:
        return {
            "id": entity.id,
            "entityType": entity.entity_type,
            "displayName": entity.display_name,
            "normalizedName": entity.normalized_name,
            "aliases": _json_loads(entity.aliases_json, []),
            "assetId": entity.asset_id,
            "sourceMessageId": entity.source_message_id,
            "createdAt": entity.created_at.isoformat() if entity.created_at else None,
            "updatedAt": entity.updated_at.isoformat() if entity.updated_at else None,
        }

    def _upsert_turn_entities(
        self,
        session: Session,
        *,
        user_id: str,
        conversation_id: str,
        message_id: str,
        user_text: str,
        assets: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        candidates: list[tuple[str, str, list[str], str | None]] = []
        for match in ENTITY_NAME_RE.finditer(user_text):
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

        output: list[dict[str, Any]] = []
        for entity_type, display_name, aliases, asset_id in candidates:
            normalized = _normalize(display_name)[:240]
            entity = session.scalar(
                select(ConversationEntity).where(
                    ConversationEntity.user_id == user_id,
                    ConversationEntity.conversation_id == conversation_id,
                    ConversationEntity.entity_type == entity_type,
                    ConversationEntity.normalized_name == normalized,
                )
            )
            if entity is None:
                entity = ConversationEntity(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    entity_type=entity_type,
                    display_name=display_name[:240],
                    normalized_name=normalized,
                    aliases_json=json.dumps(sorted(set(aliases)), ensure_ascii=False),
                    source_message_id=message_id,
                    asset_id=asset_id,
                )
                session.add(entity)
                session.flush()
            else:
                existing_aliases = _json_loads(entity.aliases_json, [])
                if not isinstance(existing_aliases, list):
                    existing_aliases = []
                merged = sorted({str(a) for a in [*existing_aliases, *aliases] if a})
                entity.aliases_json = json.dumps(merged, ensure_ascii=False)
                entity.source_message_id = message_id
                entity.asset_id = entity.asset_id or asset_id
                entity.updated_at = datetime.now(UTC)
            output.append(self._entity_public(entity))
        return output

    def _record_episodic_events(
        self,
        session: Session,
        *,
        user_id: str,
        conversation_id: str,
        message_id: str,
        user_text: str,
        entities: list[dict[str, Any]],
        assets: list[dict[str, Any]],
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
                EpisodicMemory(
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
        session: Session,
        *,
        user_id: str,
        conversation_id: str,
        source_message_id: str,
        assistant_message_id: str,
        user_text: str,
        assistant_text: str,
        language: str,
        companion_id: str,
        entities: list[dict[str, Any]],
        assets: list[dict[str, Any]],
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
            TrainingExampleCandidate(
                user_id=user_id,
                conversation_id=conversation_id,
                source_message_id=source_message_id,
                candidate_type="conversation_turn",
                input_text=user_text[:100000],
                output_text=assistant_text[:120000],
                metadata_json=json.dumps(metadata, ensure_ascii=False),
                status="pending_review",
                quality_score=0,
            )
        )

    def _build_structured_summary(
        self,
        session: Session,
        conversation_id: str,
        *,
        companion_id: str,
    ) -> dict[str, Any]:
        previous = (
            session.query(ConversationSummary)
            .filter(ConversationSummary.conversation_id == conversation_id)
            .order_by(ConversationSummary.created_at.desc())
            .first()
        )
        summary = {**_empty_summary(), **_summary_payload(previous.summary if previous else None)}
        messages = (
            session.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .filter(Message.deleted_at.is_(None))
            .order_by(Message.created_at.desc())
            .limit(12)
            .all()
        )
        messages.reverse()
        entities = (
            session.query(ConversationEntity)
            .filter(ConversationEntity.conversation_id == conversation_id)
            .order_by(ConversationEntity.updated_at.desc())
            .limit(12)
            .all()
        )
        for message in messages:
            if message.role != "user":
                continue
            text = message.content or ""
            goal_match = FIRST_PERSON_GOAL_RE.search(text)
            if goal_match:
                summary["current_goal"] = goal_match.group(0).strip()
                summary["unfinished_tasks"] = _bounded_append(
                    list(summary.get("unfinished_tasks") or []),
                    {"message_id": message.id, "goal": goal_match.group(0).strip()},
                    limit=10,
                )
            if "?" in text:
                summary["open_questions"] = _bounded_append(
                    list(summary.get("open_questions") or []),
                    {"message_id": message.id, "question": text[:240]},
                    limit=10,
                )
        for entity in entities:
            summary["important_entities"] = _bounded_append(
                list(summary.get("important_entities") or []),
                self._entity_public(entity),
                limit=12,
            )
            if entity.asset_id:
                summary["important_assets"] = _bounded_append(
                    list(summary.get("important_assets") or []),
                    {"asset_id": entity.asset_id, "type": entity.entity_type, "name": entity.display_name},
                    limit=12,
                )
        summary["companion_id"] = companion_id
        summary["updated_at"] = datetime.now(UTC).isoformat()
        return summary

    def recent_working_context(
        self,
        user_id: str,
        conversation_id: str,
        limit: int = 12,
    ) -> dict[str, Any]:
        with self._factory() as session:
            conversation = session.scalar(
                select(Conversation).where(
                    Conversation.id == conversation_id,
                    Conversation.user_id == user_id,
                )
            )
            if conversation is None:
                raise HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)

            all_messages = (
                session.query(Message)
                .filter(Message.conversation_id == conversation_id)
                .filter(Message.deleted_at.is_(None))
                .order_by(Message.created_at.asc())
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
                session.query(ConversationSummary)
                .filter(ConversationSummary.conversation_id == conversation_id)
                .order_by(ConversationSummary.created_at.desc())
                .first()
            )
            rolling_summary = _summary_payload(summary_record.summary if summary_record else None)
            if not rolling_summary or not rolling_summary.get("current_goal"):
                rolling_summary = self._build_structured_summary(
                    session,
                    conversation_id,
                    companion_id=conversation.companion_id,
                )

            entities = (
                session.query(ConversationEntity)
                .filter(ConversationEntity.user_id == user_id)
                .filter(ConversationEntity.conversation_id == conversation_id)
                .order_by(ConversationEntity.updated_at.desc())
                .limit(20)
                .all()
            )

            episodic = (
                session.query(EpisodicMemory)
                .filter(EpisodicMemory.user_id == user_id)
                .filter(EpisodicMemory.conversation_id == conversation_id)
                .order_by(EpisodicMemory.created_at.desc())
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
                "updatedAt": datetime.now(UTC).isoformat(),
            }

    def resolve_reference_intent(
        self,
        user_id: str,
        conversation_id: str,
        text: str,
        project_state: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._factory() as session:
            conversation = session.scalar(
                select(Conversation).where(
                    Conversation.id == conversation_id,
                    Conversation.user_id == user_id,
                )
            )
            if conversation is None:
                raise HinaaError("CONVERSATION_NOT_FOUND", "Conversation not found.", 404, False)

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
                session.query(ConversationEntity)
                .filter(ConversationEntity.user_id == user_id)
                .filter(ConversationEntity.conversation_id == conversation_id)
                .order_by(ConversationEntity.updated_at.desc())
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
                session.query(MessageAttachment)
                .join(Message, MessageAttachment.message_id == Message.id)
                .filter(Message.conversation_id == conversation_id)
                .order_by(MessageAttachment.created_at.desc())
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
                session.query(ConversationSummary)
                .filter(ConversationSummary.conversation_id == conversation_id)
                .order_by(ConversationSummary.created_at.desc())
                .first()
            )
            summary_data = _summary_payload(summary_record.summary if summary_record else None)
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
    ) -> list[dict[str, Any]]:
        with self._factory() as session:
            query = (
                session.query(TrainingExampleCandidate)
                .filter(TrainingExampleCandidate.user_id == user_id)
            )
            if status:
                query = query.filter(TrainingExampleCandidate.status == status)
            records = query.order_by(TrainingExampleCandidate.created_at.desc()).limit(limit).all()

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
                    "metadata": _json_loads(r.metadata_json, {}),
                    "createdAt": r.created_at.isoformat() if r.created_at else None,
                    "reviewedAt": r.reviewed_at.isoformat() if r.reviewed_at else None,
                }
                for r in records
            ]

    def review_training_candidate(
        self,
        candidate_id: str,
        user_id: str,
        *,
        status: str,
        quality_score: int | None = None,
    ) -> dict[str, Any] | None:
        """Mark a pending training candidate as approved, rejected, or pending_review."""
        if status not in {"pending_review", "approved", "rejected"}:
            raise ValueError(f"Unsupported training candidate status: {status!r}")
        with self._factory() as session:
            rec = (
                session.query(TrainingExampleCandidate)
                .filter(
                    TrainingExampleCandidate.id == candidate_id,
                    TrainingExampleCandidate.user_id == user_id,
                )
                .first()
            )
            if rec is None:
                return None
            rec.status = status
            if quality_score is not None:
                rec.quality_score = max(0, min(100, int(quality_score)))
            rec.reviewed_at = datetime.now(UTC)
            session.commit()
            return {
                "id": rec.id,
                "status": rec.status,
                "qualityScore": rec.quality_score,
                "reviewedAt": rec.reviewed_at.isoformat() if rec.reviewed_at else None,
            }

    def get_training_candidate_counts(self, user_id: str | None = None) -> dict[str, int]:
        """Count real persisted training candidates grouped by review status."""
        with self._factory() as session:
            query = session.query(TrainingExampleCandidate)
            if user_id:
                query = query.filter(TrainingExampleCandidate.user_id == user_id)
            rows = query.all()
        counts = {"pending_review": 0, "approved": 0, "rejected": 0, "total": 0}
        for row in rows:
            st = str(row.status or "pending_review")
            counts[st] = counts.get(st, 0) + 1
            counts["total"] += 1
        return counts

    def export_approved_candidates_sft(
        self,
        user_id: str,
        out_path: str | Any,
        *,
        min_quality: int = 0,
    ) -> dict[str, Any]:
        """Export human-approved SQLite training candidates into sanitized ChatML SFT JSONL."""
        from ..training.exporters import export_sft_jsonl

        rows = self.list_training_candidates(user_id, status="approved", limit=500)
        traces: list[dict[str, Any]] = []
        for r in rows:
            if int(r.get("qualityScore") or 0) < min_quality:
                continue
            traces.append(
                {
                    "goal": r["inputText"],
                    "summary": r["outputText"],
                    "status": "completed",
                    "verified": True,
                    "critique_score": max(0.75, min(1.0, (int(r.get("qualityScore") or 80)) / 100.0)),
                }
            )
        manifest = export_sft_jsonl(traces, out_path, min_reward=0.70)
        return {"onlineTraining": False, **manifest.model_dump(mode="json")}

    @staticmethod
    def _user(session: Session, user_id: str) -> User:
        user = session.scalar(
            select(User).where((User.id == user_id) | (User.auth_subject == user_id), User.deleted_at.is_(None))
        )
        if user is None:
            uid = user_id if len(user_id) <= 36 else _uuid()
            user = User(id=uid, auth_subject=user_id)
            session.add(user)
            session.flush()
        return user

    @staticmethod
    def _public_memory(memory: ExplicitMemory) -> dict[str, object]:
        return {
            "id": memory.id,
            "content": memory.content,
            "category": memory.category,
            "status": memory.status,
            "consentState": memory.consent_state,
            "sourceTurnRef": memory.source_turn_ref,
            "expiresAt": memory.expires_at.isoformat() if memory.expires_at else None,
            "createdAt": memory.created_at.isoformat() if memory.created_at else None,
            "updatedAt": memory.updated_at.isoformat() if memory.updated_at else None,
        }

    @staticmethod
    def dump_export_json(payload: dict[str, object]) -> str:
        return json.dumps(payload, ensure_ascii=False, indent=2)
