"""Private durable storage for the four-layer facade; never a separate memory engine."""

from __future__ import annotations
import json
from datetime import UTC, datetime
from uuid import uuid4
from sqlalchemy import select
from ..persistence.orm import MemoryLayerRecord, User
from .identity import lookup_user


class LayerStore:
    def __init__(self, factory):
        self.factory = factory

    def put(self, owner, layer, key, value):
        with self.factory() as session:
            user = lookup_user(session, owner)
            if user is None or (not user.memory_enabled and layer != "tombstone"):
                return None
            row = session.scalar(
                select(MemoryLayerRecord)
                .where(
                    MemoryLayerRecord.user_id == user.id,
                    MemoryLayerRecord.layer == layer,
                    MemoryLayerRecord.item_key == key,
                )
                .with_for_update()
            )
            if row is None:
                row = MemoryLayerRecord(user_id=user.id, layer=layer, item_key=key)
                session.add(row)
            row.value_json = json.dumps(value, ensure_ascii=False, default=str)
            row.updated_at = datetime.now(UTC)
            row.deleted_at = None
            session.commit()
            return value

    def get(self, owner, layer, key):
        with self.factory() as session:
            user = lookup_user(session, owner)
            if user is None or not user.memory_enabled:
                return None
            row = session.scalar(
                select(MemoryLayerRecord).where(
                    MemoryLayerRecord.user_id == user.id,
                    MemoryLayerRecord.layer == layer,
                    MemoryLayerRecord.item_key == key,
                    MemoryLayerRecord.deleted_at.is_(None),
                )
            )
            return json.loads(row.value_json) if row else None

    def prefix(self, owner, layer, prefix, limit=32):
        with self.factory() as session:
            user = lookup_user(session, owner)
            if user is None or not user.memory_enabled:
                return []
            rows = session.scalars(
                select(MemoryLayerRecord)
                .where(
                    MemoryLayerRecord.user_id == user.id,
                    MemoryLayerRecord.layer == layer,
                    MemoryLayerRecord.item_key.startswith(prefix),
                    MemoryLayerRecord.deleted_at.is_(None),
                )
                .limit(limit)
            ).all()
            return [json.loads(row.value_json) for row in rows]

    def items(self, owner, layer):
        with self.factory() as session:
            user = lookup_user(session, owner)
            if user is None or not user.memory_enabled:
                return []
            rows = session.scalars(
                select(MemoryLayerRecord)
                .where(
                    MemoryLayerRecord.user_id == user.id,
                    MemoryLayerRecord.layer == layer,
                    MemoryLayerRecord.deleted_at.is_(None),
                )
                .order_by(MemoryLayerRecord.created_at, MemoryLayerRecord.id)
            ).all()
            return [(row.item_key, json.loads(row.value_json)) for row in rows]

    def delete(self, owner, layer, key):
        with self.factory() as session:
            user = lookup_user(session, owner)
            if user is None:
                return
            row = session.scalar(
                select(MemoryLayerRecord).where(
                    MemoryLayerRecord.user_id == user.id,
                    MemoryLayerRecord.layer == layer,
                    MemoryLayerRecord.item_key == key,
                )
            )
            if row:
                row.deleted_at = datetime.now(UTC)
                session.commit()


class MemoryLayer:
    """A fixed layer view; callers cannot select another namespace by accident."""

    def __init__(self, store, name):
        self.store = store
        self.name = name

    def list(self, owner):
        return [value for _, value in self.store.items(owner, self.name)]

    def get(self, owner, key):
        return self.store.get(owner, self.name, key)

    def put(self, owner, key, value):
        return self.store.put(owner, self.name, key, value)

    def delete(self, owner, key):
        return self.store.delete(owner, self.name, key)
