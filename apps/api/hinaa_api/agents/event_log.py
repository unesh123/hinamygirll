"""Compatibility adapter for canonical run event sequencing and replay."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import sqlite3
from ..persistence import sqlcompat
from ..runs.store import default_store
from ..runs.standalone import isolated_store
from .contracts import TaskEvent

class EventLogStore:
    def __init__(self, db_path=None, owner_resolver=None, runs=None):
        from ..config import DATA_DIR
        self.db_path=Path(db_path) if db_path is not None else DATA_DIR / "hinaa_agent_events.db"
        self._pg=sqlcompat.pg_target(db_path,is_default=db_path is None)
        self.owner_resolver=owner_resolver
        if runs is not None:
            self.runs=runs
        elif self._pg or db_path is None:
            self.runs=default_store()
        else:
            url="sqlite+pysqlite:///:memory:" if str(db_path)==":memory:" else "sqlite+pysqlite:///"+str(Path(db_path).resolve())
            self.runs=isolated_store(url)
        if db_path is not None or owner_resolver:
            self._import_legacy()

    def _owner(self, task_id):
        task=self.owner_resolver(task_id) if self.owner_resolver else None
        return task.user_id if task else "legacy:swarm"

    def _import_legacy(self):
        if str(self.db_path)==":memory:": return
        if not self._pg and not self.db_path.exists(): return
        conn=sqlcompat.connect_pg(self._pg) if self._pg else sqlite3.connect(self.db_path)
        try:
            try:
                cursor=conn.execute("SELECT * FROM agent_events ORDER BY task_id, sequence")
                columns=[c[0] for c in cursor.description]
                if "task_id" not in columns: return
                rows=[dict(zip(columns,row)) for row in cursor.fetchall()]
            except Exception as error:
                # Only a missing legacy table is harmless.
                if "no such table" in str(error).lower() or "does not exist" in str(error).lower(): return
                raise
        finally: conn.close()
        for row in rows:
            event=TaskEvent.model_validate({**row,"payload":json.loads(row["payload"])})
            self.append_event(event)

    def append_event(self,event):
        owner=self._owner(event.task_id)
        self.runs.create(owner,"Agent task "+event.task_id,run_id=event.task_id)
        event_data=event.model_dump(mode="json")
        # The original cursor is retained as provenance; canonical seq is authoritative.
        row=self.runs.append(owner,event.task_id,event.event_type,{"legacyTaskEvent":event_data,"simulated":event.simulated},
                             event_id=event.event_id,ts=event.timestamp,role=event.actor_role.value)
        event.sequence=row.seq
        return event

    def get_events(self,task_id,since_sequence=0,limit=100):
        owner=self._owner(task_id)
        try: rows=self.runs.events(owner,task_id,since_sequence,limit)
        except Exception as error:
            if getattr(error,"code",None)=="RUN_NOT_FOUND": return []
            raise
        result=[]
        for row in rows:
            data=row.payload.get("legacyTaskEvent")
            if data:
                result.append(TaskEvent.model_validate({**data,"sequence":row.seq}))
        return result

event_log_store=EventLogStore()
