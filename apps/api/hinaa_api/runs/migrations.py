"""Add canonical journal tables and copy legacy events without deleting sources."""

import json
import logging
from sqlalchemy import inspect, select, exists
from sqlalchemy.orm import sessionmaker
from ..persistence.orm import AgentRunRecord, AgentEventRecord
from .models import TABLES, EventRow
from .store import RunStore


def upgrade_runs(engine):
    for table in TABLES:
        table.create(engine, checkfirst=True)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    store = RunStore(factory)
    inspector = inspect(engine)
    if "agent_events" in inspector.get_table_names():
        columns = {c["name"] for c in inspector.get_columns("agent_events")}
        if {"run_id", "payload_json"} <= columns:
            with factory() as session:
                rows = session.scalars(
                    select(AgentEventRecord)
                    .where(~exists(select(EventRow.id).where(EventRow.id == AgentEventRecord.id)))
                    .order_by(
                        AgentEventRecord.run_id, AgentEventRecord.sequence, AgentEventRecord.id
                    )
                ).all()
                data = [
                    (
                        r.id,
                        r.run_id,
                        r.sequence,
                        r.event_type,
                        r.step_id,
                        r.payload_json or "{}",
                        r.timestamp,
                    )
                    for r in rows
                ]
            for event_id, run_id, sequence, kind, step_id, payload, ts in data:
                with factory() as session:
                    run = session.get(AgentRunRecord, run_id)
                    if run is None:
                        logging.getLogger(__name__).warning(
                            "Skipping orphan legacy event id=%s run_id=%s: owner run missing",
                            event_id,
                            run_id,
                        )
                        continue
                    owner = run.user_id
                try:
                    payload = json.loads(payload)
                    if not isinstance(payload, dict):
                        raise ValueError("Expected object")
                except ValueError, TypeError:
                    logging.getLogger(__name__).warning(
                        "Skipping malformed legacy event id=%s run_id=%s: invalid payload",
                        event_id,
                        run_id,
                    )
                    continue
                legacy = {
                    "event_type": kind,
                    "step_id": step_id,
                    "payload": payload,
                    "original_sequence": sequence,
                }
                store.append(
                    owner,
                    run_id,
                    kind,
                    {"legacy": legacy},
                    event_id=event_id,
                    **({"ts": ts.isoformat()} if ts else {}),
                )
    store.put_value("migration", "agent-events-v1", {"complete": True})
