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
from .identity import lookup_user
from ..persistence.orm import (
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


from hinaa_api.memory.conversation_archive import ConversationArchive as _ConversationArchive

class MemoryService(_ConversationArchive):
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
                ).with_for_update()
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
            user = lookup_user(session, user_id)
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


    def _lookup_user_id(self, session: Session, user_id: str | None) -> str | None:
        """users.id for an id or auth subject, without creating a row."""
        if not user_id:
            return None
        found = lookup_user(session, user_id)
        return found.id if found else None


    @staticmethod
    def _user(session: Session, user_id: str) -> User:
        user = lookup_user(session, user_id)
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


from hinaa_api._module_compat import preserve_methods as _preserve_methods
_preserve_methods(MemoryService, (_ConversationArchive,))
