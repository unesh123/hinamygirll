"""Derived vector upgrades; fact IDs, consent, ownership and content never change."""
from __future__ import annotations
import json
from datetime import UTC, datetime
from sqlalchemy import select, update
from ..persistence.orm import ExplicitMemory, User


def save_embedding(factory, row, vector):
    with factory() as session:
        # CAS prevents a slow encoder overwriting a concurrent edit/deletion.
        active_owner = select(User.id).where(User.id == row.user_id, User.memory_enabled.is_(True)).exists()
        result = session.execute(update(ExplicitMemory).where(
            ExplicitMemory.id == row.id, ExplicitMemory.user_id == row.user_id,
            ExplicitMemory.content == row.content, ExplicitMemory.normalized_hash == row.normalized_hash,
            ExplicitMemory.embedding_json == row.embedding_json if row.embedding_json is not None else ExplicitMemory.embedding_json.is_(None),
            ExplicitMemory.deleted_at.is_(None), ExplicitMemory.status == "approved", active_owner,
        ).values(embedding_json=json.dumps(vector)))
        session.commit()
        return result.rowcount == 1


def backfill(memory, *, owner=None, batch_size=32, stop=None):
    cursor = ""
    checked = indexed = 0
    while not (stop and stop.is_set()):
        with memory._factory() as session:
            statement = select(ExplicitMemory).join(User).where(
                ExplicitMemory.id > cursor, ExplicitMemory.deleted_at.is_(None),
                ExplicitMemory.status == "approved", User.memory_enabled.is_(True),
                (ExplicitMemory.expires_at.is_(None)) | (ExplicitMemory.expires_at > datetime.now(UTC)))
            if owner:
                statement = statement.where(ExplicitMemory.user_id == owner)
            rows = list(session.scalars(statement.order_by(ExplicitMemory.id).limit(max(1, min(128, batch_size)))).all())
        if not rows:
            break
        for row in rows:
            if stop and stop.is_set():
                break
            cursor = row.id
            checked += 1
            old = memory.embeddings.read(row.embedding_json)
            if old and old["model"] == memory.embeddings.provider.identity:
                continue
            record = memory.embeddings.encode(row.content)
            # Preserve a good neural vector during a temporary provider failure.
            if record["model"] == "word-hash:128:v1" and old and old["model"] != record["model"]:
                continue
            indexed += int(save_embedding(memory._factory, row, record))
    return {"checked": checked, "indexed": indexed, "degraded": memory.embeddings.degraded,
            "requestedModel": memory.embeddings.provider.identity}
