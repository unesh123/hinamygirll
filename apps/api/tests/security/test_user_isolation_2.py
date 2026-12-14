"""User isolation part 2: anonymous session cache and dialogue turn state."""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hinaa_api.dialogue_state import ConversationTurnState, DialogueStateService
from hinaa_api.persistence.orm import ConversationTurnState as OrmState
from hinaa_api.services import ConversationService


class _Memory:
    def compact_if_needed(self, *args, **kwargs) -> None:
        return None

    def context(self, session_id):
        return [("user", "alice's secret")]


def _service(memory_service):
    svc = ConversationService.__new__(ConversationService)
    svc.memory = _Memory()
    svc.memory_service = memory_service
    svc._session_owner_conflict = lambda session_id, user_id: False
    return svc


def test_anonymous_caller_gets_no_cache_when_persistence_is_on() -> None:
    svc = _service(memory_service=object())
    assert svc._resolve_session_history("shared-session", None, user_id=None) == []


def test_identified_caller_still_gets_their_cache() -> None:
    svc = _service(memory_service=object())
    assert svc._resolve_session_history("s1", None, user_id="alice") == [("user", "alice's secret")]


def test_local_single_user_mode_keeps_the_cache() -> None:
    svc = _service(memory_service=None)
    assert svc._resolve_session_history("s1", None, user_id=None) == [("user", "alice's secret")]


@pytest.fixture()
def state_service() -> DialogueStateService:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    OrmState.__table__.create(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    @contextmanager
    def session_factory():
        with factory() as session:
            yield session

    return DialogueStateService(session_factory)


def test_turn_state_is_owner_scoped(state_service: DialogueStateService) -> None:
    alice = ConversationTurnState.empty("c1", "alice")
    alice.active_topic = "alice-private-topic"
    state_service.save(alice)

    assert state_service.load("c1", "alice").active_topic == "alice-private-topic"
    bob_view = state_service.load("c1", "bob")
    assert bob_view.active_topic != "alice-private-topic"
    assert state_service.owner_conflict("c1", "bob") is True
    assert state_service.owner_conflict("c1", "alice") is False

    bob_view.active_topic = "bob-overwrite"
    state_service.save(bob_view)
    assert state_service.load("c1", "alice").active_topic == "alice-private-topic"
