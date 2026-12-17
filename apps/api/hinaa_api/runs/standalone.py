"""Factories for legacy adapters and isolated component tests."""

from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine, event
from sqlalchemy.pool import NullPool
from ..persistence.db import make_engine
from ..persistence.orm import AgentRunRecord, AgentPlanRecord, AgentStepRecord
from .models import TABLES
from .store import RunStore


def isolated_store(database_url="sqlite+pysqlite:///:memory:"):
    if database_url.startswith("sqlite") and not database_url.endswith(":memory:"):
        engine = create_engine(
            database_url,
            poolclass=NullPool,
            connect_args={"check_same_thread": False, "timeout": 15},
        )

        @event.listens_for(engine, "connect")
        def settings(connection, record):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA busy_timeout=15000")
    else:
        engine = make_engine(database_url)
    for table in [
        AgentRunRecord.__table__,
        AgentPlanRecord.__table__,
        AgentStepRecord.__table__,
        *TABLES,
    ]:
        table.create(engine, checkfirst=True)
    return RunStore(sessionmaker(bind=engine, expire_on_commit=False))
