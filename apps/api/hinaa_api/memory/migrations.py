"""Additive upgrade: existing memory IDs, owners, consent and content stay intact."""

from sqlalchemy import inspect, text
from ..persistence.orm import MemoryLayerRecord


def upgrade_memory(engine):
    inspector = inspect(engine)
    if inspector.has_table("explicit_memories"):
        columns = {column["name"] for column in inspector.get_columns("explicit_memories")}
        additions = {
            "confidence": "FLOAT NOT NULL DEFAULT 1",
            "fact_key": "VARCHAR(200)",
            "embedding_json": "TEXT",
        }
        with engine.begin() as connection:
            for name, kind in additions.items():
                if name not in columns:
                    connection.execute(
                        text("ALTER TABLE explicit_memories ADD COLUMN " + name + " " + kind)
                    )
            connection.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_explicit_memories_fact_key ON explicit_memories (fact_key)"
                )
            )
    MemoryLayerRecord.__table__.create(engine, checkfirst=True)
