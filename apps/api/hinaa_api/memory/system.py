"""Canonical personal-memory boundary; consent SQL rows remain authoritative."""

from __future__ import annotations
import hashlib, json, math, threading
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4
from sqlalchemy import select, delete
from .durable import MemoryService as DurableMemory, _hash
from .extraction import extract_candidates, is_casual
from .layer_store import LayerStore, MemoryLayer
from .identity import lookup_user
from .session_memory import SessionMemory
from ..persistence.orm import ExplicitMemory, MemoryLayerRecord, User, AuditEvent, MemoryConsent
from ..rag.retrieval import _deterministic_embedding, _cosine_similarity
from .embeddings import make_embeddings
from .model_extraction import permitted


def source_ref(request):
    return (
        request.clientRequestId
        or hashlib.sha256(
            json.dumps([request.sessionId, request.text], ensure_ascii=False).encode()
        ).hexdigest()
    )


def _utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _legacy_key(content):
    labels = {
        "user's name": "identity:name",
        "user lives in": "profile:location",
        "user works as": "profile:work",
        "user context": "profile:work",
        "user's favorite color": "preference:color",
        "user prefers theme": "preference:theme",
    }
    label, _, value = content.partition(":")
    if label.lower() in labels:
        return labels[label.lower()]
    candidates = extract_candidates(content)
    return candidates[0].key if candidates else None


class MemorySystem(DurableMemory):
    """One owner-scoped facade for working, episodic, semantic and procedural memory."""

    def __init__(self, factory, settings=None):
        super().__init__(factory)
        self._lock = threading.RLock()
        self.layers = LayerStore(factory)
        self.working = SessionMemory(
            getattr(settings, "session_limit", 256), getattr(settings, "session_turn_limit", 24)
        )
        self.semantic = self
        self.episodic = MemoryLayer(self.layers, "episodic")
        self.procedural = MemoryLayer(self.layers, "procedural")
        from .advanced import CanonicalAdvancedMemory

        self.advanced = CanonicalAdvancedMemory(self)
        self.token_budget = getattr(settings, "memory_token_budget", 1024)
        self.embeddings = make_embeddings(settings)
        from .sentences import SentenceMemory
        self.sentences = SentenceMemory(self)
        from .post_reply import PostReplyMemory
        self.post_reply = PostReplyMemory(self, settings)

    @property
    def knowledge(self):
        if not hasattr(self, "_knowledge"):
            from .service import KnowledgeStore

            self._knowledge = KnowledgeStore()
        return self._knowledge

    def _rows(self, user_id, limit=256, include_deleted=False):
        with self._factory() as session:
            user = lookup_user(session, user_id)
            if user is None or not user.memory_enabled:
                return []
            statement = select(ExplicitMemory).where(ExplicitMemory.user_id == user.id)
            if not include_deleted:
                statement = statement.where(
                    ExplicitMemory.deleted_at.is_(None),
                    ExplicitMemory.status == "approved",
                    (ExplicitMemory.expires_at.is_(None))
                    | (ExplicitMemory.expires_at > datetime.now(UTC)),
                )
            return list(
                session.scalars(
                    statement.order_by(ExplicitMemory.updated_at.desc(), ExplicitMemory.id).limit(
                        limit
                    )
                ).all()
            )

    def remember(self, user_id, content, *, confidence=1.0, restore_deleted=True, **kwargs):
        # Automatic adapters may not revive a fact the owner deliberately removed.
        if not kwargs.get("explicit", True) or not restore_deleted:
            with self._factory() as session:
                user = self._user(session, user_id)
                old = self._hash_owner(session, user.id, _hash(content))
                if old is not None and self._is_dormant(old):
                    from ..errors import HinaaError

                    raise HinaaError(
                        "MEMORY_DELETED", "Deleted memories are not automatically restored.", 409
                    )
        result = super().remember(user_id, content, **kwargs)
        with self._factory() as session:
            row = session.get(ExplicitMemory, result["id"])
            if kwargs.get("explicit", True) and row.status == "pending":
                row.status = "approved"
                row.consent_state = "explicit"
                session.add(
                    MemoryConsent(user_id=row.user_id, purpose="explicit_memory", action="approve")
                )
            row.confidence = max(0, min(1, float(confidence)))
            row.embedding_json = json.dumps(self.embeddings.encode(row.content))
            row.fact_key = row.fact_key or _legacy_key(row.content)
            session.commit()
            result = self._public_memory(row)
        return result

    def capture_turn(self, user_id, text, source):
        """High-confidence user assertions only; one transaction includes supersession and receipt."""
        if not permitted(text):
            return []
        return self.capture_candidates(user_id, extract_candidates(text), source)

    def capture_candidates(self, user_id, candidates, source, job_token=None):
        if not user_id or not candidates:
            return []
        notices = []
        with self._lock, self._factory() as session:
            user = lookup_user(session, user_id, lock=True)
            if user is None or not user.memory_enabled:
                return []
            if job_token:
                job = session.scalar(select(MemoryLayerRecord).where(
                    MemoryLayerRecord.user_id == user.id, MemoryLayerRecord.layer == "memory_job",
                    MemoryLayerRecord.item_key == job_token, MemoryLayerRecord.deleted_at.is_(None)).with_for_update())
                if job is None or json.loads(job.value_json).get("status") != "running":
                    return []
            rows = list(
                session.scalars(
                    select(ExplicitMemory).where(ExplicitMemory.user_id == user.id)
                ).all()
            )
            blocked = set(
                session.scalars(
                    select(MemoryLayerRecord.item_key).where(
                        MemoryLayerRecord.user_id == user.id,
                        MemoryLayerRecord.layer == "tombstone",
                        MemoryLayerRecord.deleted_at.is_(None),
                        MemoryLayerRecord.item_key.in_(
                            [_hash(item.content) for item in candidates]
                        ),
                    )
                ).all()
            )
            for candidate in candidates:
                if job_token:
                    # Background model requests may finish out of order. An old
                    # turn must never supersede a newer assertion or manual edit.
                    newer = False
                    for old in rows:
                        if (old.fact_key or _legacy_key(old.content)) != candidate.key or old.status != "approved" or old.deleted_at:
                            continue
                        old_token = hashlib.sha256((old.source_turn_ref or "").encode()).hexdigest()
                        old_job = session.scalar(select(MemoryLayerRecord).where(
                            MemoryLayerRecord.user_id == user.id, MemoryLayerRecord.layer == "memory_job",
                            MemoryLayerRecord.item_key == old_token))
                        origin = old_job.created_at if old_job else old.updated_at
                        if _utc(origin) > _utc(job.created_at):
                            newer = True
                            break
                    if newer:
                        continue
                digest = _hash(candidate.content)
                existing = next((row for row in rows if row.normalized_hash == digest), None)
                if digest in blocked or existing is not None:
                    continue
                memory = ExplicitMemory(
                    user_id=user.id,
                    content=candidate.content,
                    normalized_hash=digest,
                    category=candidate.category,
                    status="approved",
                    consent_state="user_asserted",
                    source_turn_ref=source[:80],
                    confidence=candidate.confidence,
                    fact_key=candidate.key,
                    embedding_json=json.dumps(self.embeddings.encode(candidate.content)),
                )
                session.add(memory)
                session.flush()
                replaced = []
                for old in rows:
                    if (
                        (old.fact_key or _legacy_key(old.content)) == candidate.key
                        and old.status == "approved"
                        and old.deleted_at is None
                    ):
                        old.status = "superseded"
                        old.superseded_by_id = memory.id
                        old.updated_at = datetime.now(UTC)
                        replaced.append(old.id)
                notice = {
                    "type": "memory.created",
                    "eventId": source[:80] + "_" + uuid4().hex,
                    "id": memory.id,
                    "content": memory.content,
                    "confidence": memory.confidence,
                    "memoryVersion": _utc(memory.updated_at).isoformat(),
                    "source": source,
                    "supersededIds": replaced,
                    **({"evidenceQuote": candidate.evidence} if candidate.evidence else {}),
                }
                session.add(
                    MemoryLayerRecord(
                        user_id=user.id,
                        layer="receipt",
                        item_key=notice["eventId"],
                        value_json=json.dumps(notice, ensure_ascii=False),
                    )
                )
                session.add(
                    AuditEvent(
                        user_id=user.id,
                        action="memory.created",
                        resource_type="memory",
                        resource_id=memory.id,
                        result="ok",
                    )
                )
                rows.append(memory)
                notices.append(notice)
            session.commit()
        return notices

    def turn_receipts(self, user_id, request):
        source = source_ref(request)
        try:
            # What he said, kept by meaning; same consent gates as facts.
            self.sentences.capture(user_id, request.text, source)
        except Exception:  # noqa: BLE001 - recall is extra; a turn never fails on it
            import logging

            logging.getLogger("hinaa.memory").debug("sentence capture failed", exc_info=True)
        return self.layers.prefix(user_id, "receipt", source[:80] + "_", limit=8)

    def approved_memory_blocks(self, user_id, limit=24):
        return tuple("memory:" + row.id + ": " + row.content for row in self._rows(user_id, limit))

    def retrieve(self, user_id, query, token_budget=None, limit=8):
        if is_casual(query):
            return {"blocks": [], "tokensUsed": 0, "skipped": True, "results": []}
        budget = self.token_budget if token_budget is None else max(0, token_budget)
        rows = self._rows(user_id)
        if not rows and not self.sentences.count(user_id):
            # Disabled/unknown owners and empty stores never send a query to an
            # embedding provider, nor load a neural model merely to return [].
            return {"blocks": [], "tokensUsed": 0, "skipped": False, "results": []}
        query_record = self.embeddings.encode(query, query=True)
        query_vec = query_record["vector"]
        import re

        words = set(re.findall(r"\w+", query.casefold()))
        scored = []
        for row in rows:
            record = self.embeddings.read(row.embedding_json)
            if record is None or record["model"] != query_record["model"]:
                # Never compare vectors from different models, even at equal dimension.
                record = self.embeddings.encode(row.content)
                if record["model"] == query_record["model"] and record["model"] != "word-hash:128:v1":
                    from .reindex import save_embedding
                    save_embedding(self._factory, row, record)
            if record["model"] != query_record["model"]:
                continue
            vector = record["vector"]
            terms = set(re.findall(r"\w+", row.content.casefold()))
            keyword = len(words & terms) / max(1, len(words | terms))
            embedding = max(0, _cosine_similarity(query_vec, vector))
            age = max(0, (datetime.now(UTC) - _utc(row.updated_at)).total_seconds() / 86400)
            recency = math.pow(0.5, age / 30)
            score = (0.5 * embedding + 0.35 * keyword + 0.15 * recency) * row.confidence
            scored.append((score, row, embedding, keyword, recency))
        scored.sort(key=lambda item: (item[0], _utc(item[1].updated_at)), reverse=True)
        # Encoding can take time. Honor a deletion, edit or consent change that
        # happened during inference rather than returning an obsolete snapshot.
        current = {row.id: row for row in self._rows(user_id)} if scored else {}
        scored = [entry for entry in scored if entry[1].id in current
                  and current[entry[1].id].content == entry[1].content
                  and _utc(current[entry[1].id].updated_at) == _utc(entry[1].updated_at)]
        blocks = []
        results = []
        used = 0
        for score, row, embedding, keyword, recency in scored:
            block = "memory:" + row.id + ": " + row.content
            # Conservative byte budget: no tokenizer download/network on a chat turn.
            cost = len(block.encode("utf8"))
            if used + cost > budget:
                continue
            blocks.append(block)
            used += cost
            results.append(
                {
                    "id": row.id,
                    "score": score,
                    "embedding": embedding,
                    "keyword": keyword,
                    "recency": recency,
                    "confidence": row.confidence,
                }
            )
            if len(blocks) >= limit:
                break
        try:
            said = self.sentences.recall(user_id, query, query_record)
        except Exception:  # noqa: BLE001 - facts still answer
            said = []
        for similarity, key, value in said:
            block = "said:" + str(value.get("at", ""))[:10] + ": the user said: " + value["text"]
            cost = len(block.encode("utf8"))
            if used + cost > budget:
                continue
            blocks.append(block)
            used += cost
            results.append({"id": key, "kind": "sentence", "score": similarity, "embedding": similarity,
                            "keyword": 0.0, "recency": 0.0, "confidence": 1.0})
        return {
            "blocks": blocks,
            "tokensUsed": used,
            "skipped": False,
            "results": results,
            "budgetEstimator": "UTF-8 byte upper bound",
        }

    def update_memory(self, user_id, memory_id, content, expires_at=None):
        with self._lock:
            super().update_memory(user_id, memory_id, content, expires_at)
            with self._factory() as session:
                row = session.get(ExplicitMemory, memory_id)
                if row is None or row.deleted_at is not None:
                    from ..errors import HinaaError

                    raise HinaaError("MEMORY_NOT_FOUND", "Memory was removed.", 404)
                row.embedding_json = json.dumps(self.embeddings.encode(content))
                row.fact_key = _legacy_key(content)
                if row.status == "pending":
                    row.status = "approved"
                    row.consent_state = "explicit"
                    session.add(
                        MemoryConsent(
                            user_id=row.user_id, purpose="explicit_memory", action="approve_edit"
                        )
                    )
                session.commit()
                return self._public_memory(row)

    def set_memory_enabled(self, user_id, enabled):
        if not enabled:
            self.post_reply.cancel(user_id)
        return super().set_memory_enabled(user_id, enabled)

    def delete_all_memories(self, user_id):
        self.post_reply.cancel(user_id)
        result = super().delete_all_memories(user_id)
        with self._factory() as session:
            for row in session.scalars(
                select(MemoryLayerRecord).where(
                    MemoryLayerRecord.user_id == user_id,
                    MemoryLayerRecord.layer != "tombstone",
                    MemoryLayerRecord.deleted_at.is_(None),
                )
            ):
                row.deleted_at = datetime.now(UTC)
            session.commit()
        self.advanced.forget_user(user_id)
        return result

    def forget(self, user_id, memory_id):
        # Pending extraction must not resurrect facts deleted while a model is running.
        self.post_reply.cancel(user_id)
        with self._factory() as session:
            row = session.scalar(
                select(ExplicitMemory).where(
                    ExplicitMemory.id == memory_id, ExplicitMemory.user_id == user_id
                )
            )
            digests = self._deletion_hashes(row.content) if row else set()
            forgotten = row.content if row else ""
        result = super().forget(user_id, memory_id)
        for digest in digests:
            self.layers.put(user_id, "tombstone", digest, {"hash": digest})
        if forgotten:
            self.sentences.forget_matching(user_id, forgotten)
        for key, episode in self.layers.items(user_id, "episodic"):
            if memory_id in episode.get("metadata", {}).get("memoryIds", []):
                self.layers.delete(user_id, "episodic", key)
        self.advanced.forget_user(user_id)
        return result

    @staticmethod
    def _matches_receipt(row, notice):
        return bool(
            row
            and row.status == "approved"
            and row.deleted_at is None
            and (row.expires_at is None or _utc(row.expires_at) > datetime.now(UTC))
            and row.content == notice.get("content")
            and notice.get("memoryVersion") == _utc(row.updated_at).isoformat()
        )

    def receipt_active(self, user_id, event_id):
        notice = self.layers.get(user_id, "receipt", event_id)
        if not notice:
            return False
        with self._factory() as session:
            user = lookup_user(session, user_id)
            row = (
                session.scalar(
                    select(ExplicitMemory).where(
                        ExplicitMemory.user_id == user.id, ExplicitMemory.id == notice["id"]
                    )
                )
                if user
                else None
            )
            return self._matches_receipt(row, notice)

    @staticmethod
    def _deletion_hashes(content):
        return {_hash(content), *(_hash(item.content) for item in extract_candidates(content))}

    def delete_all(self, user_id):
        result = super().delete_all(user_id)
        with self._factory() as session:
            session.execute(delete(MemoryLayerRecord).where(MemoryLayerRecord.user_id == user_id))
            session.commit()
        self.advanced.forget_user(user_id)
        return result

    def undo(self, user_id, event_id):
        self.post_reply.cancel(user_id)
        from ..errors import HinaaError

        with self._lock, self._factory() as session:
            user = lookup_user(session, user_id, lock=True)
            receipt = (
                session.scalar(
                    select(MemoryLayerRecord)
                    .where(
                        MemoryLayerRecord.user_id == user.id,
                        MemoryLayerRecord.layer == "receipt",
                        MemoryLayerRecord.item_key == event_id,
                        MemoryLayerRecord.deleted_at.is_(None),
                    )
                    .with_for_update()
                )
                if user and user.memory_enabled
                else None
            )
            if receipt is None:
                raise HinaaError("MEMORY_NOT_FOUND", "Memory receipt not found.", 404)
            notice = json.loads(receipt.value_json)
            row = session.scalar(
                select(ExplicitMemory)
                .where(ExplicitMemory.id == notice["id"], ExplicitMemory.user_id == user.id)
                .with_for_update()
            )
            if not self._matches_receipt(row, notice):
                raise HinaaError(
                    "MEMORY_CHANGED",
                    "This memory changed. Manage its current value on the Memory page.",
                    409,
                )
            now = datetime.now(UTC)
            row.deleted_at = now
            row.status = "revoked"
            for digest in self._deletion_hashes(row.content):
                marker = session.scalar(
                    select(MemoryLayerRecord).where(
                        MemoryLayerRecord.user_id == user.id,
                        MemoryLayerRecord.layer == "tombstone",
                        MemoryLayerRecord.item_key == digest,
                    )
                )
                if marker is None:
                    session.add(
                        MemoryLayerRecord(
                            user_id=user.id,
                            layer="tombstone",
                            item_key=digest,
                            value_json=json.dumps({"hash": digest}),
                        )
                    )
            for old_id in notice.get("supersededIds", []):
                old = session.scalar(
                    select(ExplicitMemory)
                    .where(
                        ExplicitMemory.id == old_id,
                        ExplicitMemory.user_id == user.id,
                        ExplicitMemory.superseded_by_id == row.id,
                        ExplicitMemory.status == "superseded",
                        ExplicitMemory.deleted_at.is_(None),
                    )
                    .with_for_update()
                )
                if old:
                    old.status = "approved"
                    old.superseded_by_id = None
            for episode in session.scalars(
                select(MemoryLayerRecord).where(
                    MemoryLayerRecord.user_id == user.id, MemoryLayerRecord.layer == "episodic"
                )
            ):
                if row.id in json.loads(episode.value_json).get("metadata", {}).get(
                    "memoryIds", []
                ):
                    episode.deleted_at = now
            receipt.deleted_at = now
            session.add(
                AuditEvent(
                    user_id=user.id,
                    action="memory.undo",
                    resource_type="memory",
                    resource_id=row.id,
                    result="ok",
                )
            )
            session.commit()
        self.advanced.forget_user(user_id)
        return {"undone": True}

    def export_data(self, user_id):
        result = super().export_data(user_id)
        result["layers"] = {
            name: [value for _, value in self.layers.items(user_id, name)]
            for name in ("working", "episodic", "procedural", "project", "sentence")
        }
        return result

    @staticmethod
    def _public_memory(memory):
        result = DurableMemory._public_memory(memory)
        result.update(
            confidence=memory.confidence,
            factKey=memory.fact_key,
            layer="semantic",
            supersededById=memory.superseded_by_id,
            userId=memory.user_id,
        )
        return result
