"""Unique cognitive working/project/rule contracts backed by the canonical memory store."""

from __future__ import annotations
import re
from dataclasses import asdict
from datetime import datetime
from uuid import uuid4
from .contracts import (
    WorkingMemoryTurn,
    EpisodicMemoryEvent,
    SemanticMemoryItem,
    ProceduralMemoryRule,
    ProjectMemoryFact,
)


class WorkingContext:
    def __init__(self, system=None, owner_id=None, max_working_turns_per_convo=50):
        self._standalone = system is None
        if system is None:
            from ...persistence.db import make_engine
            from ...persistence.orm import Base
            from sqlalchemy.orm import sessionmaker
            from ..system import MemorySystem

            engine = make_engine("sqlite+pysqlite:///:memory:")
            Base.metadata.create_all(engine)
            system = MemorySystem(sessionmaker(engine, expire_on_commit=False))
        self.system = system
        self.owner_id = owner_id
        self.max_working_turns = max_working_turns_per_convo
        if self._standalone:
            self.system.ensure_user(owner_id or "local-context")

    def for_user(self, owner):
        return WorkingContext(self.system, owner, self.max_working_turns)

    def _owner(self):
        if self.owner_id:
            return self.owner_id
        if self._standalone:
            return "local-context"
        raise ValueError("A cognitive memory view must be bound to its authenticated owner")

    def _assert_user(self, user):
        if self.owner_id:
            actual = self.system.resolve_user(user).id
            expected = self.system.resolve_user(self.owner_id).id
            if actual != expected:
                from ...errors import HinaaError

                raise HinaaError("MEMORY_NOT_FOUND", "Memory not found.", 404)

    def add_turn(self, conversation_id, role, content, *, metadata=None):
        owner = self._owner()
        self.system.resolve_user(owner)
        turns = self.system.layers.get(owner, "working", conversation_id) or []
        turn = WorkingMemoryTurn(
            str(uuid4()), conversation_id, role, content, metadata=metadata or {}
        )
        turns.append(asdict(turn))
        self.system.layers.put(owner, "working", conversation_id, turns[-self.max_working_turns :])
        return turn

    def get_working_turns(self, conversation_id, limit=20):
        turns = self.system.layers.get(self._owner(), "working", conversation_id) or []
        return [WorkingMemoryTurn(**turn) for turn in turns[-limit:]]

    def clear_working_memory(self, conversation_id):
        self.system.layers.delete(self._owner(), "working", conversation_id)

    def record_event(
        self,
        description,
        *,
        event_type="interaction",
        importance=1,
        conversation_id=None,
        project_id=None,
        details=None,
    ):
        owner = self._owner()
        self.system.resolve_user(owner)
        event = EpisodicMemoryEvent(
            str(uuid4()),
            event_type,
            description.strip(),
            max(1, min(5, importance)),
            conversation_id,
            project_id,
            details=details or {},
        )
        self.system.layers.put(owner, "episodic", event.event_id, asdict(event))
        return event

    def get_events(self, conversation_id=None, project_id=None, min_importance=1, limit=50):
        events = [
            EpisodicMemoryEvent(**value)
            for _, value in self.system.layers.items(self._owner(), "episodic")
            if "event_id" in value
        ]
        return [
            event
            for event in events
            if event.importance >= min_importance
            and (not conversation_id or event.conversation_id == conversation_id)
            and (not project_id or event.project_id == project_id)
        ][-limit:]

    @staticmethod
    def _semantic(row):
        return SemanticMemoryItem(
            memory_id=row["id"],
            user_id=str(row.get("userId", "")),
            content=row["content"],
            category=row["category"],
            status="active" if row["status"] == "approved" else row["status"],
            superseded_by_id=row.get("supersededById"),
            confidence=float(row.get("confidence", 1)),
            valid_until=row.get("expiresAt"),
            source_turn_ref=row.get("sourceTurnRef"),
        )

    def remember(
        self,
        user_id,
        content,
        *,
        category="fact",
        confidence=1,
        valid_until=None,
        source_turn_ref=None,
        metadata=None,
    ):
        self._assert_user(user_id)
        user = self.system.resolve_user(user_id)
        row = self.system.remember(
            user.id,
            content,
            category=category,
            confidence=confidence,
            source_turn_ref=source_turn_ref,
            restore_deleted=False,
        )
        if valid_until:
            row = self.system.update_memory(
                user.id, row["id"], content, datetime.fromisoformat(valid_until)
            )
        return self._semantic(row)

    def supersede_memory(
        self,
        user_id,
        old_id,
        new_content,
        *,
        new_category=None,
        valid_until=None,
        source_turn_ref=None,
    ):
        self._assert_user(user_id)
        user = self.system.resolve_user(user_id)
        from ..durable import _hash

        with self.system._factory() as session:
            dormant = self.system._hash_owner(session, user.id, _hash(new_content))
            if dormant is not None and self.system._is_dormant(dormant):
                from ...errors import HinaaError

                raise HinaaError(
                    "MEMORY_DELETED", "Deleted facts require an explicit owner restore.", 409
                )
        old, new = self.system.supersede_memory(
            user.id, old_id, new_content, category=new_category, source_turn_ref=source_turn_ref
        )
        self.record_event(
            "Superseded memory '" + old["content"] + "' -> '" + new["content"] + "'",
            event_type="memory_superseded",
            importance=2,
        )
        return self._semantic(old), self._semantic(new)

    def get_active_semantic_memories(self, user_id, category=None):
        self._assert_user(user_id)
        return [
            self._semantic(self.system._public_memory(row))
            for row in self.system._rows(user_id)
            if not category or row.category == category
        ]

    def forget(self, user_id, memory_id):
        self._assert_user(user_id)
        user = self.system.resolve_user(user_id)
        self.system.forget(user.id, memory_id)
        return True

    def add_rule(
        self,
        trigger_pattern,
        action_workflow,
        *,
        priority=0,
        tool_constraints=None,
        verified=True,
        metadata=None,
    ):
        re.compile(trigger_pattern)
        owner = self._owner()
        self.system.resolve_user(owner)
        rule = ProceduralMemoryRule(
            str(uuid4()),
            trigger_pattern,
            action_workflow,
            priority,
            tool_constraints or [],
            verified,
            metadata or {},
        )
        self.system.layers.put(owner, "procedural", rule.rule_id, asdict(rule))
        return rule

    def get_procedural_rules(self):
        rules = [
            ProceduralMemoryRule(**value)
            for _, value in self.system.layers.items(self._owner(), "procedural")
        ]
        return sorted(
            (rule for rule in rules if rule.verified), key=lambda r: r.priority, reverse=True
        )

    def match_rules(self, text):
        return [
            rule
            for rule in self.get_procedural_rules()
            if re.search(rule.trigger_pattern, text, re.I)
        ]

    def set_project_fact(self, project_id, key, value, *, category="architecture"):
        owner = self._owner()
        self.system.resolve_user(owner)
        fact = ProjectMemoryFact(str(uuid4()), project_id, key, value, category)
        self.system.layers.put(owner, "project", project_id + ":" + key, asdict(fact))
        return fact

    def get_project_fact(self, project_id, key):
        fact = self.system.layers.get(self._owner(), "project", project_id + ":" + key)
        return fact["value"] if fact else None

    def get_project_facts(self, project_id, category=None):
        return [
            ProjectMemoryFact(**value)
            for _, value in self.system.layers.items(self._owner(), "project")
            if value.get("project_id") == project_id
            and (not category or value["category"] == category)
        ]

    def compile_partition_summary(
        self, user_id, *, conversation_id=None, project_id=None, query=""
    ):
        self._assert_user(user_id)
        working = self.get_working_turns(conversation_id, 6) if conversation_id else []
        return {
            "working_turns_count": len(working),
            "working_recent": [{"role": t.role, "content": t.content[:120]} for t in working],
            "episodic_events": [
                event.description
                for event in self.get_events(
                    conversation_id=conversation_id, project_id=project_id, limit=5
                )
            ],
            "semantic_memories": [
                item.content for item in self.get_active_semantic_memories(user_id)
            ],
            "procedural_workflows": [rule.action_workflow for rule in self.match_rules(query)]
            if query
            else [],
            "project_facts": {fact.key: fact.value for fact in self.get_project_facts(project_id)}
            if project_id
            else {},
        }
