"""Durable, owner-scoped post-reply jobs; never captures assistant/tool output."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import threading
from datetime import UTC, datetime
from sqlalchemy import select, update
from ..models import TurnRequest
from ..persistence.orm import MemoryLayerRecord, User
from .identity import lookup_user
from .model_extraction import extract_selected_model, permitted
from .extraction import extract_candidates

logger = logging.getLogger("hinaa.memory.post_reply")


class PostReplyMemory:
    def __init__(self, memory, settings):
        self.memory, self.settings = memory, settings
        self.tasks = set()
        self.active = 0
        self.index_task = None
        self.index_stop = threading.Event()

    def prepare(self, owner, request):
        if not owner or not permitted(request.text):
            return None
        from .system import source_ref
        token = hashlib.sha256(source_ref(request).encode()).hexdigest()
        with self.memory._lock, self.memory._factory() as session:
            user = lookup_user(session, owner, lock=True)
            if not user or not user.memory_enabled:
                return None
            row = session.scalar(select(MemoryLayerRecord).where(
                MemoryLayerRecord.user_id == user.id, MemoryLayerRecord.layer == "memory_job",
                MemoryLayerRecord.item_key == token))
            if row is None:
                payload = request.model_dump(mode="json", include={
                    "text", "sessionId", "conversationId", "clientRequestId", "companionId",
                    "language", "providerMode", "brainModel"})
                session.add(MemoryLayerRecord(user_id=user.id, layer="memory_job", item_key=token,
                    created_at=datetime.now(UTC),
                    value_json=json.dumps({"status": "prepared", "request": payload}, ensure_ascii=False)))
                session.commit()
            return token

    def status(self, owner, token):
        value = self.memory.layers.get(owner, "memory_job", token)
        if value is None:
            from ..errors import HinaaError
            raise HinaaError("MEMORY_JOB_NOT_FOUND", "Memory update not found.", 404)
        # Raw user input/provider credentials are never returned by this endpoint.
        pending_receipts = value.get("receipts", [])
        if value.get("request"):
            pending_receipts = self.memory.turn_receipts(owner, TurnRequest.model_validate(value["request"]))
        receipts = [r for r in pending_receipts if self.memory.receipt_active(owner, r["eventId"])]
        return {"status": value["status"], "receipts": receipts,
                "extraction": value.get("extraction", "pending")}

    def enqueue(self, owner, request, router):
        # WebSocket voice calls this only after turn.complete; HTTP uses its
        # response BackgroundTask. Keep voice work independent of the next turn.
        if self.prepare(owner, request):
            task = asyncio.create_task(self.process(owner, request, router))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def process(self, owner, request, router, *, allow_model=True):
        token = self.prepare(owner, request)
        if not token:
            return
        with self.memory._lock, self.memory._factory() as session:
            user = lookup_user(session, owner, lock=True)
            row = session.scalar(select(MemoryLayerRecord).where(
                MemoryLayerRecord.user_id == user.id, MemoryLayerRecord.layer == "memory_job",
                MemoryLayerRecord.item_key == token, MemoryLayerRecord.deleted_at.is_(None)).with_for_update()) if user and user.memory_enabled else None
            if row is None:
                return
            payload = json.loads(row.value_json)
            if payload["status"] != "prepared":
                return
            payload["status"] = "running"
            payload["leaseUntil"] = time.time() + 30
            claimed = session.execute(update(MemoryLayerRecord).where(
                MemoryLayerRecord.id == row.id, MemoryLayerRecord.value_json == row.value_json,
                MemoryLayerRecord.deleted_at.is_(None)).values(
                    value_json=json.dumps(payload, ensure_ascii=False)).execution_options(synchronize_session=False))
            session.commit()
            if claimed.rowcount != 1:
                return
        self.active += 1
        outcome = "regex_fallback"
        try:
            candidates = extract_candidates(request.text)
            enabled = getattr(self.settings, "memory_llm_extraction_enabled", True)
            if enabled and allow_model:
                try:
                    provider = router.llm(request.providerMode, request.brainModel)
                    # Mock is explicitly not an extraction model. Tests can inject the
                    # raw protocol, but the frozen quality eval never does so.
                    if request.providerMode != "mock" or callable(getattr(provider, "extract_memory_json", None)):
                        candidates = await extract_selected_model(provider, request, self.settings)
                        outcome = "selected_model"
                except Exception as error:
                    logger.warning("MEMORY_EXTRACTION_FALLBACK: selected model unavailable or invalid (%s); regex only", type(error).__name__)
            # Recheck cancellation/consent inside the same transaction as fact writes.
            from .system import source_ref
            # This is a short, hash-only state transaction, matching the existing
            # synchronous memory boundary. Keep it on the API loop: moving it to
            # a worker lets SQLite :memory: readers share/rollback its connection.
            # Neural inference/backfill stays outside this transaction.
            self.memory.capture_candidates(owner, candidates, source_ref(request), token)
            self._finish(owner, token, "completed", outcome, self.memory.turn_receipts(owner, request))
        except asyncio.CancelledError:
            # Persisted running jobs are returned to prepared on restart.
            raise
        except Exception as error:
            logger.warning("MEMORY_JOB_FAILED (%s)", type(error).__name__)
            self._finish(owner, token, "failed", outcome, self.memory.turn_receipts(owner, request))
        finally:
            self.active -= 1

    def _finish(self, owner, token, status, outcome, receipts):
        # Consent/deletion can change while the model is in flight. Completion
        # must never recreate a cancelled job or restore its raw message.
        with self.memory._lock, self.memory._factory() as session:
            user = lookup_user(session, owner, lock=True)
            row = session.scalar(select(MemoryLayerRecord).where(
                MemoryLayerRecord.user_id == user.id, MemoryLayerRecord.layer == "memory_job",
                MemoryLayerRecord.item_key == token, MemoryLayerRecord.deleted_at.is_(None)).with_for_update()) if user and user.memory_enabled else None
            if row is not None and json.loads(row.value_json).get("status") == "running":
                row.value_json = json.dumps({"status": status, "receipts": receipts, "extraction": outcome})
                session.commit()  # Drop raw user message after processing.

    def cancel(self, owner):
        with self.memory._lock, self.memory._factory() as session:
            user = lookup_user(session, owner, lock=True)
            if user:
                for row in session.scalars(select(MemoryLayerRecord).where(
                    MemoryLayerRecord.user_id == user.id, MemoryLayerRecord.layer == "memory_job",
                    MemoryLayerRecord.deleted_at.is_(None))):
                    value = json.loads(row.value_json)
                    if value["status"] in {"prepared", "running"}:
                        row.value_json = json.dumps({"status": "cancelled"})
                        row.deleted_at = datetime.now(UTC)
                session.commit()

    async def restore(self, router):
        from .embeddings import HASH_ID
        if self.memory.embeddings.provider.identity != HASH_ID:
            # Verify/warm the actual configured encoder before advertising it.
            # Missing assets choose a visibly degraded hash fallback.
            if not self.memory.embeddings.provider.identity.startswith("hosted:"):
                await asyncio.to_thread(self.memory.embeddings.encode, "Embedding startup health check")
            from .reindex import backfill
            self.index_task = asyncio.create_task(asyncio.to_thread(backfill, self.memory, stop=self.index_stop))
        with self.memory._factory() as session:
            rows = list(session.scalars(select(MemoryLayerRecord).join(User).where(
                MemoryLayerRecord.layer == "memory_job", MemoryLayerRecord.deleted_at.is_(None),
                User.memory_enabled.is_(True))).all())
        for row in rows:
            value = json.loads(row.value_json)
            if value.get("status") in {"prepared", "running"} and value.get("request"):
                task = asyncio.create_task(self._recover(row.user_id, row.item_key, router))
                self.tasks.add(task)
                task.add_done_callback(self.tasks.discard)

    async def _recover(self, owner, token, router):
        # A fresh worker never steals another live worker's model request.
        while True:
            value = self.memory.layers.get(owner, "memory_job", token)
            if not value or value.get("status") not in {"prepared", "running"}:
                return
            delay = max(0, value.get("leaseUntil", 0) - time.time())
            if value["status"] == "running" and delay:
                await asyncio.sleep(min(delay + 0.05, 30))
                continue
            with self.memory._lock, self.memory._factory() as session:
                user = lookup_user(session, owner, lock=True)
                row = session.scalar(select(MemoryLayerRecord).where(
                    MemoryLayerRecord.user_id == user.id, MemoryLayerRecord.layer == "memory_job",
                    MemoryLayerRecord.item_key == token, MemoryLayerRecord.deleted_at.is_(None)).with_for_update()) if user and user.memory_enabled else None
                if row is None:
                    return
                value = json.loads(row.value_json)
                if value.get("status") == "running" and value.get("leaseUntil", 0) <= time.time():
                    value["status"] = "prepared"
                    row.value_json = json.dumps(value, ensure_ascii=False)
                    session.commit()
                elif value.get("status") != "prepared":
                    return
            await self.process(owner, TurnRequest.model_validate(value["request"]), router)
            return

    async def close(self):
        self.index_stop.set()
        if self.index_task:
            await asyncio.gather(self.index_task, return_exceptions=True)
        for task in tuple(self.tasks):
            task.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)
